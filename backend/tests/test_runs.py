from fastapi.testclient import TestClient


def test_full_multi_grader_run_and_regression_compare(client: TestClient) -> None:
    suite_id = client.post(
        "/api/suites",
        json={"name": "Multi-Grader Suite", "description": "AST + JSON + Sandbox"},
    ).json()["id"]

    c_ast = client.post(
        f"/api/suites/{suite_id}/cases",
        json={
            "name": "AST Check",
            "input_prompt": "Write add(a, b)",
            "grader_type": "ast",
            "expected_symbols": ["add"],
            "expected_imports": ["math"],
        },
    ).json()

    c_json = client.post(
        f"/api/suites/{suite_id}/cases",
        json={
            "name": "JSON Check",
            "input_prompt": "Return status json",
            "grader_type": "json_schema",
            "expected_json_schema": {
                "type": "object",
                "required": ["status"],
                "properties": {"status": {"type": "string"}},
            },
        },
    ).json()

    c_sb = client.post(
        f"/api/suites/{suite_id}/cases",
        json={
            "name": "Sandbox Check",
            "input_prompt": "Print 42",
            "grader_type": "sandbox",
            "expected_stdout": "42",
            "test_harness_code": "assert compute() == 42\nprint(compute())",
        },
    ).json()

    p_v1 = client.post(
        f"/api/suites/{suite_id}/prompts",
        json={
            "version_tag": "v1.0",
            "system_prompt": "You are a precise coder.",
            "model_name": "gemini-2.5-flash",
            "temperature": 0.0,
        },
    ).json()

    p_v2 = client.post(
        f"/api/suites/{suite_id}/prompts",
        json={
            "version_tag": "v2.0",
            "system_prompt": "You are a terse coder.",
            "model_name": "gemini-2.5-flash",
            "temperature": 0.0,
        },
    ).json()

    # Run v1.0 — all 3 pass
    r_v1 = client.post(
        "/api/runs",
        json={
            "suite_id": suite_id,
            "prompt_version_id": p_v1["id"],
            "mock_outputs": {
                str(c_ast["id"]): "import math\ndef add(a, b):\n    return math.fsum([a, b])\n",
                str(c_json["id"]): '```json\n{"status": "ok"}\n```',
                str(c_sb["id"]): "def compute():\n    return 42\n",
            },
        },
    )
    assert r_v1.status_code == 201
    v1_run = r_v1.json()
    assert v1_run["status"] == "completed"
    assert v1_run["total_cases"] == 3
    assert v1_run["passed_cases"] == 3
    assert v1_run["pass_rate"] == 1.0
    assert v1_run["p50_latency_ms"] > 0
    assert v1_run["total_tokens"] > 0
    assert v1_run["total_cost_usd"] > 0
    assert len(v1_run["case_results"]) == 3

    # Verify GET /api/runs/{run_id} and GET /api/runs?suite_id=...
    r_detail = client.get(f"/api/runs/{v1_run['id']}")
    assert r_detail.status_code == 200
    assert r_detail.json()["id"] == v1_run["id"]
    assert len(r_detail.json()["case_results"]) == 3

    r_list = client.get(f"/api/runs?suite_id={suite_id}")
    assert r_list.status_code == 200
    assert len(r_list.json()) == 1

    # Run v2.0 — AST regresses (syntax error), Sandbox regresses (assertion fail), JSON passes
    r_v2 = client.post(
        "/api/runs",
        json={
            "suite_id": suite_id,
            "prompt_version_id": p_v2["id"],
            "mock_outputs": {
                str(c_ast["id"]): "def broken(:\n    pass\n",
                str(c_json["id"]): '{"status": "ok"}',
                str(c_sb["id"]): "def compute():\n    return 99\n",
            },
        },
    )
    assert r_v2.status_code == 201
    v2_run = r_v2.json()
    assert v2_run["passed_cases"] == 1

    # Compare v1 vs v2
    r_cmp = client.get(
        f"/api/runs/compare?baseline_id={v1_run['id']}&candidate_id={v2_run['id']}"
    )
    assert r_cmp.status_code == 200
    cmp_data = r_cmp.json()
    assert cmp_data["regressions_count"] == 2
    assert cmp_data["improvements_count"] == 0
    assert cmp_data["pass_rate_delta"] < 0
    statuses = [item["status_change"] for item in cmp_data["case_diffs"]]
    assert statuses.count("regressed") == 2
    assert statuses.count("unchanged_pass") == 1


def test_run_error_handling_and_empty_suite(client: TestClient) -> None:
    suite_a = client.post("/api/suites", json={"name": "Suite A"}).json()["id"]
    suite_b = client.post("/api/suites", json={"name": "Suite B"}).json()["id"]

    p_a = client.post(
        f"/api/suites/{suite_a}/prompts",
        json={"version_tag": "v1", "system_prompt": "sys A"},
    ).json()["id"]
    p_b = client.post(
        f"/api/suites/{suite_b}/prompts",
        json={"version_tag": "v1", "system_prompt": "sys B"},
    ).json()["id"]

    # Nonexistent suite_id
    assert (
        client.post(
            "/api/runs",
            json={"suite_id": 9999, "prompt_version_id": p_a},
        ).status_code
        == 404
    )

    # Mismatched prompt_version_id
    assert (
        client.post(
            "/api/runs",
            json={"suite_id": suite_a, "prompt_version_id": p_b},
        ).status_code
        == 404
    )

    # Missing run
    assert client.get("/api/runs/9999").status_code == 404

    # Missing compare runs
    assert (
        client.get("/api/runs/compare?baseline_id=9998&candidate_id=9999").status_code
        == 404
    )

    # Empty suite runs complete cleanly
    run_a = client.post(
        "/api/runs",
        json={"suite_id": suite_a, "prompt_version_id": p_a},
    )
    assert run_a.status_code == 201
    assert run_a.json()["status"] == "completed"
    assert run_a.json()["total_cases"] == 0
    assert run_a.json()["pass_rate"] == 0.0

    run_b = client.post(
        "/api/runs",
        json={"suite_id": suite_b, "prompt_version_id": p_b},
    )
    assert run_b.status_code == 201

    # Compare across different suites -> 400
    r_diff_suites = client.get(
        f"/api/runs/compare?baseline_id={run_a.json()['id']}&candidate_id={run_b.json()['id']}"
    )
    assert r_diff_suites.status_code == 400
