import ast
import json
import math
import os
import re
from dataclasses import dataclass
from typing import Any

import httpx
import jsonschema

_FENCE_PATTERN = re.compile(r"```([a-zA-Z0-9_+-]*)[ \t]*\r?\n(.*?)```", re.DOTALL)
DEFAULT_JUDGE_RUBRIC = (
    "Evaluate correctness, completeness, and adherence to the user prompt."
)
DEFAULT_JUDGE_MODEL = "gemini-2.5-flash"
GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"


@dataclass
class GradeResult:
    passed: bool
    score: float
    details: dict[str, Any]

    def __post_init__(self) -> None:
        self.score = round(max(0.0, min(1.0, float(self.score))), 4)


def extract_code_block(raw_output: str, preferred_lang: str | None = None) -> str:
    matches = list(_FENCE_PATTERN.finditer(raw_output))
    if not matches:
        return raw_output.strip()

    if preferred_lang:
        target = preferred_lang.strip().lower()
        for match in matches:
            lang = match.group(1).strip().lower()
            if lang == target:
                return match.group(2).strip("\r\n")

    return matches[0].group(2).strip("\r\n")


def grade_ast(
    raw_output: str,
    expected_symbols: list[str] | None = None,
    expected_imports: list[str] | None = None,
) -> GradeResult:
    req_symbols = expected_symbols or []
    req_imports = expected_imports or []
    code = extract_code_block(raw_output, preferred_lang="python")

    if not code.strip():
        return GradeResult(
            passed=False,
            score=0.0,
            details={
                "syntax_valid": False,
                "error": "Empty output",
                "missing_symbols": list(req_symbols),
                "missing_imports": list(req_imports),
            },
        )

    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return GradeResult(
            passed=False,
            score=0.0,
            details={
                "syntax_valid": False,
                "error": f"SyntaxError at line {exc.lineno}: {exc.msg}",
                "missing_symbols": list(req_symbols),
                "missing_imports": list(req_imports),
            },
        )

    found_symbols: set[str] = set()
    found_imports: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            found_symbols.add(node.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                found_imports.add(alias.name)
                found_imports.add(alias.name.split(".")[0])
                if alias.asname:
                    found_imports.add(alias.asname)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                found_imports.add(node.module)
                found_imports.add(node.module.split(".")[0])
                for alias in node.names:
                    found_imports.add(f"{node.module}.{alias.name}")
                    found_imports.add(alias.name)

    missing_symbols = [sym for sym in req_symbols if sym not in found_symbols]
    missing_imports = [imp for imp in req_imports if imp not in found_imports]

    total_checks = 1 + len(req_symbols) + len(req_imports)
    passed_checks = (
        1
        + (len(req_symbols) - len(missing_symbols))
        + (len(req_imports) - len(missing_imports))
    )
    score = round(passed_checks / total_checks, 4)
    passed = len(missing_symbols) == 0 and len(missing_imports) == 0

    return GradeResult(
        passed=passed,
        score=score,
        details={
            "syntax_valid": True,
            "found_symbols": sorted(found_symbols),
            "found_imports": sorted(found_imports),
            "missing_symbols": missing_symbols,
            "missing_imports": missing_imports,
        },
    )


def grade_json_schema(
    raw_output: str,
    expected_json_schema: dict[str, Any] | None = None,
) -> GradeResult:
    text = extract_code_block(raw_output, preferred_lang="json")

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        return GradeResult(
            passed=False,
            score=0.0,
            details={
                "json_valid": False,
                "error": f"JSONDecodeError at line {exc.lineno}, col {exc.colno}: {exc.msg}",
            },
        )

    if not expected_json_schema:
        return GradeResult(
            passed=True,
            score=1.0,
            details={"json_valid": True, "schema_checked": False},
        )

    try:
        validator_cls = jsonschema.validators.validator_for(expected_json_schema)
        validator_cls.check_schema(expected_json_schema)
        validator = validator_cls(expected_json_schema)
    except jsonschema.SchemaError as exc:
        return GradeResult(
            passed=False,
            score=0.0,
            details={
                "json_valid": True,
                "schema_checked": False,
                "error": f"Invalid schema: {exc.message}",
            },
        )

    errors = sorted(validator.iter_errors(parsed), key=lambda err: list(err.path))
    if not errors:
        return GradeResult(
            passed=True,
            score=1.0,
            details={
                "json_valid": True,
                "schema_checked": True,
                "validation_errors": [],
            },
        )

    formatted_errors = [
        f"{'.'.join(str(p) for p in err.path) or '<root>'}: {err.message}"
        for err in errors
    ]
    return GradeResult(
        passed=False,
        score=0.0,
        details={
            "json_valid": True,
            "schema_checked": True,
            "validation_errors": formatted_errors,
        },
    )


def build_llm_judge_prompt(
    input_prompt: str,
    candidate_output: str,
    rubric: str | None,
) -> str:
    criteria = rubric.strip() if rubric and rubric.strip() else DEFAULT_JUDGE_RUBRIC
    return (
        "You are an expert evaluator grading an AI assistant response.\n"
        f"Evaluation Rubric:\n{criteria}\n\n"
        f"User Prompt:\n{input_prompt}\n\n"
        f"Candidate Output:\n{candidate_output}\n\n"
        "Respond with STRICT JSON ONLY (no prose, no Markdown fences) matching:\n"
        '{"score": <float 0.0 to 1.0>, "passed": <bool>, '
        '"reasoning": "<concise explanation>", '
        '"criteria_met": [<strings>], "criteria_missed": [<strings>]}'
    )


def parse_llm_judge_response(
    raw_judge_output: str,
    pass_threshold: float = 0.7,
) -> GradeResult:
    extracted = extract_code_block(raw_judge_output, preferred_lang="json")
    try:
        data = json.loads(extracted)
    except json.JSONDecodeError as exc:
        return GradeResult(
            passed=False,
            score=0.0,
            details={
                "mode": "llm_judge",
                "parse_error": f"JSONDecodeError at line {exc.lineno}, col {exc.colno}: {exc.msg}",
                "raw_judge_output": raw_judge_output[:500],
            },
        )

    if not isinstance(data, dict):
        return GradeResult(
            passed=False,
            score=0.0,
            details={
                "mode": "llm_judge",
                "parse_error": f"Expected JSON object, got {type(data).__name__}",
                "raw_judge_output": raw_judge_output[:500],
            },
        )

    raw_score = data.get("score")
    if (
        isinstance(raw_score, bool)
        or not isinstance(raw_score, (int, float))
        or math.isnan(float(raw_score))
        or math.isinf(float(raw_score))
    ):
        return GradeResult(
            passed=False,
            score=0.0,
            details={
                "mode": "llm_judge",
                "invalid_score": raw_score,
                "raw_judge_output": raw_judge_output[:500],
            },
        )

    score = round(max(0.0, min(1.0, float(raw_score))), 4)
    judge_passed_flag = data.get("passed")
    if isinstance(judge_passed_flag, bool):
        passed = judge_passed_flag and (score >= pass_threshold)
    else:
        passed = score >= pass_threshold

    raw_met = data.get("criteria_met")
    raw_missed = data.get("criteria_missed")
    criteria_met = (
        [str(item) for item in raw_met] if isinstance(raw_met, list) else []
    )
    criteria_missed = (
        [str(item) for item in raw_missed] if isinstance(raw_missed, list) else []
    )
    reasoning = str(data.get("reasoning", ""))

    return GradeResult(
        passed=passed,
        score=score,
        details={
            "mode": "llm_judge",
            "score": score,
            "pass_threshold": pass_threshold,
            "reasoning": reasoning,
            "criteria_met": criteria_met,
            "criteria_missed": criteria_missed,
        },
    )


async def grade_llm_judge(
    input_prompt: str,
    candidate_output: str,
    rubric: str | None = None,
    pass_threshold: float = 0.7,
    judge_model: str = DEFAULT_JUDGE_MODEL,
    mock_judge_output: str | None = None,
) -> GradeResult:
    if mock_judge_output is not None:
        return parse_llm_judge_response(
            mock_judge_output, pass_threshold=pass_threshold
        )

    api_key = os.getenv("GEMINI_API_KEY")
    if api_key:
        prompt_text = build_llm_judge_prompt(input_prompt, candidate_output, rubric)
        url = f"{GEMINI_API_BASE_URL}/{judge_model}:generateContent"
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt_text}]}],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
            },
        }
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    url, params={"key": api_key}, json=payload
                )
                response.raise_for_status()
                body = response.json()
            candidates = body.get("candidates") or []
            raw_text = ""
            if candidates:
                parts = candidates[0].get("content", {}).get("parts") or []
                raw_text = "".join(part.get("text", "") for part in parts)
            return parse_llm_judge_response(raw_text, pass_threshold=pass_threshold)
        except Exception as exc:
            return GradeResult(
                passed=False,
                score=0.0,
                details={
                    "mode": "llm_judge",
                    "error": f"Judge API call failed: {exc}",
                },
            )

    non_empty = bool(candidate_output.strip())
    score = 1.0 if non_empty else 0.0
    return GradeResult(
        passed=non_empty,
        score=score,
        details={
            "mode": "heuristic_fallback",
            "pass_threshold": pass_threshold,
            "reasoning": (
                "Non-empty output passed offline heuristic fallback."
                if non_empty
                else "Empty output failed offline heuristic fallback."
            ),
        },
    )


def grade_output(grader_type: str, raw_output: str, **kwargs: Any) -> GradeResult:
    if grader_type == "ast":
        return grade_ast(
            raw_output,
            expected_symbols=kwargs.get("expected_symbols"),
            expected_imports=kwargs.get("expected_imports"),
        )
    if grader_type == "json_schema":
        return grade_json_schema(
            raw_output,
            expected_json_schema=kwargs.get("expected_json_schema"),
        )
    if grader_type in {"sandbox", "llm_judge"}:
        raise NotImplementedError(
            f"Grader '{grader_type}' is executed by the runner/sandbox pipeline"
        )
    raise ValueError(f"Unsupported grader_type: {grader_type}")
