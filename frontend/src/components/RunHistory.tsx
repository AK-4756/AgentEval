import { useCallback, useEffect, useState } from "react";
import { GitCompare, History, TrendingUp } from "lucide-react";
import { api } from "../api/client";
import type { EvalRunRead, PromptVersionRead } from "../types/api";

export interface RunHistoryProps {
  selectedSuiteId: number | null;
  refreshKey?: number;
  onCompareRuns?: (baselineRunId: number, candidateRunId: number) => void;
}

function PassRateTrendChart({
  runs,
  promptsById,
}: {
  runs: EvalRunRead[];
  promptsById: Record<number, PromptVersionRead>;
}) {
  const ordered = [...runs].reverse(); // oldest -> newest
  const width = 640;
  const height = 180;
  const padX = 40;
  const padY = 24;
  const plotW = width - padX * 2;
  const plotH = height - padY * 2;

  if (ordered.length === 0) {
    return (
      <p className="py-8 text-center text-sm text-slate-400">
        No runs recorded yet to plot a trend.
      </p>
    );
  }

  const getX = (idx: number): number =>
    ordered.length === 1
      ? padX + plotW / 2
      : padX + (idx / (ordered.length - 1)) * plotW;

  const getY = (passRate: number): number =>
    padY + (1 - Math.max(0, Math.min(1, passRate))) * plotH;

  const points = ordered.map((r, i) => `${getX(i)},${getY(r.pass_rate)}`).join(" ");

  return (
    <div className="w-full overflow-x-auto">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-44 w-full min-w-[420px]"
        role="img"
        aria-label="Pass rate trend chart"
      >
        {[0, 0.25, 0.5, 0.75, 1].map((tick) => {
          const y = getY(tick);
          return (
            <g key={tick}>
              <line
                x1={padX}
                y1={y}
                x2={width - padX}
                y2={y}
                stroke="rgb(30 41 59)"
                strokeWidth="1"
              />
              <text
                x={padX - 8}
                y={y + 4}
                textAnchor="end"
                fontSize="10"
                fill="rgb(148 163 184)"
              >
                {Math.round(tick * 100)}%
              </text>
            </g>
          );
        })}

        {ordered.length > 1 && (
          <polyline
            fill="none"
            stroke="rgb(99 102 241)"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            points={points}
          />
        )}

        {ordered.map((r, i) => {
          const cx = getX(i);
          const cy = getY(r.pass_rate);
          const pct = (r.pass_rate * 100).toFixed(0);
          const tag = promptsById[r.prompt_version_id]?.version_tag ?? `#${r.id}`;
          const dotColor =
            r.pass_rate >= 0.8
              ? "rgb(52 211 153)"
              : r.pass_rate >= 0.5
                ? "rgb(251 191 36)"
                : "rgb(251 113 133)";
          return (
            <g key={r.id}>
              <circle cx={cx} cy={cy} r="5" fill={dotColor} stroke="rgb(15 23 42)" strokeWidth="2">
                <title>{`Run #${r.id} (${tag}): ${pct}%`}</title>
              </circle>
              <text
                x={cx}
                y={height - 6}
                textAnchor="middle"
                fontSize="10"
                fill="rgb(148 163 184)"
              >
                #{r.id}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function RunHistory({
  selectedSuiteId,
  refreshKey = 0,
  onCompareRuns,
}: RunHistoryProps) {
  const [runs, setRuns] = useState<EvalRunRead[]>([]);
  const [promptsById, setPromptsById] = useState<
    Record<number, PromptVersionRead>
  >({});
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadHistory = useCallback(async (suiteId: number) => {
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
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load run history"
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selectedSuiteId !== null) {
      void loadHistory(selectedSuiteId);
    } else {
      setRuns([]);
      setPromptsById({});
    }
  }, [selectedSuiteId, refreshKey, loadHistory]);

  if (selectedSuiteId === null) {
    return (
      <div className="rounded-xl border border-dashed border-slate-800 bg-slate-900/40 p-10 text-center text-sm text-slate-400">
        Select a test suite to view its evaluation run history and pass-rate
        trend.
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

      {/* Trend Chart */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
        <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-200">
          <TrendingUp className="h-4 w-4 text-indigo-400" />
          Pass-Rate Trend
        </h2>
        {loading ? (
          <p className="py-8 text-center text-sm text-slate-400">
            Loading trend...
          </p>
        ) : (
          <PassRateTrendChart runs={runs} promptsById={promptsById} />
        )}
      </div>

      {/* Runs Table */}
      <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/70">
        <div className="border-b border-slate-800 px-5 py-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-200">
            <History className="h-4 w-4 text-emerald-400" />
            Run History ({runs.length})
          </h2>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 bg-slate-950/60 text-xs uppercase tracking-wide text-slate-400">
              <tr>
                <th className="px-4 py-3">Run</th>
                <th className="px-4 py-3">Prompt Version</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Pass Rate</th>
                <th className="px-4 py-3">p50 / p95</th>
                <th className="px-4 py-3">Cost</th>
                {onCompareRuns && (
                  <th className="px-4 py-3 text-right">Compare</th>
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {runs.length === 0 ? (
                <tr>
                  <td
                    colSpan={onCompareRuns ? 7 : 6}
                    className="px-4 py-8 text-center text-sm text-slate-400"
                  >
                    No evaluation runs yet for this suite.
                  </td>
                </tr>
              ) : (
                runs.map((run, idx) => {
                  const pv = promptsById[run.prompt_version_id];
                  const prevRun = runs[idx + 1];
                  const pct = (run.pass_rate * 100).toFixed(1);
                  const rateColor =
                    run.pass_rate >= 0.8
                      ? "text-emerald-400"
                      : run.pass_rate >= 0.5
                        ? "text-amber-400"
                        : "text-rose-400";
                  return (
                    <tr
                      key={run.id}
                      className="transition hover:bg-slate-800/40"
                    >
                      <td className="px-4 py-3 font-medium text-slate-100">
                        #{run.id}
                      </td>
                      <td className="px-4 py-3">
                        <span className="rounded bg-indigo-500/15 px-2 py-0.5 text-xs font-medium text-indigo-300 ring-1 ring-indigo-500/30">
                          {pv ? pv.version_tag : `prompt #${run.prompt_version_id}`}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-xs capitalize text-slate-300">
                        {run.status}
                      </td>
                      <td className={`px-4 py-3 font-semibold ${rateColor}`}>
                        {pct}% ({run.passed_cases}/{run.total_cases})
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-slate-300">
                        {run.p50_latency_ms.toFixed(0)} /{" "}
                        {run.p95_latency_ms.toFixed(0)} ms
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-slate-300">
                        ${run.total_cost_usd.toFixed(6)}
                      </td>
                      {onCompareRuns && (
                        <td className="px-4 py-3 text-right">
                          {prevRun ? (
                            <button
                              type="button"
                              onClick={() => onCompareRuns(prevRun.id, run.id)}
                              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs font-medium text-slate-200 transition hover:border-indigo-500 hover:text-indigo-300"
                            >
                              <GitCompare className="h-3.5 w-3.5" />
                              vs #{prevRun.id}
                            </button>
                          ) : (
                            <span className="text-xs text-slate-500">—</span>
                          )}
                        </td>
                      )}
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
