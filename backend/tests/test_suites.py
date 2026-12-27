from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PromptVersion, TestCase


def test_health_check(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_suite_crud_and_conflicts(client: TestClient) -> None:
    # Create first suite
    r1 = client.post(
        "/api/suites",
        json={"name": "Alpha Suite", "description": "First suite"},
    )
    assert r1.status_code == 201
    suite1 = r1.json()
    assert suite1["name"] == "Alpha Suite"
    assert suite1["description"] == "First suite"
    assert "id" in suite1
    assert "created_at" in suite1

    # Duplicate name conflict
    r_dup = client.post("/api/suites", json={"name": "Alpha Suite"})
    assert r_dup.status_code == 409

    # Create second suite
    r2 = client.post("/api/suites", json={"name": "Beta Suite"})
    assert r2.status_code == 201
    suite2 = r2.json()

    # List suites in ascending id order
    r_list = client.get("/api/suites")
    assert r_list.status_code == 200
    listed = r_list.json()
    assert [s["id"] for s in listed] == [suite1["id"], suite2["id"]]

    # Detail view includes nested lists
    r_detail = client.get(f"/api/suites/{suite1['id']}")
    assert r_detail.status_code == 200
    detail = r_detail.json()
    assert detail["test_cases"] == []
    assert detail["prompt_versions"] == []

    # Not found
    assert client.get("/api/suites/9999").status_code == 404

    # Partial PATCH keeps name intact
    r_patch = client.patch(
        f"/api/suites/{suite1['id']}",
        json={"description": "Updated description"},
    )
    assert r_patch.status_code == 200
    patched = r_patch.json()
    assert patched["name"] == "Alpha Suite"
    assert patched["description"] == "Updated description"

    # PATCH duplicate name conflict
    r_patch_conflict = client.patch(
        f"/api/suites/{suite2['id']}",
        json={"name": "Alpha Suite"},
    )
    assert r_patch_conflict.status_code == 409

    # PATCH unknown id
    assert (
        client.patch("/api/suites/9999", json={"description": "nope"}).status_code
        == 404
    )


def test_case_crud(client: TestClient) -> None:
    suite_id = client.post("/api/suites", json={"name": "Case Suite"}).json()["id"]

    # Create case with JSON fields
    payload = {
        "name": "Fibonacci AST",
        "input_prompt": "Write a fib(n) function",
        "grader_type": "ast",
        "expected_symbols": ["fib"],
        "expected_imports": ["math"],
        "expected_json_schema": {"type": "object"},
    }
    r_create = client.post(f"/api/suites/{suite_id}/cases", json=payload)
    assert r_create.status_code == 201
    case = r_create.json()
    assert case["suite_id"] == suite_id
    assert case["grader_type"] == "ast"
    assert case["expected_symbols"] == ["fib"]
    assert case["expected_imports"] == ["math"]
    assert case["expected_json_schema"] == {"type": "object"}

    # Unknown suite
    assert (
        client.post(
            "/api/suites/9999/cases",
            json={"name": "X", "input_prompt": "Y"},
        ).status_code
        == 404
    )

    # List cases
    r_list = client.get(f"/api/suites/{suite_id}/cases")
    assert r_list.status_code == 200
    assert len(r_list.json()) == 1

    # Partial PATCH
    r_patch = client.patch(
        f"/api/cases/{case['id']}",
        json={"name": "Fibonacci Updated"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["name"] == "Fibonacci Updated"
    assert r_patch.json()["input_prompt"] == "Write a fib(n) function"

    # PATCH unknown id
    assert (
        client.patch("/api/cases/9999", json={"name": "Missing"}).status_code == 404
    )

    # Delete and verify repeat delete is 404
    assert client.delete(f"/api/cases/{case['id']}").status_code == 204
    assert client.delete(f"/api/cases/{case['id']}").status_code == 404


def test_prompt_version_crud_and_unique_constraint(client: TestClient) -> None:
    suite1_id = client.post("/api/suites", json={"name": "Prompt Suite 1"}).json()["id"]
    suite2_id = client.post("/api/suites", json={"name": "Prompt Suite 2"}).json()["id"]

    prompt_payload = {
        "version_tag": "v1.0",
        "system_prompt": "You are a helpful coding assistant.",
        "model_name": "gemini-2.5-flash",
        "temperature": 0.2,
    }
    r1 = client.post(f"/api/suites/{suite1_id}/prompts", json=prompt_payload)
    assert r1.status_code == 201
    p1 = r1.json()
    assert p1["version_tag"] == "v1.0"
    assert p1["temperature"] == 0.2

    # Duplicate version_tag in same suite -> 409
    r_dup = client.post(f"/api/suites/{suite1_id}/prompts", json=prompt_payload)
    assert r_dup.status_code == 409

    # Same version_tag in different suite -> 201
    r2 = client.post(f"/api/suites/{suite2_id}/prompts", json=prompt_payload)
    assert r2.status_code == 201

    # List prompts
    r_list = client.get(f"/api/suites/{suite1_id}/prompts")
    assert r_list.status_code == 200
    assert len(r_list.json()) == 1

    # Delete and repeat delete
    assert client.delete(f"/api/prompts/{p1['id']}").status_code == 204
    assert client.delete(f"/api/prompts/{p1['id']}").status_code == 404


def test_cascade_delete_suite_removes_children(
    client: TestClient,
    db_session: Session,
) -> None:
    suite_id = client.post("/api/suites", json={"name": "Cascade Suite"}).json()["id"]

    r_case = client.post(
        f"/api/suites/{suite_id}/cases",
        json={"name": "Child Case", "input_prompt": "Say hello"},
    )
    assert r_case.status_code == 201

    r_prompt = client.post(
        f"/api/suites/{suite_id}/prompts",
        json={"version_tag": "v1", "system_prompt": "Be concise"},
    )
    assert r_prompt.status_code == 201

    # Verify detail view has both children before delete
    detail = client.get(f"/api/suites/{suite_id}").json()
    assert len(detail["test_cases"]) == 1
    assert len(detail["prompt_versions"]) == 1

    # Delete parent suite
    assert client.delete(f"/api/suites/{suite_id}").status_code == 204

    # Verify child rows are gone from DB
    remaining_cases = db_session.scalars(
        select(TestCase).where(TestCase.suite_id == suite_id)
    ).all()
    remaining_prompts = db_session.scalars(
        select(PromptVersion).where(PromptVersion.suite_id == suite_id)
    ).all()
    assert remaining_cases == []
    assert remaining_prompts == []
