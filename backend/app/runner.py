import asyncio
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.graders import grade_llm_judge, grade_output
from app.models import CaseResult, EvalRun, PromptVersion, TestCase, TestSuite
from app.sandbox import evaluate_sandbox_result, run_in_sandbox
from app.schemas import CaseDiffItem, EvalRunRead, RunCompareResponse

MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-pro": (1.25, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
}
DEFAULT_MODEL_PRICING: tuple[float, float] = (0.15, 0.60)
GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"


@dataclass
class _CaseEvaluationData:
    test_case_id: int
    passed: bool
    score: float
    generated_output: str
    sandbox_stdout: str | None
    sandbox_stderr: str | None
    sandbox_exit_code: int | None
    grader_details: dict[str, Any] | None
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, len(text) // 4)


def calculate_cost_usd(
    model_name: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    input_rate, output_rate = MODEL_PRICING_PER_1M.get(
        model_name, DEFAULT_MODEL_PRICING
    )
    cost = (prompt_tokens / 1_000_000.0) * input_rate + (
        completion_tokens / 1_000_000.0
    ) * output_rate
    return round(cost, 6)


def compute_percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return round(float(values[0]), 2)

    sorted_vals = sorted(float(v) for v in values)
    k = (len(sorted_vals) - 1) * (p / 100.0)
    lower_idx = int(k)
    upper_idx = min(lower_idx + 1, len(sorted_vals) - 1)
    fraction = k - lower_idx
    result = sorted_vals[lower_idx] + fraction * (
        sorted_vals[upper_idx] - sorted_vals[lower_idx]
    )
    return round(result, 2)


async def generate_candidate_output(
    prompt_version: PromptVersion,
    test_case: TestCase,
    mock_outputs: dict[int, str] | None = None,
) -> tuple[str, int, int, float]:
    start = time.perf_counter()

    # Priority 1: Deterministic offline mock output
    if mock_outputs is not None and test_case.id in mock_outputs:
        output_text = mock_outputs[test_case.id]
        prompt_tokens = estimate_tokens(
            f"{prompt_version.system_prompt}\n{test_case.input_prompt}"
        )
        completion_tokens = estimate_tokens(output_text)
        latency_ms = max(0.01, round((time.perf_counter() - start) * 1000.0, 2))
        return output_text, prompt_tokens, completion_tokens, latency_ms

    # Priority 2: Live Gemini API
    api_key = os.getenv("GEMINI_API_KEY")
    if api_key:
        url = f"{GEMINI_API_BASE_URL}/{prompt_version.model_name}:generateContent"
        payload: dict[str, Any] = {
            "system_instruction": {
                "parts": [{"text": prompt_version.system_prompt}],
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": test_case.input_prompt}],
                }
            ],
            "generationConfig": {
                "temperature": prompt_version.temperature,
            },
        }
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                url,
                params={"key": api_key},
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

        candidates = data.get("candidates") or []
        output_text = ""
        if candidates:
            parts = candidates[0].get("content", {}).get("parts") or []
            output_text = "".join(part.get("text", "") for part in parts)

        usage = data.get("usageMetadata") or {}
        prompt_tokens = int(
            usage.get(
                "promptTokenCount",
                estimate_tokens(
                    f"{prompt_version.system_prompt}\n{test_case.input_prompt}"
                ),
            )
        )
        completion_tokens = int(
            usage.get("candidatesTokenCount", estimate_tokens(output_text))
        )
        latency_ms = max(0.01, round((time.perf_counter() - start) * 1000.0, 2))
        return output_text, prompt_tokens, completion_tokens, latency_ms

    # Priority 3: Neither available
    raise RuntimeError("No mock_outputs provided and GEMINI_API_KEY is not set")


async def _evaluate_single_case(
    semaphore: asyncio.Semaphore,
    prompt_version: PromptVersion,
    test_case: TestCase,
    mock_outputs: dict[int, str] | None = None,
    mock_judge_outputs: dict[int, str] | None = None,
) -> _CaseEvaluationData:
    async with semaphore:
        raw_output, prompt_tokens, completion_tokens, latency_ms = (
            await generate_candidate_output(
                prompt_version=prompt_version,
                test_case=test_case,
                mock_outputs=mock_outputs,
            )
        )

        sandbox_stdout: str | None = None
        sandbox_stderr: str | None = None
        sandbox_exit_code: int | None = None
        grader_details: dict[str, Any] | None = None

        if test_case.grader_type == "ast":
            grade = grade_output(
                "ast",
                raw_output,
                expected_symbols=test_case.expected_symbols,
                expected_imports=test_case.expected_imports,
            )
            passed = grade.passed
            score = grade.score
            grader_details = grade.details
        elif test_case.grader_type == "json_schema":
            grade = grade_output(
                "json_schema",
                raw_output,
                expected_json_schema=test_case.expected_json_schema,
            )
            passed = grade.passed
            score = grade.score
            grader_details = grade.details
        elif test_case.grader_type == "sandbox":
            sb_result = await asyncio.to_thread(
                run_in_sandbox,
                raw_output,
                test_case.test_harness_code,
            )
            passed, score, grader_details = evaluate_sandbox_result(
                sb_result,
                expected_stdout=test_case.expected_stdout,
            )
            sandbox_stdout = sb_result.stdout
            sandbox_stderr = sb_result.stderr
            sandbox_exit_code = sb_result.exit_code
            latency_ms = round(latency_ms + sb_result.duration_ms, 2)
        elif test_case.grader_type == "llm_judge":
            mock_judge_output = (
                mock_judge_outputs.get(test_case.id)
                if mock_judge_outputs is not None
                else None
            )
            grade = await grade_llm_judge(
                input_prompt=test_case.input_prompt,
                candidate_output=raw_output,
                rubric=test_case.judge_rubric,
                pass_threshold=test_case.judge_pass_threshold,
                judge_model=prompt_version.model_name,
                mock_judge_output=mock_judge_output,
            )
            passed = grade.passed
            score = grade.score
            grader_details = grade.details
        else:
            raise ValueError(f"Unsupported grader_type: {test_case.grader_type}")

        cost_usd = calculate_cost_usd(
            prompt_version.model_name,
            prompt_tokens,
            completion_tokens,
        )

        return _CaseEvaluationData(
            test_case_id=test_case.id,
            passed=passed,
            score=score,
            generated_output=raw_output,
            sandbox_stdout=sandbox_stdout,
            sandbox_stderr=sandbox_stderr,
            sandbox_exit_code=sandbox_exit_code,
            grader_details=grader_details,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
        )


async def execute_eval_run(
    db: Session,
    suite_id: int,
    prompt_version_id: int,
    mock_outputs: dict[int, str] | None = None,
    mock_judge_outputs: dict[int, str] | None = None,
    max_concurrency: int = 4,
) -> EvalRun:
    suite = db.get(TestSuite, suite_id)
    if suite is None:
        raise ValueError(f"TestSuite {suite_id} not found")

    prompt_version = db.get(PromptVersion, prompt_version_id)
    if prompt_version is None:
        raise ValueError(f"PromptVersion {prompt_version_id} not found")
    if prompt_version.suite_id != suite_id:
        raise ValueError(
            f"PromptVersion {prompt_version_id} does not belong to TestSuite {suite_id}"
        )

    eval_run = EvalRun(
        suite_id=suite_id,
        prompt_version_id=prompt_version_id,
        status="running",
    )
    db.add(eval_run)
    db.commit()
    db.refresh(eval_run)

    try:
        stmt = (
            select(TestCase)
            .where(TestCase.suite_id == suite_id)
            .order_by(TestCase.id.asc())
        )
        test_cases = list(db.scalars(stmt).all())

        semaphore = asyncio.Semaphore(max_concurrency)
        eval_items: list[_CaseEvaluationData] = []
        if test_cases:
            eval_items = await asyncio.gather(
                *(
                    _evaluate_single_case(
                        semaphore=semaphore,
                        prompt_version=prompt_version,
                        test_case=tc,
                        mock_outputs=mock_outputs,
                        mock_judge_outputs=mock_judge_outputs,
                    )
                    for tc in test_cases
                )
            )

        case_results: list[CaseResult] = []
        for item in eval_items:
            row = CaseResult(
                run_id=eval_run.id,
                test_case_id=item.test_case_id,
                passed=item.passed,
                score=item.score,
                generated_output=item.generated_output,
                sandbox_stdout=item.sandbox_stdout,
                sandbox_stderr=item.sandbox_stderr,
                sandbox_exit_code=item.sandbox_exit_code,
                grader_details=item.grader_details,
                latency_ms=item.latency_ms,
                prompt_tokens=item.prompt_tokens,
                completion_tokens=item.completion_tokens,
                cost_usd=item.cost_usd,
            )
            db.add(row)
            case_results.append(row)

        total_cases = len(case_results)
        passed_cases = sum(1 for r in case_results if r.passed)
        latencies = [r.latency_ms for r in case_results]

        eval_run.total_cases = total_cases
        eval_run.passed_cases = passed_cases
        eval_run.pass_rate = (
            round(passed_cases / total_cases, 4) if total_cases > 0 else 0.0
        )
        eval_run.p50_latency_ms = compute_percentile(latencies, 50)
        eval_run.p95_latency_ms = compute_percentile(latencies, 95)
        eval_run.total_tokens = sum(
            r.prompt_tokens + r.completion_tokens for r in case_results
        )
        eval_run.total_cost_usd = round(sum(r.cost_usd for r in case_results), 6)
        eval_run.status = "completed"
        eval_run.completed_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(eval_run)
        return eval_run
    except Exception:
        db.rollback()
        eval_run.status = "failed"
        eval_run.completed_at = datetime.now(timezone.utc)
        db.commit()
        raise


def compare_eval_runs(
    baseline_run: EvalRun,
    candidate_run: EvalRun,
) -> RunCompareResponse:
    base_map: dict[int, CaseResult] = {
        cr.test_case_id: cr for cr in baseline_run.case_results
    }
    cand_map: dict[int, CaseResult] = {
        cr.test_case_id: cr for cr in candidate_run.case_results
    }

    all_case_ids = sorted(set(base_map.keys()) | set(cand_map.keys()))
    case_diffs: list[CaseDiffItem] = []
    regressions_count = 0
    improvements_count = 0

    for case_id in all_case_ids:
        base_cr = base_map.get(case_id)
        cand_cr = cand_map.get(case_id)

        baseline_passed = base_cr.passed if base_cr is not None else None
        candidate_passed = cand_cr.passed if cand_cr is not None else None

        status_change: Literal[
            "regressed", "improved", "unchanged_pass", "unchanged_fail"
        ]
        if baseline_passed is True and candidate_passed is False:
            status_change = "regressed"
            regressions_count += 1
        elif baseline_passed is False and candidate_passed is True:
            status_change = "improved"
            improvements_count += 1
        elif candidate_passed is True:
            status_change = "unchanged_pass"
        else:
            status_change = "unchanged_fail"

        name_source = cand_cr or base_cr
        test_case_name = (
            name_source.test_case.name
            if name_source is not None and name_source.test_case is not None
            else f"Case {case_id}"
        )

        base_lat = base_cr.latency_ms if base_cr is not None else 0.0
        cand_lat = cand_cr.latency_ms if cand_cr is not None else 0.0
        latency_delta_ms = round(cand_lat - base_lat, 2)

        case_diffs.append(
            CaseDiffItem(
                test_case_id=case_id,
                test_case_name=test_case_name,
                baseline_passed=baseline_passed,
                candidate_passed=candidate_passed,
                status_change=status_change,
                baseline_score=base_cr.score if base_cr is not None else None,
                candidate_score=cand_cr.score if cand_cr is not None else None,
                latency_delta_ms=latency_delta_ms,
            )
        )

    return RunCompareResponse(
        baseline_run=EvalRunRead.model_validate(baseline_run),
        candidate_run=EvalRunRead.model_validate(candidate_run),
        pass_rate_delta=round(candidate_run.pass_rate - baseline_run.pass_rate, 4),
        p50_latency_delta_ms=round(
            candidate_run.p50_latency_ms - baseline_run.p50_latency_ms, 2
        ),
        p95_latency_delta_ms=round(
            candidate_run.p95_latency_ms - baseline_run.p95_latency_ms, 2
        ),
        cost_delta_usd=round(
            candidate_run.total_cost_usd - baseline_run.total_cost_usd, 6
        ),
        regressions_count=regressions_count,
        improvements_count=improvements_count,
        case_diffs=case_diffs,
    )
