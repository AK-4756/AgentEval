from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

GraderType = Literal["ast", "json_schema", "sandbox", "llm_judge"]
RunStatus = Literal["pending", "running", "completed", "failed"]


# --- TestCase ---


class TestCaseCreate(BaseModel):
    name: str = Field(..., min_length=1)
    input_prompt: str = Field(..., min_length=1)
    grader_type: GraderType = "ast"
    expected_symbols: list[str] | None = None
    expected_imports: list[str] | None = None
    expected_json_schema: dict[str, Any] | None = None
    expected_stdout: str | None = None
    test_harness_code: str | None = None
    judge_rubric: str | None = None
    judge_pass_threshold: float = Field(default=0.7, ge=0.0, le=1.0)


class TestCaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    input_prompt: str | None = Field(default=None, min_length=1)
    grader_type: GraderType | None = None
    expected_symbols: list[str] | None = None
    expected_imports: list[str] | None = None
    expected_json_schema: dict[str, Any] | None = None
    expected_stdout: str | None = None
    test_harness_code: str | None = None
    judge_rubric: str | None = None
    judge_pass_threshold: float | None = Field(default=None, ge=0.0, le=1.0)


class TestCaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    suite_id: int
    name: str
    input_prompt: str
    grader_type: GraderType
    expected_symbols: list[str] | None = None
    expected_imports: list[str] | None = None
    expected_json_schema: dict[str, Any] | None = None
    expected_stdout: str | None = None
    test_harness_code: str | None = None
    judge_rubric: str | None = None
    judge_pass_threshold: float = 0.7
    created_at: datetime


# --- PromptVersion ---


class PromptVersionCreate(BaseModel):
    version_tag: str = Field(..., min_length=1, max_length=100)
    system_prompt: str = Field(..., min_length=1)
    model_name: str = "gemini-2.5-flash"
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)


class PromptVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    suite_id: int
    version_tag: str
    system_prompt: str
    model_name: str
    temperature: float
    created_at: datetime


# --- TestSuite ---


class TestSuiteCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = None


class TestSuiteUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None


class TestSuiteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None
    created_at: datetime


class TestSuiteDetail(TestSuiteRead):
    test_cases: list[TestCaseRead] = Field(default_factory=list)
    prompt_versions: list[PromptVersionRead] = Field(default_factory=list)


# --- EvalRun & CaseResult ---


class EvalRunCreate(BaseModel):
    suite_id: int
    prompt_version_id: int
    mock_outputs: dict[int, str] | None = None
    mock_judge_outputs: dict[int, str] | None = None


class CaseResultRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: int
    test_case_id: int
    passed: bool
    score: float = Field(..., ge=0.0, le=1.0)
    generated_output: str
    sandbox_stdout: str | None = None
    sandbox_stderr: str | None = None
    sandbox_exit_code: int | None = None
    grader_details: dict[str, Any] | None = None
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    created_at: datetime


class EvalRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    suite_id: int
    prompt_version_id: int
    status: RunStatus
    total_cases: int
    passed_cases: int
    pass_rate: float
    p50_latency_ms: float
    p95_latency_ms: float
    total_tokens: int
    total_cost_usd: float
    created_at: datetime
    completed_at: datetime | None = None


class EvalRunDetail(EvalRunRead):
    case_results: list[CaseResultRead] = Field(default_factory=list)


# --- Regression Diff Contracts ---


class CaseDiffItem(BaseModel):
    test_case_id: int
    test_case_name: str
    baseline_passed: bool | None
    candidate_passed: bool | None
    status_change: Literal["regressed", "improved", "unchanged_pass", "unchanged_fail"]
    baseline_score: float | None
    candidate_score: float | None
    latency_delta_ms: float


class RunCompareResponse(BaseModel):
    baseline_run: EvalRunRead
    candidate_run: EvalRunRead
    pass_rate_delta: float
    p50_latency_delta_ms: float
    p95_latency_delta_ms: float
    cost_delta_usd: float
    regressions_count: int
    improvements_count: int
    case_diffs: list[CaseDiffItem] = Field(default_factory=list)
