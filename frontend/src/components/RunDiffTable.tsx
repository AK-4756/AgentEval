import { useCallback, useEffect, useState } from "react";
import {
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  GitCompare,
  Minus,
  Search,
  XCircle,
} from "lucide-react";
import { api } from "../api/client";
import type {
  CaseStatusChange,
  EvalRunRead,
  PromptVersionRead,
  RunCompareResponse,
} from "../types/api";

export interface RunDiffTableProps {
  selectedSuiteId: number | null;
  onInspectCase?: (
    testCaseId: number,
    baselineRunId: number,
    candidateRunId: number
  ) => void;
}

const STATUS_BADGES: Record<
  CaseStatusChange,
  { label: string; className: string; Icon: typeof CheckCircle2 }
> = {
  regressed: {
    label: "Regressed",
    className: "bg-rose-500/15 text-rose-300 ring-rose-500/30",
    Icon: ArrowDownRight,
  },
  improved: {
    label: "Improved",
    className: "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30",
    Icon: ArrowUpRight,
  },
  unchanged_pass: {
    label: "Pass",
    className: "bg-slate-700/40 text-emerald-300 ring-slate-600/50",
    Icon: CheckCircle2,
  },
  unchanged_fail: {
    label: "Fail",
    className: "bg-slate-700/40 text-rose-300 ring-slate-600/50",
    Icon: XCircle,
  },
};

function formatDelta(value: number, suffix: string, decimals = 2): string {
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(decimals)}${suffix}`;
}

export function RunDiffTable({
  selectedSuiteId,
  onInspectCase,
}: RunDiffTableProps) {
  const [runs, setRuns] = useState<EvalRunRead[]>([]);
  const [promptsById, setPromptsById] = useState<
    Record<number, PromptVersionRead>
  >({});
  const [baselineId, setBaselineId] = useState<number | null>(null);
  const [candidateId, setCandidateId] = useState<number | null>(null);
  const [comparison, setComparison] = useState<RunCompareResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadRunsForSuite = useCallback(async (suiteId: number) => {
    setLoading(true);
    setError(null);
    try {
      const [suiteDetail, runList] = await Promise.all([
        api.getSuite(suiteId),
        api.listRuns(suiteId),
      ]);
      const pMap: Record<number, PromptVersionRead> = {};
      for (const pv of suiteDetail.prompt_versions) {
        pMap[pv.id] = pv;
      }
      setPromptsById(pMap);
      setRuns(runList);

      if (runList.length >= 2) {
        setCandidateId(runList[0].id);
        setBaselineId(runList[1].id);
      } else if (runList.length === 1) {
        setCandidateId(runList[0].id);
        setBaselineId(runList[0].id);
      } else {
        setCandidateId(null);
        setBaselineId(null);
        setComparison(null);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load eval runs"
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selectedSuiteId !== null) {
      void loadRunsForSuite(selectedSuiteId);
    } else {
      setRuns([]);
      setPromptsById({});
      setBaselineId(null);
      setCandidateId(null);
      setComparison(null);
    }
  }, [selectedSuiteId, loadRunsForSuite]);

  useEffect(() => {
    if (baselineId === null || candidateId === null) {
      setComparison(null);
      return;
    }
    let cancelled = false;
    setError(null);
    api
      .compareRuns(baselineId, candidateId)
      .then((res) => {
        if (!cancelled) {
          setComparison(res);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : "Failed to compare runs"
          );
          setComparison(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [baselineId, candidateId]);

  const formatRunLabel = (run: EvalRunRead): string => {
    const pv = promptsById[run.prompt_version_id];
    const tag = pv ? pv.version_tag : `prompt #${run.prompt_version_id}`;
    return `Run #${run.id} (${tag}) — ${(run.pass_rate * 100).toFixed(0)}% pass`;
  };

  if (selectedSuiteId === null) {
    return (
      <div className="rounded-xl border border-dashed border-slate-800 bg-slate-900/40 p-10 text-center text-sm text-slate-400">
        Select a test suite first to compare prompt version runs.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
          {error}
        </div>
      )}

      {/* Selectors */}
      <div className="flex flex-col gap-4 rounded-xl border border-slate-800 bg-slate-900/70 p-4 sm:flex-row sm:items-end">
        <div className="flex-1">
          <label
            htmlFor="baseline-run"
            className="mb-1.5 block text-xs font-medium text-slate-400"
          >
            Baseline Run
          </label>
          <select
            id="baseline-run"
            disabled={loading || runs.length === 0}
            value={baselineId ?? ""}
            onChange={(e) =>
              setBaselineId(e.target.value ? Number(e.target.value) : null)
            }
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none disabled:opacity-50"
          >
            {runs.length === 0 ? (
              <option value="">No runs available</option>
            ) : (
              runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {formatRunLabel(r)}
                </option>
              ))
            )}
          </select>
        </div>

        <div className="hidden pb-2 text-slate-500 sm:block">
          <GitCompare className="h-5 w-5" />
        </div>

        <div className="flex-1">
          <label
            htmlFor="candidate-run"
            className="mb-1.5 block text-xs font-medium text-slate-400"
          >
            Candidate Run
          </label>
          <select
            id="candidate-run"
            disabled={loading || runs.length === 0}
            value={candidateId ?? ""}
            onChange={(e) =>
              setCandidateId(e.target.value ? Number(e.target.value) : null)
            }
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none disabled:opacity-50"
          >
            {runs.length === 0 ? (
              <option value="">No runs available</option>
            ) : (
              runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {formatRunLabel(r)}
                </option>
              ))
            )}
          </select>
        </div>
      </div>

      {/* KPI Deltas */}
      {comparison && (
        <>
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="text-xs text-slate-400">Pass Rate Delta</div>
              <div
                className={`mt-1 text-xl font-semibold ${
                  comparison.pass_rate_delta < 0
                    ? "text-rose-400"
                    : comparison.pass_rate_delta > 0
                      ? "text-emerald-400"
                      : "text-slate-200"
                }`}
              >
                {formatDelta(comparison.pass_rate_delta * 100, "%", 1)}
              </div>
              <div className="mt-1 text-xs text-slate-500">
                {(comparison.baseline_run.pass_rate * 100).toFixed(1)}% →{" "}
                {(comparison.candidate_run.pass_rate * 100).toFixed(1)}%
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="text-xs text-slate-400">Regressions</div>
              <div
                className={`mt-1 text-xl font-semibold ${
                  comparison.regressions_count > 0
                    ? "text-rose-400"
                    : "text-slate-200"
                }`}
              >
                {comparison.regressions_count}
              </div>
              <div className="mt-1 text-xs text-slate-500">
                {comparison.improvements_count} improved
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="text-xs text-slate-400">p50 Latency Delta</div>
              <div className="mt-1 text-xl font-semibold text-slate-100">
                {formatDelta(comparison.p50_latency_delta_ms, " ms", 1)}
              </div>
              <div className="mt-1 text-xs text-slate-500">
                p95: {formatDelta(comparison.p95_latency_delta_ms, " ms", 1)}
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="text-xs text-slate-400">Cost Delta</div>
              <div className="mt-1 text-xl font-semibold text-slate-100">
                {formatDelta(comparison.cost_delta_usd, " USD", 6)}
              </div>
              <div className="mt-1 text-xs text-slate-500">
                Total: ${comparison.candidate_run.total_cost_usd.toFixed(6)}
              </div>
            </div>
          </div>

          {/* Per-Case Diff Table */}
          <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/70">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-800 bg-slate-950/60 text-xs uppercase tracking-wide text-slate-400">
                  <tr>
                    <th className="px-4 py-3">Test Case</th>
                    <th className="px-4 py-3">Status Change</th>
                    <th className="px-4 py-3">Baseline</th>
                    <th className="px-4 py-3">Candidate</th>
                    <th className="px-4 py-3">Latency Δ</th>
                    {onInspectCase && <th className="px-4 py-3 text-right">Inspect</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {comparison.case_diffs.map((item) => {
                    const badge = STATUS_BADGES[item.status_change];
                    const BadgeIcon = badge.Icon;
                    return (
                      <tr
                        key={item.test_case_id}
                        className="transition hover:bg-slate-800/40"
                      >
                        <td className="px-4 py-3 font-medium text-slate-100">
                          {item.test_case_name}
                        </td>
                        <td className="px-4 py-3">
                          <span
                            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ${badge.className}`}
                          >
                            <BadgeIcon className="h-3.5 w-3.5" />
                            {badge.label}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-slate-300">
                          {item.baseline_passed === null ? (
                            <Minus className="h-4 w-4 text-slate-500" />
                          ) : item.baseline_passed ? (
                            <span className="text-emerald-400">
                              Pass ({(item.baseline_score ?? 0).toFixed(2)})
                            </span>
                          ) : (
                            <span className="text-rose-400">
                              Fail ({(item.baseline_score ?? 0).toFixed(2)})
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-3 text-slate-300">
                          {item.candidate_passed === null ? (
                            <Minus className="h-4 w-4 text-slate-500" />
                          ) : item.candidate_passed ? (
                            <span className="text-emerald-400">
                              Pass ({(item.candidate_score ?? 0).toFixed(2)})
                            </span>
                          ) : (
                            <span className="text-rose-400">
                              Fail ({(item.candidate_score ?? 0).toFixed(2)})
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-3 font-mono text-xs text-slate-300">
                          {formatDelta(item.latency_delta_ms, " ms", 1)}
                        </td>
                        {onInspectCase && baselineId !== null && candidateId !== null && (
                          <td className="px-4 py-3 text-right">
                            <button
                              type="button"
                              onClick={() =>
                                onInspectCase(
                                  item.test_case_id,
                                  baselineId,
                                  candidateId
                                )
                              }
                              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs font-medium text-slate-200 transition hover:border-indigo-500 hover:text-indigo-300"
                            >
                              <Search className="h-3.5 w-3.5" />
                              Inspect
                            </button>
                          </td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
