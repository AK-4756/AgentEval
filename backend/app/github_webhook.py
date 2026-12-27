import hashlib
import hmac
import os
from typing import Literal

import httpx
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import CaseResult, EvalRun, PromptVersion, TestSuite
from app.runner import compare_eval_runs, execute_eval_run
from app.schemas import RunCompareResponse

PROCESSABLE_PR_ACTIONS = frozenset({"opened", "synchronize", "reopened"})

_STATUS_LABELS: dict[str, str] = {
    "regressed": "🔴 Regressed",
    "improved": "🟢 Improved",
    "unchanged_pass": "⚪ Pass",
    "unchanged_fail": "🟠 Fail",
}


class GitHubPullRequestRef(BaseModel):
    number: int
    title: str | None = None
    comments_url: str | None = None


class GitHubWebhookPayload(BaseModel):
    action: str
    pull_request: GitHubPullRequestRef | None = None
    suite_id: int | None = None
    baseline_run_id: int | None = None
    candidate_prompt_version_id: int | None = None
    mock_outputs: dict[int, str] | None = None


class GitHubWebhookResponse(BaseModel):
    status: Literal["processed", "ignored"]
    gate_passed: bool | None = None
    pr_number: int | None = None
    baseline_run_id: int | None = None
    candidate_run_id: int | None = None
    regressions_count: int = 0
    markdown_comment: str = ""
    posted_to_github: bool = False


def verify_github_signature(
    payload_body: bytes,
    signature_header: str | None,
    secret: str | None,
) -> bool:
    if not secret:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    digest = hmac.new(
        secret.encode("utf-8"),
        payload_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(f"sha256={digest}", signature_header)


def _format_case_outcome(passed: bool | None, score: float | None) -> str:
    if passed is None:
        return "—"
    label = "Pass" if passed else "Fail"
    if score is not None:
        return f"{label} ({score:.2f})"
    return label


def _signed(value: float, decimals: int, suffix: str = "") -> str:
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.{decimals}f}{suffix}"


def format_pr_regression_comment(
    compare: RunCompareResponse,
    suite_name: str,
    baseline_tag: str,
    candidate_tag: str,
    pr_number: int | None = None,
) -> str:
    gate_failed = compare.regressions_count > 0 or compare.pass_rate_delta < 0
    if gate_failed:
        header_status = (
            f"❌ AgentEval Gate: FAILED — {compare.regressions_count} regression(s) detected"
        )
    else:
        header_status = "✅ AgentEval Gate: PASSED"

    pr_part = f" · PR #{pr_number}" if pr_number is not None else ""
    base_pct = compare.baseline_run.pass_rate * 100
    cand_pct = compare.candidate_run.pass_rate * 100
    delta_pct = compare.pass_rate_delta * 100

    lines: list[str] = [
        f"## {header_status}",
        "",
        f"**Suite:** {suite_name}{pr_part}  ",
        f"**Comparison:** `{baseline_tag}` (Run #{compare.baseline_run.id}) → "
        f"`{candidate_tag}` (Run #{compare.candidate_run.id})",
        "",
        "### Summary Metrics",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Pass Rate | {base_pct:.1f}% → {cand_pct:.1f}% ({_signed(delta_pct, 1, '%')}) |",
        f"| Regressions | {compare.regressions_count} |",
        f"| Improvements | {compare.improvements_count} |",
        f"| p50 Latency Delta | {_signed(compare.p50_latency_delta_ms, 2, ' ms')} |",
        f"| p95 Latency Delta | {_signed(compare.p95_latency_delta_ms, 2, ' ms')} |",
        f"| Cost Delta | {_signed(compare.cost_delta_usd, 6, ' USD')} |",
        "",
        "### Per-Case Diff",
        "",
    ]

    if not compare.case_diffs:
        lines.append("_No test cases compared._")
    else:
        lines.extend(
            [
                "| Test Case | Baseline | Candidate | Status | Latency Delta |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for item in compare.case_diffs:
            base_cell = _format_case_outcome(item.baseline_passed, item.baseline_score)
            cand_cell = _format_case_outcome(item.candidate_passed, item.candidate_score)
            status_cell = _STATUS_LABELS.get(item.status_change, item.status_change)
            latency_cell = _signed(item.latency_delta_ms, 2, " ms")
            lines.append(
                f"| {item.test_case_name} | {base_cell} | {cand_cell} | "
                f"{status_cell} | {latency_cell} |"
            )

    return "\n".join(lines)


async def handle_pr_webhook(
    db: Session,
    payload: GitHubWebhookPayload,
) -> GitHubWebhookResponse:
    pr_number = payload.pull_request.number if payload.pull_request else None

    if payload.action not in PROCESSABLE_PR_ACTIONS:
        return GitHubWebhookResponse(status="ignored", pr_number=pr_number)

    if payload.suite_id is None:
        raise ValueError("suite_id is required to evaluate PR")

    suite = db.get(TestSuite, payload.suite_id)
    if suite is None:
        raise ValueError(f"TestSuite {payload.suite_id} not found")

    # Resolve baseline run
    if payload.baseline_run_id is not None:
        baseline_run = db.get(EvalRun, payload.baseline_run_id)
        if baseline_run is None:
            raise ValueError(f"Baseline EvalRun {payload.baseline_run_id} not found")
        if baseline_run.suite_id != suite.id:
            raise ValueError(
                f"Baseline EvalRun {payload.baseline_run_id} does not belong to TestSuite {suite.id}"
            )
    else:
        baseline_run = db.scalars(
            select(EvalRun)
            .where(EvalRun.suite_id == suite.id, EvalRun.status == "completed")
            .order_by(EvalRun.id.desc())
        ).first()
        if baseline_run is None:
            raise ValueError(f"No completed baseline run found for TestSuite {suite.id}")

    # Resolve candidate prompt version
    if payload.candidate_prompt_version_id is not None:
        candidate_pv = db.get(PromptVersion, payload.candidate_prompt_version_id)
        if candidate_pv is None:
            raise ValueError(
                f"PromptVersion {payload.candidate_prompt_version_id} not found"
            )
        if candidate_pv.suite_id != suite.id:
            raise ValueError(
                f"PromptVersion {payload.candidate_prompt_version_id} does not belong to TestSuite {suite.id}"
            )
    else:
        candidate_pv = db.scalars(
            select(PromptVersion)
            .where(PromptVersion.suite_id == suite.id)
            .order_by(PromptVersion.id.desc())
        ).first()
        if candidate_pv is None:
            raise ValueError(f"No PromptVersion found for TestSuite {suite.id}")

    # Execute candidate eval run
    candidate_run = await execute_eval_run(
        db=db,
        suite_id=suite.id,
        prompt_version_id=candidate_pv.id,
        mock_outputs=payload.mock_outputs,
    )

    # Reload both runs with case_results and test_case eagerly loaded
    stmt_opts = selectinload(EvalRun.case_results).selectinload(CaseResult.test_case)
    loaded_baseline = db.scalars(
        select(EvalRun).where(EvalRun.id == baseline_run.id).options(stmt_opts)
    ).first()
    loaded_candidate = db.scalars(
        select(EvalRun).where(EvalRun.id == candidate_run.id).options(stmt_opts)
    ).first()

    if loaded_baseline is None or loaded_candidate is None:
        raise ValueError("Failed to reload eval runs for comparison")

    compare = compare_eval_runs(loaded_baseline, loaded_candidate)

    baseline_pv = db.get(PromptVersion, loaded_baseline.prompt_version_id)
    baseline_tag = (
        baseline_pv.version_tag
        if baseline_pv is not None
        else f"prompt#{loaded_baseline.prompt_version_id}"
    )
    candidate_tag = candidate_pv.version_tag

    markdown_comment = format_pr_regression_comment(
        compare=compare,
        suite_name=suite.name,
        baseline_tag=baseline_tag,
        candidate_tag=candidate_tag,
        pr_number=pr_number,
    )
    gate_passed = compare.regressions_count == 0 and compare.pass_rate_delta >= 0

    posted_to_github = False
    github_token = os.getenv("GITHUB_TOKEN")
    comments_url = (
        payload.pull_request.comments_url if payload.pull_request is not None else None
    )
    if github_token and comments_url:
        async with httpx.AsyncClient(timeout=30.0) as client:
            gh_resp = await client.post(
                comments_url,
                headers={
                    "Authorization": f"Bearer {github_token}",
                    "Accept": "application/vnd.github+json",
                },
                json={"body": markdown_comment},
            )
            if 200 <= gh_resp.status_code < 300:
                posted_to_github = True

    return GitHubWebhookResponse(
        status="processed",
        gate_passed=gate_passed,
        pr_number=pr_number,
        baseline_run_id=loaded_baseline.id,
        candidate_run_id=loaded_candidate.id,
        regressions_count=compare.regressions_count,
        markdown_comment=markdown_comment,
        posted_to_github=posted_to_github,
    )
