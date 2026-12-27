import { useEffect, useState } from "react";
import { CheckCircle2, Clock, Coins, Terminal, X, XCircle } from "lucide-react";
import { api } from "../api/client";
import type { CaseResultRead, TestCaseRead } from "../types/api";

export interface TraceSelection {
  suiteId: number;
  testCaseId: number;
  baselineRunId: number;
  candidateRunId: number;
}

export interface TraceDrawerProps {
  selection: TraceSelection | null;
  onClose: () => void;
}

function ResultColumn({
  title,
  runId,
  result,
}: {
  title: string;
  runId: number;
  result: CaseResultRead | null;
}) {
  return (
    <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-950/70 p-4">
      <div className="flex items-center justify-between gap-2 border-b border-slate-800 pb-3">
        <div>
          <div className="text-xs uppercase tracking-wide text-slate-400">
            {title}
          </div>
          <div className="text-sm font-semibold text-slate-100">
            Run #{runId}
          </div>
        </div>
        {result ? (
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ${
              result.passed
                ? "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30"
                : "bg-rose-500/15 text-rose-300 ring-rose-500/30"
            }`}
          >
            {result.passed ? (
              <CheckCircle2 className="h-3.5 w-3.5" />
            ) : (
              <XCircle className="h-3.5 w-3.5" />
            )}
            {result.passed ? "Pass" : "Fail"} ({result.score.toFixed(2)})
          </span>
        ) : (
          <span className="text-xs text-slate-500">Not present</span>
        )}
      </div>

      {result && (
        <>
          <div className="flex flex-wrap gap-3 text-xs text-slate-400">
            <span className="inline-flex items-center gap-1">
              <Clock className="h-3.5 w-3.5" />
              {result.latency_ms.toFixed(1)} ms
            </span>
            <span>
              {result.prompt_tokens + result.completion_tokens} tokens
            </span>
            <span className="inline-flex items-center gap-1">
              <Coins className="h-3.5 w-3.5" />${result.cost_usd.toFixed(6)}
            </span>
          </div>

          <div>
            <div className="mb-1 text-xs font-medium text-slate-400">
              Generated Output
            </div>
            <pre className="max-h-56 overflow-auto rounded-lg border border-slate-800 bg-slate-900 p-3 font-mono text-xs text-slate-200 whitespace-pre-wrap">
              {result.generated_output || "(empty)"}
            </pre>
          </div>

          {(result.sandbox_stdout !== null ||
            result.sandbox_stderr !== null ||
            result.sandbox_exit_code !== null) && (
            <div className="space-y-2">
              <div className="flex items-center gap-1.5 text-xs font-medium text-slate-400">
                <Terminal className="h-3.5 w-3.5" />
                Sandbox (exit code: {result.sandbox_exit_code ?? "N/A"})
              </div>
              {result.sandbox_stdout && (
                <pre className="max-h-32 overflow-auto rounded-lg border border-slate-800 bg-slate-900 p-2.5 font-mono text-xs text-emerald-300 whitespace-pre-wrap">
                  {result.sandbox_stdout}
                </pre>
              )}
              {result.sandbox_stderr && (
                <pre className="max-h-32 overflow-auto rounded-lg border border-rose-500/30 bg-rose-950/30 p-2.5 font-mono text-xs text-rose-300 whitespace-pre-wrap">
                  {result.sandbox_stderr}
                </pre>
              )}
            </div>
          )}

          {result.grader_details && (
            <div>
              <div className="mb-1 text-xs font-medium text-slate-400">
                Grader Details
              </div>
              <pre className="max-h-48 overflow-auto rounded-lg border border-slate-800 bg-slate-900 p-3 font-mono text-xs text-slate-300 whitespace-pre-wrap">
                {JSON.stringify(result.grader_details, null, 2)}
              </pre>
            </div>
          )}
        </>
      )}
    </div>
  );
}

export function TraceDrawer({ selection, onClose }: TraceDrawerProps) {
  const [testCase, setTestCase] = useState<TestCaseRead | null>(null);
  const [baselineResult, setBaselineResult] = useState<CaseResultRead | null>(
    null
  );
  const [candidateResult, setCandidateResult] = useState<CaseResultRead | null>(
    null
  );
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!selection) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [selection, onClose]);

  useEffect(() => {
    if (!selection) return;
    let cancelled = false;
    setLoading(true);
    setError(null);

    Promise.all([
      api.getSuite(selection.suiteId),
      api.getRun(selection.baselineRunId),
      api.getRun(selection.candidateRunId),
    ])
      .then(([suite, baseRun, candRun]) => {
        if (cancelled) return;
        const tc =
          suite.test_cases.find((c) => c.id === selection.testCaseId) ?? null;
        setTestCase(tc);
        setBaselineResult(
          baseRun.case_results.find(
            (r) => r.test_case_id === selection.testCaseId
          ) ?? null
        );
        setCandidateResult(
          candRun.case_results.find(
            (r) => r.test_case_id === selection.testCaseId
          ) ?? null
        );
      })
      .catch((err) => {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : "Failed to load trace details"
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [selection]);

  if (!selection) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        className="absolute inset-0 bg-slate-950/75 backdrop-blur-sm"
        onClick={onClose}
      />
      <aside className="relative z-10 flex h-full w-full max-w-5xl flex-col border-l border-slate-800 bg-slate-900 shadow-2xl">
        <div className="flex items-start justify-between gap-4 border-b border-slate-800 px-6 py-4">
          <div className="min-w-0">
            <h2 className="truncate text-base font-semibold text-slate-100">
              {testCase ? testCase.name : `Test Case #${selection.testCaseId}`}
            </h2>
            {testCase && (
              <p className="mt-1 text-xs text-slate-400">
                Grader: <span className="font-mono text-indigo-300">{testCase.grader_type}</span>
                {" · "}
                {testCase.input_prompt}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close trace drawer"
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-slate-100"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6">
          {error && (
            <div className="mb-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
              {error}
            </div>
          )}

          {loading ? (
            <p className="py-12 text-center text-sm text-slate-400">
              Loading case trace...
            </p>
          ) : (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <ResultColumn
                title="Baseline"
                runId={selection.baselineRunId}
                result={baselineResult}
              />
              <ResultColumn
                title="Candidate"
                runId={selection.candidateRunId}
                result={candidateResult}
              />
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
