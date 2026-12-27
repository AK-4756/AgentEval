import pytest

from app.graders import (
    extract_code_block,
    grade_ast,
    grade_json_schema,
    grade_output,
)


# --- extract_code_block ---


def test_extract_code_block_with_surrounding_prose() -> None:
    raw = "Here is the solution:\n```python\ndef foo():\n    return 42\n```\nHope this helps!"
    assert extract_code_block(raw, preferred_lang="python") == "def foo():\n    return 42"


def test_extract_code_block_preferred_lang_case_insensitive_and_fallback() -> None:
    raw_multi = (
        "First:\n```text\nnot json\n```\n"
        'Second:\n```JSON\n{"ok": true}\n```\n'
    )
    assert extract_code_block(raw_multi, preferred_lang="json") == '{"ok": true}'

    raw_generic = "Result:\n```\nprint('hi')\n```\n"
    assert extract_code_block(raw_generic, preferred_lang="python") == "print('hi')"


def test_extract_code_block_no_fences_returns_stripped() -> None:
    assert extract_code_block("  \n  x = 1\n  ") == "x = 1"


# --- grade_ast ---


def test_grade_ast_valid_all_symbols_and_imports() -> None:
    code = (
        "```python\n"
        "import os.path as osp\n"
        "from fastapi import FastAPI\n\n"
        "class Service:\n"
        "    pass\n\n"
        "def sync_fn():\n"
        "    return osp.join('a', 'b')\n\n"
        "async def async_fn():\n"
        "    return FastAPI()\n"
        "```"
    )
    result = grade_ast(
        code,
        expected_symbols=["Service", "sync_fn", "async_fn"],
        expected_imports=["os", "os.path", "osp", "fastapi", "FastAPI"],
    )
    assert result.passed is True
    assert result.score == 1.0
    assert result.details["syntax_valid"] is True
    assert result.details["missing_symbols"] == []
    assert result.details["missing_imports"] == []


def test_grade_ast_valid_without_expected_constraints() -> None:
    result = grade_ast("x = 1 + 2", expected_symbols=None, expected_imports=None)
    assert result.passed is True
    assert result.score == 1.0
    assert result.details["syntax_valid"] is True


def test_grade_ast_syntax_error() -> None:
    result = grade_ast("def broken(:\n    pass", expected_symbols=["broken"])
    assert result.passed is False
    assert result.score == 0.0
    assert result.details["syntax_valid"] is False
    assert "SyntaxError" in result.details["error"]


def test_grade_ast_empty_output() -> None:
    result = grade_ast("   \n\t  ", expected_symbols=["foo"])
    assert result.passed is False
    assert result.score == 0.0
    assert result.details["syntax_valid"] is False


def test_grade_ast_missing_symbols_partial_score() -> None:
    code = "import math\ndef present_fn():\n    return math.pi\n"
    result = grade_ast(
        code,
        expected_symbols=["present_fn", "missing_fn"],
        expected_imports=["math"],
    )
    assert result.passed is False
    assert result.details["missing_symbols"] == ["missing_fn"]
    assert result.details["missing_imports"] == []
    assert result.score == round(3 / 4, 4)


def test_grade_ast_missing_imports_partial_score() -> None:
    code = "def fetch():\n    return None\n"
    result = grade_ast(
        code,
        expected_symbols=["fetch"],
        expected_imports=["httpx"],
    )
    assert result.passed is False
    assert result.details["missing_imports"] == ["httpx"]
    assert 0.0 < result.score < 1.0


# --- grade_json_schema ---


def test_grade_json_schema_valid_fenced() -> None:
    raw = '```json\n{"status": "ok", "count": 3}\n```'
    schema = {
        "type": "object",
        "required": ["status", "count"],
        "properties": {
            "status": {"type": "string"},
            "count": {"type": "integer"},
        },
    }
    result = grade_json_schema(raw, expected_json_schema=schema)
    assert result.passed is True
    assert result.score == 1.0
    assert result.details["json_valid"] is True
    assert result.details["schema_checked"] is True
    assert result.details["validation_errors"] == []


def test_grade_json_schema_invalid_json() -> None:
    result = grade_json_schema("{bad json", expected_json_schema={"type": "object"})
    assert result.passed is False
    assert result.score == 0.0
    assert result.details["json_valid"] is False
    assert "JSONDecodeError" in result.details["error"]


@pytest.mark.parametrize("schema", [None, {}])
def test_grade_json_schema_no_schema_provided(schema: dict | None) -> None:
    result = grade_json_schema('{"hello": "world"}', expected_json_schema=schema)
    assert result.passed is True
    assert result.score == 1.0
    assert result.details["schema_checked"] is False


def test_grade_json_schema_fails_validation() -> None:
    schema = {
        "type": "object",
        "required": ["status"],
        "properties": {"status": {"type": "string"}},
    }
    result = grade_json_schema('{"count": "wrong"}', expected_json_schema=schema)
    assert result.passed is False
    assert result.score == 0.0
    assert result.details["json_valid"] is True
    assert len(result.details["validation_errors"]) >= 1


def test_grade_json_schema_non_dict_root_array() -> None:
    schema = {"type": "array", "items": {"type": "integer"}}
    result = grade_json_schema("[1, 2, 3]", expected_json_schema=schema)
    assert result.passed is True
    assert result.score == 1.0


def test_grade_json_schema_invalid_schema_definition() -> None:
    result = grade_json_schema(
        '{"a": 1}',
        expected_json_schema={"type": "not_a_real_type"},
    )
    assert result.passed is False
    assert result.score == 0.0


# --- grade_output dispatcher ---


def test_grade_output_routes_and_errors() -> None:
    r_ast = grade_output("ast", "def ok(): pass", expected_symbols=["ok"])
    assert r_ast.passed is True

    r_json = grade_output(
        "json_schema",
        '{"k": 1}',
        expected_json_schema={"type": "object"},
    )
    assert r_json.passed is True

    with pytest.raises(NotImplementedError):
        grade_output("sandbox", "print(1)")

    with pytest.raises(NotImplementedError):
        grade_output("llm_judge", "some answer")

    with pytest.raises(ValueError, match="Unsupported grader_type"):
        grade_output("regex", "abc")
