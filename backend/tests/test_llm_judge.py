import pytest
from fastapi.testclient import TestClient

from app.graders import (
    DEFAULT_JUDGE_RUBRIC,
    build_llm_judge_prompt,
    grade_llm_judge,
    parse_llm_judge_response,
)


# --- build_llm_judge_prompt ---


def test_build_llm_judge_prompt_custom_rubric() -> None:
    prompt = build_llm_judge_prompt(
        input_prompt="Explain binary search",
        candidate_output="It divides the sorted array in half each step.",
        rubric="Must mention O(log n) time complexity.",
    )
    assert "Must mention O(log n) time complexity." in prompt
    assert "Explain binary search" in prompt
    assert "It divides the sorted array in half each step." in prompt


@pytest.mark.parametrize("rubric", [None, "", "   "])
def test_build_llm_judge_prompt_default_rubric(rubric: str | None) -> None:
    prompt = build_llm_judge_prompt("Q", "A", rubric=rubric)
    assert DEFAULT_JUDGE_RUBRIC in prompt


# --- parse_llm_judge_response ---


def test_parse_llm_judge_response_valid_fenced() -> None:
    raw = (
        "```json\n"
        '{"score": 0.85, "passed": true, "reasoning": "Good", '
        '"criteria_met": ["accuracy"], "criteria_missed": []}\n'
        "```"
    )
    result = parse_llm_judge_response(raw, pass_threshold=0.7)
    assert result.passed is True
    assert result.score == 0.85
    assert result.details["mode"] == "llm_judge"
    assert result.details["reasoning"] == "Good"
    assert result.details["criteria_met"] == ["accuracy"]
    assert result.details["criteria_missed"] == []


def test_parse_llm_judge_response_threshold_and_explicit_fail() -> None:
    below = parse_llm_judge_response(
        '{"score": 0.65, "passed": true}', pass_threshold=0.7
    )
    assert below.passed is False
    assert below.score == 0.65

    explicit_fail = parse_llm_judge_response(
        '{"score": 0.9, "passed": false}', pass_threshold=0.7
    )
    assert explicit_fail.passed is False
    assert explicit_fail.score == 0.9


def test_parse_llm_judge_response_score_clamping() -> None:
    high = parse_llm_judge_response('{"score": 1.5, "passed": true}')
    assert high.score == 1.0
    assert high.passed is True

    low = parse_llm_judge_response('{"score": -0.2, "passed": false}')
    assert low.score == 0.0
    assert low.passed is False


def test_parse_llm_judge_response_malformed_and_non_dict() -> None:
    bad_json = parse_llm_judge_response("not valid json")
    assert bad_json.passed is False
    assert bad_json.score == 0.0
    assert "parse_error" in bad_json.details

    non_dict = parse_llm_judge_response("[1, 2, 3]")
    assert non_dict.passed is False
    assert non_dict.score == 0.0
    assert "parse_error" in non_dict.details


@pytest.mark.parametrize(
    "payload",
    [
        '{"score": true, "passed": true}',
        '{"score": "high", "passed": true}',
    ],
)
def test_parse_llm_judge_response_invalid_score_types(payload: str) -> None:
    result = parse_llm_judge_response(payload)
    assert result.passed is False
    assert result.score == 0.0
    assert "invalid_score" in result.details


# --- grade_llm_judge ---


@pytest.mark.asyncio
async def test_grade_llm_judge_mock_and_heuristic_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    # Mock judge output
    r_mock = await grade_llm_judge(
        input_prompt="Explain GIL",
        candidate_output="The GIL serializes Python bytecode execution.",
        rubric="Mention bytecode execution",
        pass_threshold=0.7,
        mock_judge_output='{"score": 0.9, "passed": true, "reasoning": "Accurate"}',
    )
    assert r_mock.passed is True
    assert r_mock.score == 0.9
    assert r_mock.details["mode"] == "llm_judge"

    # Offline heuristic fallback (empty vs non-empty)
    r_empty = await grade_llm_judge(
        input_prompt="Explain GIL",
        candidate_output="   ",
        mock_judge_output=None,
    )
    assert r_empty.passed is False
    assert r_empty.score == 0.0
    assert r_empty.details["mode"] == "heuristic_fallback"

    r_fallback = await grade_llm_judge(
        input_prompt="Explain GIL",
        candidate_output="Detailed answer.",
        mock_judge_output=None,
    )
    assert r_fallback.passed is True
    assert r_fallback.score == 1.0
    assert r_fallback.details["mode"] == "heuristic_fallback"


# --- End-to-End API Integration ---


def test_llm_judge_api_integration_and_regression(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    suite_id = client.post(
        "/api/suites",
        json={"name": "LLM Judge Suite", "description": "Rubric regression test"},
    ).json()["id"]

    rubric = "Must explain time complexity in Big-O notation"
    case = client.post(
        f"/api/suites/{suite_id}/cases",
        json={
            "name": "Big-O Explanation",
            "input_prompt": "Explain merge sort complexity.",
            "grader_type": "llm_judge",
            "judge_rubric": rubric,
            "judge_pass_threshold": 0.8,
        },
    ).json()

    # Verify persistence on GET cases
    cases = client.get(f"/api/suites/{suite_id}/cases").json()
    assert len(cases) == 1
    assert cases[0]["judge_rubric"] == rubric
    assert cases[0]["judge_pass_threshold"] == 0.8

    p_v1 = client.post(
        f"/api/suites/{suite_id}/prompts",
        json={"version_tag": "v1.0", "system_prompt": "Be thorough."},
    ).json()["id"]
    p_v2 = client.post(
        f"/api/suites/{suite_id}/prompts",
        json={"version_tag": "v2.0", "system_prompt": "Be brief."},
    ).json()["id"]

    # Baseline run (v1.0) — passes with 0.92
    r1 = client.post(
        "/api/runs",
        json={
            "suite_id": suite_id,
            "prompt_version_id": p_v1,
            "mock_outputs": {str(case["id"]): "Merge sort runs in O(n log n) time."},
            "mock_judge_outputs": {
                str(case["id"]): '{"score": 0.92, "passed": true, "reasoning": "Includes O(n log n)."}'
            },
        },
    )
    assert r1.status_code == 201
    r1_data = r1.json()
    assert r1_data["passed_cases"] == 1
    assert r1_data["pass_rate"] == 1.0

    # Candidate run (v2.0) — fails with 0.45
    r2 = client.post(
        "/api/runs",
        json={
            "suite_id": suite_id,
            "prompt_version_id": p_v2,
            "mock_outputs": {str(case["id"]): "Merge sort is fast."},
            "mock_judge_outputs": {
                str(case["id"]): '{"score": 0.45, "passed": false, "reasoning": "Missing Big-O notation."}'
            },
        },
    )
    assert r2.status_code == 201
    r2_data = r2.json()
    assert r2_data["passed_cases"] == 0
    assert r2_data["pass_rate"] == 0.0

    # Compare baseline vs candidate
    cmp_resp = client.get(
        f"/api/runs/compare?baseline_id={r1_data['id']}&candidate_id={r2_data['id']}"
    )
    assert cmp_resp.status_code == 200
    cmp_data = cmp_resp.json()
    assert cmp_data["regressions_count"] == 1
    assert cmp_data["pass_rate_delta"] == -1.0
    assert cmp_data["case_diffs"][0]["status_change"] == "regressed"
