import time
from dataclasses import dataclass
from typing import Any

import docker
from docker.errors import DockerException, ImageNotFound
from requests.exceptions import ConnectionError as RequestsConnectionError
from requests.exceptions import ReadTimeout

from app.graders import extract_code_block

SANDBOX_IMAGE = "python:3.12-alpine"
DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_MEM_LIMIT = "128m"
DEFAULT_NANO_CPUS = 500_000_000
DEFAULT_PIDS_LIMIT = 64


@dataclass
class SandboxResult:
    stdout: str
    stderr: str
    exit_code: int
    timed_out: bool
    duration_ms: float
    error: str | None = None


def run_in_sandbox(
    raw_code: str,
    test_harness_code: str | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    image: str = SANDBOX_IMAGE,
) -> SandboxResult:
    code = extract_code_block(raw_code, preferred_lang="python")
    if test_harness_code and test_harness_code.strip():
        script = f"{code}\n\n{test_harness_code.strip()}\n"
    else:
        script = code

    if not script.strip():
        return SandboxResult(
            stdout="",
            stderr="",
            exit_code=-1,
            timed_out=False,
            duration_ms=0.0,
            error="Empty code payload",
        )

    client = None
    container = None
    start = time.perf_counter()

    try:
        client = docker.from_env()
        container = client.containers.run(
            image=image,
            command=["python", "-c", script],
            detach=True,
            network_disabled=True,
            mem_limit=DEFAULT_MEM_LIMIT,
            nano_cpus=DEFAULT_NANO_CPUS,
            pids_limit=DEFAULT_PIDS_LIMIT,
            read_only=True,
            security_opt=["no-new-privileges:true"],
            labels={"agenteval.sandbox": "true"},
            stdout=True,
            stderr=True,
        )

        wait_result = container.wait(timeout=timeout_seconds)
        exit_code = int(wait_result.get("StatusCode", -1))
        stdout = container.logs(stdout=True, stderr=False).decode(
            "utf-8", errors="replace"
        )
        stderr = container.logs(stdout=False, stderr=True).decode(
            "utf-8", errors="replace"
        )
        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return SandboxResult(
            stdout=stdout,
            stderr=stderr,
            exit_code=exit_code,
            timed_out=False,
            duration_ms=duration_ms,
        )
    except (ReadTimeout, RequestsConnectionError, TimeoutError):
        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
        stdout = ""
        stderr = ""
        if container is not None:
            try:
                stdout = container.logs(stdout=True, stderr=False).decode(
                    "utf-8", errors="replace"
                )
                stderr = container.logs(stdout=False, stderr=True).decode(
                    "utf-8", errors="replace"
                )
            except Exception:
                pass
        return SandboxResult(
            stdout=stdout,
            stderr=stderr,
            exit_code=-1,
            timed_out=True,
            duration_ms=duration_ms,
            error=f"Execution timed out after {timeout_seconds}s",
        )
    except ImageNotFound as exc:
        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return SandboxResult(
            stdout="",
            stderr="",
            exit_code=-1,
            timed_out=False,
            duration_ms=duration_ms,
            error=f"Sandbox image not found: {exc}",
        )
    except DockerException as exc:
        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return SandboxResult(
            stdout="",
            stderr="",
            exit_code=-1,
            timed_out=False,
            duration_ms=duration_ms,
            error=f"Docker error: {exc}",
        )
    except Exception as exc:
        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return SandboxResult(
            stdout="",
            stderr="",
            exit_code=-1,
            timed_out=False,
            duration_ms=duration_ms,
            error=str(exc),
        )
    finally:
        if container is not None:
            try:
                container.remove(force=True)
            except Exception:
                pass
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


def evaluate_sandbox_result(
    result: SandboxResult,
    expected_stdout: str | None = None,
) -> tuple[bool, float, dict[str, Any]]:
    details: dict[str, Any] = {
        "exit_code": result.exit_code,
        "timed_out": result.timed_out,
        "duration_ms": result.duration_ms,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "error": result.error,
    }

    if result.timed_out:
        details["reason"] = "timed_out"
        return False, 0.0, details

    if result.error:
        details["reason"] = "execution_error"
        return False, 0.0, details

    if result.exit_code != 0:
        details["reason"] = "non_zero_exit_code"
        return False, 0.0, details

    if expected_stdout is not None:
        matched = expected_stdout.strip() in result.stdout.strip()
        details["expected_stdout"] = expected_stdout
        details["stdout_matched"] = matched
        if not matched:
            details["reason"] = "stdout_mismatch"
            return False, 0.0, details

    details["reason"] = "ok"
    return True, 1.0, details
