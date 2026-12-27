import argparse
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.database import Base, SessionLocal, engine
from app.graders import grade_ast, grade_json_schema
from app.models import CaseResult, EvalRun, PromptVersion, TestCase, TestSuite
from app.runner import calculate_cost_usd, compute_percentile, estimate_tokens

BENCHMARK_SUITE_NAME = "AutoDoc CLI & FastAPI Benchmark"
BENCHMARK_SUITE_DESCRIPTION = (
    "Regression suite evaluating Python code generation, FastAPI endpoint scaffolding, "
    "structured JSON output, and isolated sandbox execution."
)

PR_RISK_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["risk_level", "summary", "breaking_changes"],
    "properties": {
        "risk_level": {"type": "string", "enum": ["low", "medium", "high"]},
        "summary": {"type": "string"},
        "breaking_changes": {"type": "array", "items": {"type": "string"}},
    },
}

FILTER_HARNESS = (
    'result = filter_python_files(["app/main.py", "README.md", ".venv/lib.py", "tests/test_a.py"])\n'
    'assert result == ["app/main.py", "tests/test_a.py"], ".venv files must be excluded"\n'
    'print("PASS_FILTER")\n'
)

BUCKET_HARNESS = (
    "bucket = TokenBucket(capacity=2, refill_rate=0.0)\n"
    "assert bucket.allow() is True\n"
    "assert bucket.allow() is True\n"
    "assert bucket.allow() is False\n"
    'print("PASS_BUCKET")\n'
)

# --- Sample Outputs ---

V1_OUTPUTS = {
    "case1": (
        "```python\n"
        "from fastapi import APIRouter\n\n"
        "router = APIRouter()\n\n"
        "@router.get('/health')\n"
        "def health_check() -> dict[str, str]:\n"
        "    return {'status': 'ok'}\n\n"
        "@router.get('/version')\n"
        "def get_version() -> dict[str, str]:\n"
        "    return {'version': '1.0.0'}\n"
        "```"
    ),
    "case2": (
        "```python\n"
        "import ast\n"
        "from dataclasses import dataclass\n\n"
        "@dataclass\n"
        "class DocEntry:\n"
        "    name: str\n"
        "    docstring: str | None\n\n"
        "def extract_docstrings(source: str) -> list[DocEntry]:\n"
        "    tree = ast.parse(source)\n"
        "    entries: list[DocEntry] = []\n"
        "    for node in ast.walk(tree):\n"
        "        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):\n"
        "            entries.append(DocEntry(name=node.name, docstring=ast.get_docstring(node)))\n"
        "    return entries\n"
        "```"
    ),
    "case3": (
        "```json\n"
        "{\n"
        '  "risk_level": "low",\n'
        '  "summary": "Adds non-breaking health and version endpoints.",\n'
        '  "breaking_changes": []\n'
        "}\n"
        "```"
    ),
    "case4": (
        "```python\n"
        "def filter_python_files(paths: list[str]) -> list[str]:\n"
        "    return [\n"
        "        p for p in paths\n"
        "        if p.endswith('.py') and '.venv' not in p.split('/')\n"
        "    ]\n"
        "```"
    ),
    "case5": (
        "```python\n"
        "class TokenBucket:\n"
        "    def __init__(self, capacity: int, refill_rate: float) -> None:\n"
        "        self.capacity = capacity\n"
        "        self.tokens = float(capacity)\n"
        "        self.refill_rate = refill_rate\n\n"
        "    def allow(self) -> bool:\n"
        "        if self.tokens >= 1.0:\n"
        "            self.tokens -= 1.0\n"
        "            return True\n"
        "        return False\n"
        "```"
    ),
}

V2_OUTPUTS = {
    # Regressed: omits APIRouter import
    "case1": (
        "```python\n"
        "import fastapi\n\n"
        "def health_check():\n"
        "    return {'status': 'ok'}\n\n"
        "def get_version():\n"
        "    return {'version': '1.1.0'}\n"
        "```"
    ),
    "case2": V1_OUTPUTS["case2"],
    "case3": (
        "```json\n"
        "{\n"
        '  "risk_level": "medium",\n'
        '  "summary": "Shortened prompt wording; schema still valid.",\n'
        '  "breaking_changes": ["None"]\n'
        "}\n"
        "```"
    ),
    # Regressed: forgets to exclude .venv/
    "case4": (
        "```python\n"
        "def filter_python_files(paths: list[str]) -> list[str]:\n"
        "    return [p for p in paths if p.endswith('.py')]\n"
        "```"
    ),
    "case5": V1_OUTPUTS["case5"],
}


def _create_seeded_run(
    db: Session,
    suite_id: int,
    prompt_version: PromptVersion,
    cases: dict[str, TestCase],
    outputs: dict[str, str],
    latencies_ms: dict[str, float],
    sandbox_outcomes: dict[str, tuple[bool, float, int, str, str, dict[str, Any]]],
) -> EvalRun:
    now = datetime.now(timezone.utc)
    eval_run = EvalRun(
        suite_id=suite_id,
        prompt_version_id=prompt_version.id,
        status="running",
        created_at=now,
    )
    db.add(eval_run)
    db.flush()

    results: list[CaseResult] = []
    for key, tc in cases.items():
        output = outputs[key]
        latency = latencies_ms[key]
        prompt_tokens = estimate_tokens(f"{prompt_version.system_prompt}\n{tc.input_prompt}")
        completion_tokens = estimate_tokens(output)
        cost_usd = calculate_cost_usd(
            prompt_version.model_name, prompt_tokens, completion_tokens
        )

        sandbox_stdout: str | None = None
        sandbox_stderr: str | None = None
        sandbox_exit_code: int | None = None

        if tc.grader_type == "ast":
            grade = grade_ast(
                output,
                expected_symbols=tc.expected_symbols,
                expected_imports=tc.expected_imports,
            )
            passed, score, details = grade.passed, grade.score, grade.details
        elif tc.grader_type == "json_schema":
            grade = grade_json_schema(
                output, expected_json_schema=tc.expected_json_schema
            )
            passed, score, details = grade.passed, grade.score, grade.details
        else:
            (
                passed,
                score,
                sandbox_exit_code,
                sandbox_stdout,
                sandbox_stderr,
                details,
            ) = sandbox_outcomes[key]

        row = CaseResult(
            run_id=eval_run.id,
            test_case_id=tc.id,
            passed=passed,
            score=score,
            generated_output=output,
            sandbox_stdout=sandbox_stdout,
            sandbox_stderr=sandbox_stderr,
            sandbox_exit_code=sandbox_exit_code,
            grader_details=details,
            latency_ms=latency,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
            created_at=now,
        )
        db.add(row)
        results.append(row)

    total_cases = len(results)
    passed_cases = sum(1 for r in results if r.passed)
    lat_list = [r.latency_ms for r in results]

    eval_run.total_cases = total_cases
    eval_run.passed_cases = passed_cases
    eval_run.pass_rate = round(passed_cases / total_cases, 4) if total_cases > 0 else 0.0
    eval_run.p50_latency_ms = compute_percentile(lat_list, 50)
    eval_run.p95_latency_ms = compute_percentile(lat_list, 95)
    eval_run.total_tokens = sum(r.prompt_tokens + r.completion_tokens for r in results)
    eval_run.total_cost_usd = round(sum(r.cost_usd for r in results), 6)
    eval_run.status = "completed"
    eval_run.completed_at = datetime.now(timezone.utc)
    return eval_run


def seed_database(db: Session, reset: bool = False) -> TestSuite:
    existing = db.scalars(
        select(TestSuite).where(TestSuite.name == BENCHMARK_SUITE_NAME)
    ).first()

    if existing is not None:
        if not reset:
            print(
                f"Benchmark suite already exists (id={existing.id}). Use --reset to recreate."
            )
            return existing
        db.delete(existing)
        db.commit()

    suite = TestSuite(
        name=BENCHMARK_SUITE_NAME,
        description=BENCHMARK_SUITE_DESCRIPTION,
    )
    db.add(suite)
    db.flush()

    pv_v1 = PromptVersion(
        suite_id=suite.id,
        version_tag="v1.0-baseline",
        system_prompt=(
            "You are a senior Python engineer. Always include explicit imports "
            "(including APIRouter when defining FastAPI routes), strict type hints, "
            "valid JSON matching the requested schema, and handle edge cases such as "
            "excluding .venv/ directories when filtering source paths."
        ),
        model_name="gemini-2.5-flash",
        temperature=0.0,
    )
    pv_v2 = PromptVersion(
        suite_id=suite.id,
        version_tag="v1.1-terse-candidate",
        system_prompt="Write short Python or JSON answers quickly.",
        model_name="gemini-2.5-flash",
        temperature=0.2,
    )
    db.add_all([pv_v1, pv_v2])
    db.flush()

    cases: dict[str, TestCase] = {
        "case1": TestCase(
            suite_id=suite.id,
            name="FastAPI Health & Version Endpoints",
            input_prompt="Create FastAPI APIRouter endpoints health_check and get_version.",
            grader_type="ast",
            expected_symbols=["health_check", "get_version"],
            expected_imports=["fastapi", "APIRouter"],
        ),
        "case2": TestCase(
            suite_id=suite.id,
            name="AutoDoc AST Docstring Extractor",
            input_prompt="Implement a DocEntry dataclass and extract_docstrings(source) using ast.",
            grader_type="ast",
            expected_symbols=["DocEntry", "extract_docstrings"],
            expected_imports=["ast", "dataclasses"],
        ),
        "case3": TestCase(
            suite_id=suite.id,
            name="Structured PR Risk Summary JSON",
            input_prompt="Return a JSON object with risk_level, summary, and breaking_changes.",
            grader_type="json_schema",
            expected_json_schema=PR_RISK_SCHEMA,
        ),
        "case4": TestCase(
            suite_id=suite.id,
            name="AutoDoc CLI Path Filter",
            input_prompt="Write filter_python_files(paths) returning only .py files outside .venv/.",
            grader_type="sandbox",
            expected_stdout="PASS_FILTER",
            test_harness_code=FILTER_HARNESS,
        ),
        "case5": TestCase(
            suite_id=suite.id,
            name="API Rate-Limiter Token Bucket",
            input_prompt="Implement TokenBucket(capacity, refill_rate) with an allow() method.",
            grader_type="sandbox",
            expected_stdout="PASS_BUCKET",
            test_harness_code=BUCKET_HARNESS,
        ),
    }
    db.add_all(cases.values())
    db.flush()

    # Run 1 (v1.0-baseline): 5/5 passing
    _create_seeded_run(
        db=db,
        suite_id=suite.id,
        prompt_version=pv_v1,
        cases=cases,
        outputs=V1_OUTPUTS,
        latencies_ms={
            "case1": 182.4,
            "case2": 245.1,
            "case3": 160.8,
            "case4": 812.3,
            "case5": 790.6,
        },
        sandbox_outcomes={
            "case4": (
                True,
                1.0,
                0,
                "PASS_FILTER\n",
                "",
                {
                    "exit_code": 0,
                    "timed_out": False,
                    "stdout_matched": True,
                    "expected_stdout": "PASS_FILTER",
                    "reason": "ok",
                },
            ),
            "case5": (
                True,
                1.0,
                0,
                "PASS_BUCKET\n",
                "",
                {
                    "exit_code": 0,
                    "timed_out": False,
                    "stdout_matched": True,
                    "expected_stdout": "PASS_BUCKET",
                    "reason": "ok",
                },
            ),
        },
    )

    # Run 2 (v1.1-terse-candidate): 3/5 passing (2 regressions: case1 & case4)
    _create_seeded_run(
        db=db,
        suite_id=suite.id,
        prompt_version=pv_v2,
        cases=cases,
        outputs=V2_OUTPUTS,
        latencies_ms={
            "case1": 124.2,
            "case2": 238.9,
            "case3": 148.5,
            "case4": 768.4,
            "case5": 744.1,
        },
        sandbox_outcomes={
            "case4": (
                False,
                0.0,
                1,
                "",
                'Traceback (most recent call last):\n  File "<string>", line 14, in <module>\nAssertionError: .venv files must be excluded\n',
                {
                    "exit_code": 1,
                    "timed_out": False,
                    "reason": "non_zero_exit_code",
                },
            ),
            "case5": (
                True,
                1.0,
                0,
                "PASS_BUCKET\n",
                "",
                {
                    "exit_code": 0,
                    "timed_out": False,
                    "stdout_matched": True,
                    "expected_stdout": "PASS_BUCKET",
                    "reason": "ok",
                },
            ),
        },
    )

    db.commit()
    db.refresh(suite)
    print(f"Seeded '{suite.name}' (id={suite.id}) with 5 cases, 2 prompts, 2 runs.")
    return suite


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed AgentEval benchmark database.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete existing benchmark suite before reseeding.",
    )
    args = parser.parse_args()

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db, reset=args.reset)
    finally:
        db.close()


if __name__ == "__main__":
    main()
