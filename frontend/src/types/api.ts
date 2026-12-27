export type GraderType = "ast" | "json_schema" | "sandbox" | "llm_judge";

export type RunStatus = "pending" | "running" | "completed" | "failed";

export type CaseStatusChange =
  | "regressed"
  | "improved"
  | "unchanged_pass"
  | "unchanged_fail";

// --- TestCase ---

export interface TestCaseCreate {
  name: string;
  input_prompt: string;
  grader_type?: GraderType;
  expected_symbols?: string[] | null;
  expected_imports?: string[] | null;
  expected_json_schema?: Record<string, unknown> | null;
  expected_stdout?: string | null;
  test_harness_code?: string | null;
  judge_rubric?: string | null;
  judge_pass_threshold?: number;
}

export interface TestCaseUpdate {
  name?: string;
  input_prompt?: string;
  grader_type?: GraderType;
  expected_symbols?: string[] | null;
  expected_imports?: string[] | null;
  expected_json_schema?: Record<string, unknown> | null;
  expected_stdout?: string | null;
  test_harness_code?: string | null;
  judge_rubric?: string | null;
  judge_pass_threshold?: number | null;
}

export interface TestCaseRead {
  id: number;
  suite_id: number;
  name: string;
  input_prompt: string;
  grader_type: GraderType;
  expected_symbols: string[] | null;
  expected_imports: string[] | null;
  expected_json_schema: Record<string, unknown> | null;
  expected_stdout: string | null;
  test_harness_code: string | null;
  judge_rubric: string | null;
  judge_pass_threshold: number;
  created_at: string;
}

// --- PromptVersion ---

export interface PromptVersionCreate {
  version_tag: string;
  system_prompt: string;
  model_name?: string;
  temperature?: number;
}

export interface PromptVersionRead {
  id: number;
  suite_id: number;
  version_tag: string;
  system_prompt: string;
  model_name: string;
  temperature: number;
  created_at: string;
}

// --- TestSuite ---

export interface TestSuiteCreate {
  name: string;
  description?: string | null;
}

export interface TestSuiteUpdate {
  name?: string;
  description?: string | null;
}

export interface TestSuiteRead {
  id: number;
  name: string;
  description: string | null;
  created_at: string;
}

export interface TestSuiteDetail extends TestSuiteRead {
  test_cases: TestCaseRead[];
  prompt_versions: PromptVersionRead[];
}

// --- EvalRun & CaseResult ---

export interface EvalRunCreate {
  suite_id: number;
  prompt_version_id: number;
  mock_outputs?: Record<number, string> | null;
  mock_judge_outputs?: Record<number, string> | null;
}

export interface CaseResultRead {
  id: number;
  run_id: number;
  test_case_id: number;
  passed: boolean;
  score: number;
  generated_output: string;
  sandbox_stdout: string | null;
  sandbox_stderr: string | null;
  sandbox_exit_code: number | null;
  grader_details: Record<string, unknown> | null;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
  created_at: string;
}

export interface EvalRunRead {
  id: number;
  suite_id: number;
  prompt_version_id: number;
  status: RunStatus;
  total_cases: number;
  passed_cases: number;
  pass_rate: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  total_tokens: number;
  total_cost_usd: number;
  created_at: string;
  completed_at: string | null;
}

export interface EvalRunDetail extends EvalRunRead {
  case_results: CaseResultRead[];
}

// --- Regression Diff ---

export interface CaseDiffItem {
  test_case_id: number;
  test_case_name: string;
  baseline_passed: boolean | null;
  candidate_passed: boolean | null;
  status_change: CaseStatusChange;
  baseline_score: number | null;
  candidate_score: number | null;
  latency_delta_ms: number;
}

export interface RunCompareResponse {
  baseline_run: EvalRunRead;
  candidate_run: EvalRunRead;
  pass_rate_delta: number;
  p50_latency_delta_ms: number;
  p95_latency_delta_ms: number;
  cost_delta_usd: number;
  regressions_count: number;
  improvements_count: number;
  case_diffs: CaseDiffItem[];
}
