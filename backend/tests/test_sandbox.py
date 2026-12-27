import docker

from app.sandbox import evaluate_sandbox_result, run_in_sandbox


def _count_sandbox_containers() -> int:
    client = docker.from_env()
    try:
        containers = client.containers.list(
            all=True,
            filters={"label": "agenteval.sandbox=true"},
        )
        return len(containers)
    finally:
        client.close()


def test_sandbox_stdout_and_markdown_fence_extraction() -> None:
    raw = '```python\nprint("hello agenteval")\n```'
    result = run_in_sandbox(raw)
    assert result.exit_code == 0
    assert result.timed_out is False
    assert "hello agenteval" in result.stdout
    assert result.stderr == ""
    assert result.duration_ms > 0

    passed, score, details = evaluate_sandbox_result(
        result, expected_stdout="hello agenteval"
    )
    assert passed is True
    assert score == 1.0
    assert details["reason"] == "ok"

    passed_miss, score_miss, details_miss = evaluate_sandbox_result(
        result, expected_stdout="mismatch"
    )
    assert passed_miss is False
    assert score_miss == 0.0
    assert details_miss["reason"] == "stdout_mismatch"
    assert _count_sandbox_containers() == 0


def test_sandbox_stderr_and_nonzero_exit() -> None:
    result = run_in_sandbox('raise ValueError("boom")')
    assert result.exit_code != 0
    assert result.timed_out is False
    assert "ValueError: boom" in result.stderr

    passed, score, details = evaluate_sandbox_result(result)
    assert passed is False
    assert score == 0.0
    assert details["reason"] == "non_zero_exit_code"
    assert _count_sandbox_containers() == 0


def test_sandbox_test_harness_execution() -> None:
    raw_code = "def add(a, b):\n    return a + b"
    harness = "assert add(2, 3) == 5\nprint('PASS')"
    result = run_in_sandbox(raw_code, test_harness_code=harness)
    assert result.exit_code == 0
    assert "PASS" in result.stdout
    assert evaluate_sandbox_result(result, expected_stdout="PASS")[0] is True
    assert _count_sandbox_containers() == 0


def test_sandbox_timeout_kills_and_removes_container() -> None:
    result = run_in_sandbox("while True:\n    pass", timeout_seconds=2.0)
    assert result.timed_out is True
    assert result.exit_code == -1
    assert result.error is not None
    assert "timed out" in result.error.lower()
    assert _count_sandbox_containers() == 0


def test_sandbox_network_isolation() -> None:
    code = (
        "import urllib.request\n"
        'urllib.request.urlopen("http://1.1.1.1", timeout=2)\n'
    )
    result = run_in_sandbox(code, timeout_seconds=5.0)
    assert result.exit_code != 0
    assert result.timed_out is False
    assert _count_sandbox_containers() == 0


def test_sandbox_empty_code_payload_guard() -> None:
    result = run_in_sandbox("   \n  ")
    assert result.exit_code == -1
    assert result.timed_out is False
    assert result.duration_ms == 0.0
    assert result.error is not None
    assert _count_sandbox_containers() == 0
