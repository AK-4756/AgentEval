import type {
  EvalRunCreate,
  EvalRunDetail,
  EvalRunRead,
  PromptVersionCreate,
  PromptVersionRead,
  RunCompareResponse,
  TestCaseCreate,
  TestCaseRead,
  TestSuiteCreate,
  TestSuiteDetail,
  TestSuiteRead,
} from "../types/api";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: HeadersInit = {
    "Content-Type": "application/json",
    ...(init?.headers ?? {}),
  };

  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });

  if (!res.ok) {
    let message = `Request failed with status ${res.status}`;
    try {
      const data = (await res.json()) as { detail?: unknown };
      if (typeof data?.detail === "string") {
        message = data.detail;
      }
    } catch {
      // Keep default status message when body is not JSON
    }
    throw new Error(message);
  }

  if (res.status === 204) {
    return undefined as T;
  }

  return (await res.json()) as T;
}

export const api = {
  // Suites
  listSuites: () => request<TestSuiteRead[]>("/api/suites"),
  getSuite: (id: number) => request<TestSuiteDetail>(`/api/suites/${id}`),
  createSuite: (payload: TestSuiteCreate) =>
    request<TestSuiteRead>("/api/suites", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteSuite: (id: number) =>
    request<void>(`/api/suites/${id}`, { method: "DELETE" }),

  // Cases
  createCase: (suiteId: number, payload: TestCaseCreate) =>
    request<TestCaseRead>(`/api/suites/${suiteId}/cases`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteCase: (caseId: number) =>
    request<void>(`/api/cases/${caseId}`, { method: "DELETE" }),

  // Prompts
  createPrompt: (suiteId: number, payload: PromptVersionCreate) =>
    request<PromptVersionRead>(`/api/suites/${suiteId}/prompts`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deletePrompt: (promptId: number) =>
    request<void>(`/api/prompts/${promptId}`, { method: "DELETE" }),

  // Runs & Diff
  listRuns: (suiteId?: number) => {
    const query = suiteId !== undefined ? `?suite_id=${suiteId}` : "";
    return request<EvalRunRead[]>(`/api/runs${query}`);
  },
  getRun: (runId: number) => request<EvalRunDetail>(`/api/runs/${runId}`),
  triggerRun: (payload: EvalRunCreate) =>
    request<EvalRunDetail>("/api/runs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  compareRuns: (baselineId: number, candidateId: number) =>
    request<RunCompareResponse>(
      `/api/runs/compare?baseline_id=${baselineId}&candidate_id=${candidateId}`
    ),
};
