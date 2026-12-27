import { useEffect, useState } from "react";
import { Loader2, Play, X } from "lucide-react";
import { api } from "../api/client";
import type { EvalRunDetail, TestSuiteDetail } from "../types/api";

export interface TriggerRunModalProps {
  suite: TestSuiteDetail;
  isOpen: boolean;
  onClose: () => void;
  onRunCompleted: (run: EvalRunDetail) => void;
}

export function TriggerRunModal({
  suite,
  isOpen,
  onClose,
  onRunCompleted,
}: TriggerRunModalProps) {
  const [promptVersionId, setPromptVersionId] = useState<number | null>(
    suite.prompt_versions[0]?.id ?? null
  );
  const [useMockOutputs, setUseMockOutputs] = useState<boolean>(false);
  const [mockOutputsJson, setMockOutputsJson] = useState<string>("");
  const [mockJudgeJson, setMockJudgeJson] = useState<string>("");
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (isOpen) {
      setPromptVersionId(suite.prompt_versions[0]?.id ?? null);
      setError(null);
    }
  }, [isOpen, suite]);

  useEffect(() => {
    if (!isOpen) return;
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !submitting) onClose();
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [isOpen, submitting, onClose]);

  if (!isOpen) return null;

  const parseOptionalMap = (
    raw: string,
    label: string
  ): Record<number, string> | null | "error" => {
    if (!raw.trim()) return null;
    try {
      const parsed: unknown = JSON.parse(raw);
      if (
        typeof parsed !== "object" ||
        parsed === null ||
        Array.isArray(parsed)
      ) {
        setError(`${label} must be a JSON object mapping test_case_id to string.`);
        return "error";
      }
      const out: Record<number, string> = {};
      for (const [k, v] of Object.entries(parsed)) {
        const numKey = Number(k);
        if (!Number.isInteger(numKey) || typeof v !== "string") {
          setError(`${label} keys must be integer IDs and values must be strings.`);
          return "error";
        }
        out[numKey] = v;
      }
      return out;
    } catch {
      setError(`Invalid JSON in ${label}.`);
      return "error";
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (promptVersionId === null) {
      setError("Please create and select a prompt version first.");
      return;
    }
    setError(null);

    let mockOutputs: Record<number, string> | null = null;
    let mockJudgeOutputs: Record<number, string> | null = null;

    if (useMockOutputs) {
      const parsedOut = parseOptionalMap(mockOutputsJson, "Mock Outputs");
      if (parsedOut === "error") return;
      mockOutputs = parsedOut;

      const parsedJudge = parseOptionalMap(
        mockJudgeJson,
        "Mock Judge Outputs"
      );
      if (parsedJudge === "error") return;
      mockJudgeOutputs = parsedJudge;
    }

    setSubmitting(true);
    try {
      const run = await api.triggerRun({
        suite_id: suite.id,
        prompt_version_id: promptVersionId,
        mock_outputs: mockOutputs,
        mock_judge_outputs: mockJudgeOutputs,
      });
      onRunCompleted(run);
      onClose();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to trigger evaluation run"
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-xl border border-slate-800 bg-slate-900 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
          <div>
            <h2 className="text-base font-semibold text-slate-100">
              Trigger Eval Run
            </h2>
            <p className="text-xs text-slate-400">{suite.name}</p>
          </div>
          <button
            type="button"
            disabled={submitting}
            onClick={onClose}
            aria-label="Close modal"
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100 disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4 p-5">
          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}

          <div>
            <label
              htmlFor="modal-prompt-version"
              className="mb-1.5 block text-xs font-medium text-slate-300"
            >
              Prompt Version
            </label>
            <select
              id="modal-prompt-version"
              value={promptVersionId ?? ""}
              disabled={suite.prompt_versions.length === 0}
              onChange={(e) =>
                setPromptVersionId(
                  e.target.value ? Number(e.target.value) : null
                )
              }
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none disabled:opacity-50"
            >
              {suite.prompt_versions.length === 0 ? (
                <option value="">No prompt versions available</option>
              ) : (
                suite.prompt_versions.map((pv) => (
                  <option key={pv.id} value={pv.id}>
                    {pv.version_tag} ({pv.model_name}, temp {pv.temperature})
                  </option>
                ))
              )}
            </select>
          </div>

          <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={useMockOutputs}
              onChange={(e) => setUseMockOutputs(e.target.checked)}
              className="rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500"
            />
            Provide offline mock outputs (optional)
          </label>

          {useMockOutputs && (
            <div className="space-y-3">
              <div>
                <label className="mb-1 block text-xs text-slate-400">
                  Mock Outputs JSON ({"{ \"<case_id>\": \"<output>\" }"})
                </label>
                <textarea
                  rows={3}
                  placeholder='{"1": "def hello(): pass"}'
                  value={mockOutputsJson}
                  onChange={(e) => setMockOutputsJson(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-400">
                  Mock Judge Outputs JSON (optional)
                </label>
                <textarea
                  rows={2}
                  placeholder='{"1": "{\"score\": 0.9, \"passed\": true}"}'
                  value={mockJudgeJson}
                  onChange={(e) => setMockJudgeJson(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                />
              </div>
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              disabled={submitting}
              onClick={onClose}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800 disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || suite.prompt_versions.length === 0}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-medium text-white transition hover:bg-emerald-500 disabled:opacity-50"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Running...
                </>
              ) : (
                <>
                  <Play className="h-3.5 w-3.5" />
                  Run Evaluation
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
