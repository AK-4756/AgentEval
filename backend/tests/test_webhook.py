import hashlib
import hmac
import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.github_webhook import format_pr_regression_comment
from app.schemas import EvalRunRead, RunCompareResponse


def _seed_suite_with_baseline(client: TestClient) -> dict[str, int]:
    suite_id = client.post(
        "/api/suites",
        json={"name": "PR Gate Suite", "description": "Offline webhook test"},
    ).json()["id"]

    ast_case_id = client.post(
        f"/api/suites/{suite_id}/cases",
        json={
            "name": "AST Helper Function",
            "input_prompt": "Write helper()",
            "grader_type": "ast",
            "expected_symbols": ["helper"],
            "expected_imports": ["math"],
        },
    ).json()["id"]

    json_case_id = client.post(
        f"/api/suites/{suite_id}/cases",
        json={
            "name": "JSON Response Schema",
            "input_prompt": "Return status object",
            "grader_type": "json_schema",
            "expected_json_schema": {
                "type": "object",
                "required": ["status"],
                "properties": {"status": {"type": "string"}},
            },
        },
    ).json()["id"]

    v1_prompt_id = client.post(
        f"/api/suites/{suite_id}/prompts",
        json={
            "version_tag": "v1.0",
            "system_prompt": "Baseline prompt",
            "model_name": "gemini-2.5-flash",
            "temperature": 0.0,
        },
    ).json()["id"]

    v2_prompt_id = client.post(
        f"/api/suites/{suite_id}/prompts",
        json={
            "version_tag": "v2.0",
            "system_prompt": "Candidate prompt",
            "model_name": "gemini-2.5-flash",
            "temperature": 0.0,
        },
    ).json()["id"]

    baseline_run_id = client.post(
        "/api/runs",
        json={
            "suite_id": suite_id,
            "prompt_version_id": v1_prompt_id,
            "mock_outputs": {
                str(ast_case_id): "import math\ndef helper():\n    return math.pi\n",
                str(json_case_id): '{"status": "ok"}',
            },
        },
    ).json()["id"]

    return {
        "suite_id": suite_id,
        "ast_case_id": ast_case_id,
        "json_case_id": json_case_id,
        "v1_prompt_id": v1_prompt_id,
        "v2_prompt_id": v2_prompt_id,
        "baseline_run_id": baseline_run_id,
    }


def test_webhook_pr_gate_passed(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GITHUB_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    seeded = _seed_suite_with_baseline(client)

    resp = client.post(
        "/api/webhooks/github",
        json={
            "action": "opened",
            "pull_request": {"number": 42, "title": "Update prompt"},
            "suite_id": seeded["suite_id"],
            "baseline_run_id": seeded["baseline_run_id"],
            "candidate_prompt_version_id": seeded["v2_prompt_id"],
            "mock_outputs": {
                str(seeded["ast_case_id"]): "import math\ndef helper():\n    return math.e\n",
                str(seeded["json_case_id"]): '{"status": "ok"}',
            },
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "processed"
    assert data["gate_passed"] is True
    assert data["regressions_count"] == 0
    assert data["pr_number"] == 42
    assert data["posted_to_github"] is False

    comment = data["markdown_comment"]
    assert "PASSED" in comment
    assert "PR #42" in comment
    assert "v1.0" in comment
    assert "v2.0" in comment
    assert "AST Helper Function" in comment
    assert "JSON Response Schema" in comment


def test_webhook_pr_gate_failed_regression(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GITHUB_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    seeded = _seed_suite_with_baseline(client)

    resp = client.post(
        "/api/webhooks/github",
        json={
            "action": "synchronize",
            "pull_request": {"number": 43, "title": "Broken prompt"},
            "suite_id": seeded["suite_id"],
            "baseline_run_id": seeded["baseline_run_id"],
            "candidate_prompt_version_id": seeded["v2_prompt_id"],
            "mock_outputs": {
                str(seeded["ast_case_id"]): "def broken(:\n    pass\n",
                str(seeded["json_case_id"]): '{"status": "ok"}',
            },
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "processed"
    assert data["gate_passed"] is False
    assert data["regressions_count"] == 1

    comment = data["markdown_comment"]
    assert "FAILED" in comment
    assert "Regressed" in comment
    assert "AST Helper Function" in comment


def test_webhook_ignored_action(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GITHUB_WEBHOOK_SECRET", raising=False)

    resp = client.post(
        "/api/webhooks/github",
        json={"action": "closed", "pull_request": {"number": 99}},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ignored"
    assert data["gate_passed"] is None
    assert data["pr_number"] == 99
    assert data["markdown_comment"] == ""


def test_webhook_hmac_signature_verification(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "super-secret-key"
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", secret)

    raw_bytes = json.dumps(
        {"action": "closed", "pull_request": {"number": 7}}
    ).encode("utf-8")

    # Missing signature header -> 401
    r_missing = client.post(
        "/api/webhooks/github",
        content=raw_bytes,
        headers={"Content-Type": "application/json"},
    )
    assert r_missing.status_code == 401

    # Invalid signature header -> 401
    r_bad = client.post(
        "/api/webhooks/github",
        content=raw_bytes,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": "sha256=deadbeef",
        },
    )
    assert r_bad.status_code == 401

    # Valid signature header -> 200 ignored
    sig = hmac.new(secret.encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()
    r_ok = client.post(
        "/api/webhooks/github",
        content=raw_bytes,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": f"sha256={sig}",
        },
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["status"] == "ignored"


def test_format_pr_regression_comment_empty_diffs() -> None:
    now = datetime.now(timezone.utc)
    run = EvalRunRead(
        id=1,
        suite_id=1,
        prompt_version_id=1,
        status="completed",
        total_cases=0,
        passed_cases=0,
        pass_rate=0.0,
        p50_latency_ms=0.0,
        p95_latency_ms=0.0,
        total_tokens=0,
        total_cost_usd=0.0,
        created_at=now,
        completed_at=now,
    )
    compare = RunCompareResponse(
        baseline_run=run,
        candidate_run=run,
        pass_rate_delta=0.0,
        p50_latency_delta_ms=0.0,
        p95_latency_delta_ms=0.0,
        cost_delta_usd=0.0,
        regressions_count=0,
        improvements_count=0,
        case_diffs=[],
    )
    md = format_pr_regression_comment(
        compare=compare,
        suite_name="Empty Suite",
        baseline_tag="v1.0",
        candidate_tag="v2.0",
    )
    assert "_No test cases compared._" in md
    assert "PASSED" in md
