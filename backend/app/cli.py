import argparse
import asyncio
import json
import sys
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

import app.models  # noqa: F401
from app.database import Base, SessionLocal, engine
from app.github_webhook import format_pr_regression_comment
from app.models import CaseResult, EvalRun, PromptVersion, TestSuite
from app.runner import compare_eval_runs, execute_eval_run


def _load_int_key_map(path_str: str) -> dict[int, str]:
    path = Path(path_str)
    if not path.is_file():
        raise FileNotFoundError(f"JSON file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}, got {type(data).__name__}")

    result: dict[int, str] = {}
    for key, value in data.items():
        try:
            int_key = int(key)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"Invalid test_case_id key '{key}' in {path}: expected integer"
            ) from exc
        if not isinstance(value, str):
            raise ValueError(
                f"Invalid value for key '{key}' in {path}: expected string"
            )
        result[int_key] = value
    return result


def _format_single_run_markdown(
    eval_run: EvalRun,
    suite_name: str,
    prompt_tag: str,
) -> str:
    pct = eval_run.pass_rate * 100
    return "\n".join(
        [
            f"## AgentEval Run #{eval_run.id}",
            "",
            f"**Suite:** {suite_name}  ",
            f"**Prompt Version:** `{prompt_tag}`",
            "",
            "| Metric | Value |",
            "| --- | --- |",
            f"| Pass Rate | {pct:.1f}% ({eval_run.passed_cases}/{eval_run.total_cases}) |",
            f"| p50 Latency | {eval_run.p50_latency_ms:.2f} ms |",
            f"| p95 Latency | {eval_run.p95_latency_ms:.2f} ms |",
            f"| Total Tokens | {eval_run.total_tokens} |",
            f"| Total Cost | ${eval_run.total_cost_usd:.6f} |",
        ]
    )


def _cmd_list_suites(db: Session) -> int:
    suites = list(
        db.scalars(
            select(TestSuite)
            .order_by(TestSuite.id.asc())
            .options(
                selectinload(TestSuite.test_cases),
                selectinload(TestSuite.prompt_versions),
                selectinload(TestSuite.eval_runs),
            )
        ).all()
    )
    if not suites:
        print("No test suites found.")
        return 0

    print("ID | Name | Cases | Prompts | Runs")
    print("---|------|-------|---------|-----")
    for s in suites:
        print(
            f"{s.id} | {s.name} | {len(s.test_cases)} | "
            f"{len(s.prompt_versions)} | {len(s.eval_runs)}"
        )
    return 0


def _cmd_run(db: Session, args: argparse.Namespace) -> int:
    mock_outputs = (
        _load_int_key_map(args.mock_outputs_file)
        if args.mock_outputs_file
        else None
    )
    mock_judge_outputs = (
        _load_int_key_map(args.mock_judge_file)
        if args.mock_judge_file
        else None
    )

    # Resolve baseline BEFORE creating the candidate run
    baseline_run_id: int | None = args.baseline_run_id
    if baseline_run_id is None and args.compare_latest:
        latest = db.scalars(
            select(EvalRun)
            .where(EvalRun.suite_id == args.suite_id, EvalRun.status == "completed")
            .order_by(EvalRun.id.desc())
        ).first()
        if latest is not None:
            baseline_run_id = latest.id

    candidate_run = asyncio.run(
        execute_eval_run(
            db=db,
            suite_id=args.suite_id,
            prompt_version_id=args.prompt_version_id,
            mock_outputs=mock_outputs,
            mock_judge_outputs=mock_judge_outputs,
        )
    )

    suite = db.get(TestSuite, args.suite_id)
    candidate_pv = db.get(PromptVersion, args.prompt_version_id)
    suite_name = suite.name if suite is not None else f"Suite #{args.suite_id}"
    candidate_tag = (
        candidate_pv.version_tag
        if candidate_pv is not None
        else f"prompt#{args.prompt_version_id}"
    )

    print(
        f"Run #{candidate_run.id} | Suite: {suite_name} | Prompt: {candidate_tag}"
    )
    print(
        f"Pass Rate: {candidate_run.passed_cases}/{candidate_run.total_cases} "
        f"({candidate_run.pass_rate * 100:.1f}%)"
    )
    print(
        f"Latency: p50={candidate_run.p50_latency_ms:.2f}ms, "
        f"p95={candidate_run.p95_latency_ms:.2f}ms"
    )
    print(
        f"Tokens: {candidate_run.total_tokens} | "
        f"Cost: ${candidate_run.total_cost_usd:.6f}"
    )

    exit_code = 0
    markdown_content = _format_single_run_markdown(
        candidate_run, suite_name, candidate_tag
    )

    if baseline_run_id is not None:
        stmt_opts = selectinload(EvalRun.case_results).selectinload(
            CaseResult.test_case
        )
        loaded_baseline = db.scalars(
            select(EvalRun).where(EvalRun.id == baseline_run_id).options(stmt_opts)
        ).first()
        loaded_candidate = db.scalars(
            select(EvalRun).where(EvalRun.id == candidate_run.id).options(stmt_opts)
        ).first()

        if loaded_baseline is None:
            raise ValueError(f"Baseline EvalRun {baseline_run_id} not found")
        if loaded_baseline.suite_id != args.suite_id:
            raise ValueError(
                f"Baseline EvalRun {baseline_run_id} does not belong to suite {args.suite_id}"
            )
        if loaded_candidate is None:
            raise ValueError(f"Candidate EvalRun {candidate_run.id} not found")

        compare = compare_eval_runs(loaded_baseline, loaded_candidate)
        baseline_pv = db.get(PromptVersion, loaded_baseline.prompt_version_id)
        baseline_tag = (
            baseline_pv.version_tag
            if baseline_pv is not None
            else f"prompt#{loaded_baseline.prompt_version_id}"
        )

        print(
            f"Diff vs Run #{loaded_baseline.id} ({baseline_tag}): "
            f"pass_rate_delta={compare.pass_rate_delta * 100:+.1f}%, "
            f"regressions={compare.regressions_count}, "
            f"improvements={compare.improvements_count}"
        )

        markdown_content = format_pr_regression_comment(
            compare=compare,
            suite_name=suite_name,
            baseline_tag=baseline_tag,
            candidate_tag=candidate_tag,
        )

        if args.fail_on_regression and (
            compare.regressions_count > 0 or compare.pass_rate_delta < 0
        ):
            print("Gate FAILED: regression detected.", file=sys.stderr)
            exit_code = 1

    if args.min_pass_rate is not None and candidate_run.pass_rate < args.min_pass_rate:
        print(
            f"Gate FAILED: pass_rate {candidate_run.pass_rate:.4f} "
            f"< min_pass_rate {args.min_pass_rate:.4f}",
            file=sys.stderr,
        )
        exit_code = 1

    if args.markdown_out:
        out_path = Path(args.markdown_out)
        out_path.write_text(markdown_content, encoding="utf-8")
        print(f"Markdown summary written to {out_path}")

    return exit_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="AgentEval CLI evaluation runner & regression gate.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("list-suites", help="List all test suites.")

    run_parser = subparsers.add_parser(
        "run", help="Execute an evaluation run and optionally gate on regressions."
    )
    run_parser.add_argument("--suite-id", type=int, required=True)
    run_parser.add_argument("--prompt-version-id", type=int, required=True)
    run_parser.add_argument("--mock-outputs-file", type=str, default=None)
    run_parser.add_argument("--mock-judge-file", type=str, default=None)
    run_parser.add_argument("--baseline-run-id", type=int, default=None)
    run_parser.add_argument("--compare-latest", action="store_true")
    run_parser.add_argument("--fail-on-regression", action="store_true")
    run_parser.add_argument("--min-pass-rate", type=float, default=None)
    run_parser.add_argument("--markdown-out", type=str, default=None)
    return parser


def main(
    argv: list[str] | None = None,
    session_factory: Callable[[], Session] | None = None,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    use_default = session_factory is None
    if use_default:
        Base.metadata.create_all(bind=engine)
        factory = SessionLocal
    else:
        factory = session_factory

    db = factory()
    try:
        if args.command == "list-suites":
            return _cmd_list_suites(db)
        if args.command == "run":
            return _cmd_run(db, args)
        parser.error(f"Unknown command: {args.command}")
        return 2
    except (ValueError, RuntimeError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
