import json
from collections.abc import Callable, Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.cli import main
from app.database import Base
from app.models import PromptVersion, TestCase, TestSuite


@pytest.fixture()
def cli_session_factory() -> Generator[Callable[[], Session], None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    try:
        yield TestingSessionLocal
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _seed_cli_suite(factory: Callable[[], Session]) -> dict[str, int]:
    db = factory()
    try:
        suite = TestSuite(name="CLI Test Suite", description="Offline CLI test")
        db.add(suite)
        db.flush()

        c_ast = TestCase(
            suite_id=suite.id,
            name="AST Check",
            input_prompt="Write foo()",
            grader_type="ast",
            expected_symbols=["foo"],
            expected_imports=["math"],
        )
        c_json = TestCase(
            suite_id=suite.id,
            name="JSON Check",
            input_prompt="Return status",
            grader_type="json_schema",
            expected_json_schema={
                "type": "object",
                "required": ["status"],
                "properties": {"status": {"type": "string"}},
            },
        )
        p1 = PromptVersion(
            suite_id=suite.id,
            version_tag="v1.0",
            system_prompt="Baseline",
        )
        p2 = PromptVersion(
            suite_id=suite.id,
            version_tag="v2.0",
            system_prompt="Candidate",
        )
        db.add_all([c_ast, c_json, p1, p2])
        db.commit()
        return {
            "suite_id": suite.id,
            "ast_case_id": c_ast.id,
            "json_case_id": c_json.id,
            "p1_id": p1.id,
            "p2_id": p2.id,
        }
    finally:
        db.close()


def test_cli_list_suites_empty_and_populated(
    cli_session_factory: Callable[[], Session],
    capsys: pytest.CaptureFixture[str],
) -> None:
    code_empty = main(["list-suites"], session_factory=cli_session_factory)
    assert code_empty == 0
    assert "No test suites found." in capsys.readouterr().out

    _seed_cli_suite(cli_session_factory)
    code_pop = main(["list-suites"], session_factory=cli_session_factory)
    assert code_pop == 0
    out = capsys.readouterr().out
    assert "CLI Test Suite" in out


def test_cli_passing_run_and_regression_gate(
    cli_session_factory: Callable[[], Session],
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    ids = _seed_cli_suite(cli_session_factory)

    pass_file = tmp_path / "pass_outputs.json"
    pass_file.write_text(
        json.dumps(
            {
                str(ids["ast_case_id"]): "import math\ndef foo():\n    return math.pi\n",
                str(ids["json_case_id"]): '{"status": "ok"}',
            }
        ),
        encoding="utf-8",
    )

    code_base = main(
        [
            "run",
            "--suite-id",
            str(ids["suite_id"]),
            "--prompt-version-id",
            str(ids["p1_id"]),
            "--mock-outputs-file",
            str(pass_file),
        ],
        session_factory=cli_session_factory,
    )
    assert code_base == 0
    out_base = capsys.readouterr().out
    assert "2/2" in out_base
    assert "100.0%" in out_base

    # Regressed candidate run -> exit code 1 + markdown output
    regress_file = tmp_path / "regress_outputs.json"
    regress_file.write_text(
        json.dumps(
            {
                str(ids["ast_case_id"]): "def broken(:\n    pass\n",
                str(ids["json_case_id"]): '{"status": "ok"}',
            }
        ),
        encoding="utf-8",
    )
    md_fail = tmp_path / "fail_summary.md"

    code_reg = main(
        [
            "run",
            "--suite-id",
            str(ids["suite_id"]),
            "--prompt-version-id",
            str(ids["p2_id"]),
            "--mock-outputs-file",
            str(regress_file),
            "--compare-latest",
            "--fail-on-regression",
            "--markdown-out",
            str(md_fail),
        ],
        session_factory=cli_session_factory,
    )
    assert code_reg == 1
    assert md_fail.exists()
    md_text = md_fail.read_text(encoding="utf-8")
    assert "FAILED" in md_text
    assert "Regressed" in md_text


def test_cli_passing_comparison(
    cli_session_factory: Callable[[], Session],
    tmp_path: Path,
) -> None:
    ids = _seed_cli_suite(cli_session_factory)
    pass_file = tmp_path / "pass_outputs.json"
    pass_file.write_text(
        json.dumps(
            {
                str(ids["ast_case_id"]): "import math\ndef foo():\n    return 1\n",
                str(ids["json_case_id"]): '{"status": "ok"}',
            }
        ),
        encoding="utf-8",
    )
    md_ok = tmp_path / "pass_summary.md"

    assert (
        main(
            [
                "run",
                "--suite-id",
                str(ids["suite_id"]),
                "--prompt-version-id",
                str(ids["p1_id"]),
                "--mock-outputs-file",
                str(pass_file),
            ],
            session_factory=cli_session_factory,
        )
        == 0
    )

    code = main(
        [
            "run",
            "--suite-id",
            str(ids["suite_id"]),
            "--prompt-version-id",
            str(ids["p2_id"]),
            "--mock-outputs-file",
            str(pass_file),
            "--compare-latest",
            "--fail-on-regression",
            "--markdown-out",
            str(md_ok),
        ],
        session_factory=cli_session_factory,
    )
    assert code == 0
    assert "PASSED" in md_ok.read_text(encoding="utf-8")


def test_cli_min_pass_rate_gate(
    cli_session_factory: Callable[[], Session],
    tmp_path: Path,
) -> None:
    ids = _seed_cli_suite(cli_session_factory)
    half_file = tmp_path / "half_outputs.json"
    half_file.write_text(
        json.dumps(
            {
                str(ids["ast_case_id"]): "def broken(:\n    pass\n",
                str(ids["json_case_id"]): '{"status": "ok"}',
            }
        ),
        encoding="utf-8",
    )

    code = main(
        [
            "run",
            "--suite-id",
            str(ids["suite_id"]),
            "--prompt-version-id",
            str(ids["p1_id"]),
            "--mock-outputs-file",
            str(half_file),
            "--min-pass-rate",
            "0.9",
        ],
        session_factory=cli_session_factory,
    )
    assert code == 1


def test_cli_invalid_inputs_return_exit_code_2(
    cli_session_factory: Callable[[], Session],
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    ids = _seed_cli_suite(cli_session_factory)

    # Missing file
    code_missing = main(
        [
            "run",
            "--suite-id",
            str(ids["suite_id"]),
            "--prompt-version-id",
            str(ids["p1_id"]),
            "--mock-outputs-file",
            str(tmp_path / "does_not_exist.json"),
        ],
        session_factory=cli_session_factory,
    )
    assert code_missing == 2
    assert capsys.readouterr().err.strip() != ""

    # Non-integer key in JSON
    bad_keys = tmp_path / "bad_keys.json"
    bad_keys.write_text(json.dumps({"abc": "hello"}), encoding="utf-8")
    code_bad_key = main(
        [
            "run",
            "--suite-id",
            str(ids["suite_id"]),
            "--prompt-version-id",
            str(ids["p1_id"]),
            "--mock-outputs-file",
            str(bad_keys),
        ],
        session_factory=cli_session_factory,
    )
    assert code_bad_key == 2
    assert capsys.readouterr().err.strip() != ""
