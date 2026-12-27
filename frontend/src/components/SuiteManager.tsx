import { useCallback, useEffect, useState } from "react";
import {
  Code2,
  FileJson,
  FolderPlus,
  Layers,
  Play,
  Plus,
  Sparkles,
  Terminal,
  Trash2,
} from "lucide-react";
import { api } from "../api/client";
import type {
  EvalRunDetail,
  GraderType,
  TestCaseCreate,
  TestSuiteDetail,
  TestSuiteRead,
} from "../types/api";
import { TriggerRunModal } from "./TriggerRunModal";

export interface SuiteManagerProps {
  selectedSuiteId: number | null;
  onSelectSuite: (suiteId: number | null) => void;
  onSuiteDataChanged?: () => void;
}

const GRADER_BADGES: Record<
  GraderType,
  { label: string; className: string; Icon: typeof Code2 }
> = {
  ast: {
    label: "AST",
    className: "bg-indigo-500/15 text-indigo-300 ring-indigo-500/30",
    Icon: Code2,
  },
  json_schema: {
    label: "JSON Schema",
    className: "bg-amber-500/15 text-amber-300 ring-amber-500/30",
    Icon: FileJson,
  },
  sandbox: {
    label: "Sandbox",
    className: "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30",
    Icon: Terminal,
  },
  llm_judge: {
    label: "LLM Judge",
    className: "bg-purple-500/15 text-purple-300 ring-purple-500/30",
    Icon: Sparkles,
  },
};

function parseCsvList(value: string): string[] | null {
  const items = value
    .split(",")
    .map((s) => s.trim())
    .filter((s) => s.length > 0);
  return items.length > 0 ? items : null;
}

export function SuiteManager({
  selectedSuiteId,
  onSelectSuite,
  onSuiteDataChanged,
}: SuiteManagerProps) {
  const [suites, setSuites] = useState<TestSuiteRead[]>([]);
  const [detail, setDetail] = useState<TestSuiteDetail | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Suite form
  const [suiteName, setSuiteName] = useState("");
  const [suiteDesc, setSuiteDesc] = useState("");

  // Case form
  const [caseName, setCaseName] = useState("");
  const [casePrompt, setCasePrompt] = useState("");
  const [caseGrader, setCaseGrader] = useState<GraderType>("ast");
  const [expectedSymbols, setExpectedSymbols] = useState("");
  const [expectedImports, setExpectedImports] = useState("");
  const [expectedJsonSchema, setExpectedJsonSchema] = useState("");
  const [expectedStdout, setExpectedStdout] = useState("");
  const [harnessCode, setHarnessCode] = useState("");
  const [judgeRubric, setJudgeRubric] = useState("");
  const [judgeThreshold, setJudgeThreshold] = useState("0.7");

  // Trigger run modal
  const [isRunModalOpen, setIsRunModalOpen] = useState(false);
  const [lastRunBanner, setLastRunBanner] = useState<EvalRunDetail | null>(
    null
  );

  // Prompt version form
  const [versionTag, setVersionTag] = useState("");
  const [systemPrompt, setSystemPrompt] = useState("");
  const [modelName, setModelName] = useState("gemini-2.5-flash");
  const [temperature, setTemperature] = useState("0");

  const loadSuites = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.listSuites();
      setSuites(list);
      if (selectedSuiteId === null && list.length > 0) {
        onSelectSuite(list[0].id);
      } else if (
        selectedSuiteId !== null &&
        !list.some((s) => s.id === selectedSuiteId)
      ) {
        onSelectSuite(list.length > 0 ? list[0].id : null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load suites");
    } finally {
      setLoading(false);
    }
  }, [selectedSuiteId, onSelectSuite]);

  const loadDetail = useCallback(async (id: number) => {
    setError(null);
    try {
      const data = await api.getSuite(id);
      setDetail(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load suite details"
      );
      setDetail(null);
    }
  }, []);

  useEffect(() => {
    void loadSuites();
  }, [loadSuites]);

  useEffect(() => {
    if (selectedSuiteId !== null) {
      void loadDetail(selectedSuiteId);
    } else {
      setDetail(null);
    }
  }, [selectedSuiteId, loadDetail]);

  const handleCreateSuite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!suiteName.trim()) return;
    setError(null);
    try {
      const created = await api.createSuite({
        name: suiteName.trim(),
        description: suiteDesc.trim() || null,
      });
      setSuiteName("");
      setSuiteDesc("");
      await loadSuites();
      onSelectSuite(created.id);
      onSuiteDataChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create suite");
    }
  };

  const handleDeleteSuite = async (id: number) => {
    setError(null);
    try {
      await api.deleteSuite(id);
      await loadSuites();
      onSuiteDataChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete suite");
    }
  };

  const handleCreateCase = async (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedSuiteId === null || !caseName.trim() || !casePrompt.trim()) {
      return;
    }
    setError(null);

    let parsedSchema: Record<string, unknown> | null = null;
    if (caseGrader === "json_schema" && expectedJsonSchema.trim()) {
      try {
        const raw: unknown = JSON.parse(expectedJsonSchema);
        if (typeof raw !== "object" || raw === null || Array.isArray(raw)) {
          setError("Expected JSON Schema must be a JSON object.");
          return;
        }
        parsedSchema = raw as Record<string, unknown>;
      } catch {
        setError("Invalid JSON in Expected JSON Schema field.");
        return;
      }
    }

    const payload: TestCaseCreate = {
      name: caseName.trim(),
      input_prompt: casePrompt.trim(),
      grader_type: caseGrader,
      expected_symbols:
        caseGrader === "ast" ? parseCsvList(expectedSymbols) : null,
      expected_imports:
        caseGrader === "ast" ? parseCsvList(expectedImports) : null,
      expected_json_schema:
        caseGrader === "json_schema" ? parsedSchema : null,
      expected_stdout:
        caseGrader === "sandbox" ? expectedStdout.trim() || null : null,
      test_harness_code:
        caseGrader === "sandbox" ? harnessCode.trim() || null : null,
      judge_rubric:
        caseGrader === "llm_judge" ? judgeRubric.trim() || null : null,
      judge_pass_threshold:
        caseGrader === "llm_judge"
          ? Math.min(1, Math.max(0, Number.parseFloat(judgeThreshold) || 0.7))
          : 0.7,
    };

    try {
      await api.createCase(selectedSuiteId, payload);
      setCaseName("");
      setCasePrompt("");
      setExpectedSymbols("");
      setExpectedImports("");
      setExpectedJsonSchema("");
      setExpectedStdout("");
      setHarnessCode("");
      setJudgeRubric("");
      setJudgeThreshold("0.7");
      await loadDetail(selectedSuiteId);
      onSuiteDataChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create case");
    }
  };

  const handleDeleteCase = async (caseId: number) => {
    if (selectedSuiteId === null) return;
    setError(null);
    try {
      await api.deleteCase(caseId);
      await loadDetail(selectedSuiteId);
      onSuiteDataChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete case");
    }
  };

  const handleCreatePrompt = async (e: React.FormEvent) => {
    e.preventDefault();
    if (
      selectedSuiteId === null ||
      !versionTag.trim() ||
      !systemPrompt.trim()
    ) {
      return;
    }
    setError(null);
    try {
      await api.createPrompt(selectedSuiteId, {
        version_tag: versionTag.trim(),
        system_prompt: systemPrompt.trim(),
        model_name: modelName.trim() || "gemini-2.5-flash",
        temperature: Number.parseFloat(temperature) || 0,
      });
      setVersionTag("");
      setSystemPrompt("");
      await loadDetail(selectedSuiteId);
      onSuiteDataChanged?.();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to create prompt version"
      );
    }
  };

  const handleDeletePrompt = async (promptId: number) => {
    if (selectedSuiteId === null) return;
    setError(null);
    try {
      await api.deletePrompt(promptId);
      await loadDetail(selectedSuiteId);
      onSuiteDataChanged?.();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to delete prompt version"
      );
    }
  };

  return (
    <div className="space-y-6">
      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left Sidebar: Suites List + Create */}
        <aside className="space-y-4 lg:col-span-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-200">
              <Layers className="h-4 w-4 text-indigo-400" />
              Test Suites ({suites.length})
            </h2>

            {loading ? (
              <p className="py-4 text-sm text-slate-400">Loading suites...</p>
            ) : suites.length === 0 ? (
              <p className="py-4 text-sm text-slate-400">
                No test suites yet. Create one below.
              </p>
            ) : (
              <ul className="space-y-2">
                {suites.map((suite) => {
                  const isSelected = suite.id === selectedSuiteId;
                  return (
                    <li
                      key={suite.id}
                      className={`flex items-center justify-between rounded-lg border px-3 py-2.5 transition ${
                        isSelected
                          ? "border-indigo-500/60 bg-indigo-500/10 text-slate-100"
                          : "border-slate-800 bg-slate-950/60 text-slate-300 hover:border-slate-700"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => onSelectSuite(suite.id)}
                        className="min-w-0 flex-1 text-left"
                      >
                        <div className="truncate text-sm font-medium">
                          {suite.name}
                        </div>
                        {suite.description && (
                          <div className="truncate text-xs text-slate-400">
                            {suite.description}
                          </div>
                        )}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDeleteSuite(suite.id)}
                        aria-label={`Delete suite ${suite.name}`}
                        className="ml-2 rounded p-1 text-slate-500 transition hover:bg-rose-500/15 hover:text-rose-400"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          <form
            onSubmit={(e) => void handleCreateSuite(e)}
            className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/70 p-4"
          >
            <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-200">
              <FolderPlus className="h-4 w-4 text-emerald-400" />
              New Test Suite
            </h3>
            <input
              type="text"
              required
              placeholder="Suite name"
              value={suiteName}
              onChange={(e) => setSuiteName(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
            <textarea
              placeholder="Description (optional)"
              rows={2}
              value={suiteDesc}
              onChange={(e) => setSuiteDesc(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
            <button
              type="submit"
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white transition hover:bg-indigo-500"
            >
              <Plus className="h-4 w-4" />
              Create Suite
            </button>
          </form>
        </aside>

        {/* Right Detail Panel: Test Cases & Prompt Versions */}
        <section className="space-y-6 lg:col-span-8">
          {!detail ? (
            <div className="rounded-xl border border-dashed border-slate-800 bg-slate-900/40 p-10 text-center text-sm text-slate-400">
              Select or create a test suite to manage its test cases and prompt
              versions.
            </div>
          ) : (
            <>
              {/* Prompt Versions */}
              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-base font-semibold text-slate-100">
                    Prompt Versions — {detail.name}
                  </h2>
                  <button
                    type="button"
                    onClick={() => setIsRunModalOpen(true)}
                    disabled={detail.prompt_versions.length === 0}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-emerald-500 disabled:opacity-50"
                  >
                    <Play className="h-3.5 w-3.5" />
                    Trigger Run
                  </button>
                </div>

                {lastRunBanner && (
                  <div className="mb-4 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
                    Run #{lastRunBanner.id} completed:{" "}
                    {lastRunBanner.passed_cases}/{lastRunBanner.total_cases}{" "}
                    passed ({(lastRunBanner.pass_rate * 100).toFixed(1)}%)
                  </div>
                )}

                {detail.prompt_versions.length === 0 ? (
                  <p className="mb-4 text-sm text-slate-400">
                    No prompt versions yet.
                  </p>
                ) : (
                  <div className="mb-4 grid grid-cols-1 gap-3 md:grid-cols-2">
                    {detail.prompt_versions.map((pv) => (
                      <div
                        key={pv.id}
                        className="rounded-lg border border-slate-800 bg-slate-950/70 p-3"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <span className="inline-block rounded bg-indigo-500/15 px-2 py-0.5 text-xs font-semibold text-indigo-300 ring-1 ring-indigo-500/30">
                              {pv.version_tag}
                            </span>
                            <span className="ml-2 text-xs text-slate-400">
                              {pv.model_name} · temp {pv.temperature}
                            </span>
                          </div>
                          <button
                            type="button"
                            onClick={() => void handleDeletePrompt(pv.id)}
                            aria-label={`Delete prompt ${pv.version_tag}`}
                            className="rounded p-1 text-slate-500 hover:bg-rose-500/15 hover:text-rose-400"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                        <p className="mt-2 line-clamp-3 font-mono text-xs text-slate-300">
                          {pv.system_prompt}
                        </p>
                      </div>
                    ))}
                  </div>
                )}

                <form
                  onSubmit={(e) => void handleCreatePrompt(e)}
                  className="grid grid-cols-1 gap-3 border-t border-slate-800 pt-4 sm:grid-cols-3"
                >
                  <input
                    type="text"
                    required
                    placeholder="Tag (e.g. v1.0)"
                    value={versionTag}
                    onChange={(e) => setVersionTag(e.target.value)}
                    className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                  />
                  <input
                    type="text"
                    placeholder="Model (gemini-2.5-flash)"
                    value={modelName}
                    onChange={(e) => setModelName(e.target.value)}
                    className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                  />
                  <input
                    type="number"
                    step="0.1"
                    min="0"
                    max="2"
                    placeholder="Temperature"
                    value={temperature}
                    onChange={(e) => setTemperature(e.target.value)}
                    className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                  />
                  <textarea
                    required
                    rows={2}
                    placeholder="System prompt..."
                    value={systemPrompt}
                    onChange={(e) => setSystemPrompt(e.target.value)}
                    className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none sm:col-span-3"
                  />
                  <button
                    type="submit"
                    className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-sm font-medium text-white transition hover:bg-emerald-500 sm:col-span-3 sm:w-fit"
                  >
                    <Plus className="h-4 w-4" />
                    Add Prompt Version
                  </button>
                </form>
              </div>

              {/* Test Cases */}
              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <h2 className="mb-4 text-base font-semibold text-slate-100">
                  Test Cases ({detail.test_cases.length})
                </h2>

                {detail.test_cases.length === 0 ? (
                  <p className="mb-4 text-sm text-slate-400">
                    No test cases yet.
                  </p>
                ) : (
                  <ul className="mb-4 space-y-2">
                    {detail.test_cases.map((tc) => {
                      const badge = GRADER_BADGES[tc.grader_type];
                      const BadgeIcon = badge.Icon;
                      return (
                        <li
                          key={tc.id}
                          className="flex items-start justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950/70 p-3"
                        >
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-sm font-medium text-slate-100">
                                {tc.name}
                              </span>
                              <span
                                className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-medium ring-1 ${badge.className}`}
                              >
                                <BadgeIcon className="h-3 w-3" />
                                {badge.label}
                              </span>
                            </div>
                            <p className="mt-1 text-xs text-slate-400">
                              {tc.input_prompt}
                            </p>
                          </div>
                          <button
                            type="button"
                            onClick={() => void handleDeleteCase(tc.id)}
                            aria-label={`Delete case ${tc.name}`}
                            className="rounded p-1 text-slate-500 hover:bg-rose-500/15 hover:text-rose-400"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}

                <form
                  onSubmit={(e) => void handleCreateCase(e)}
                  className="space-y-3 border-t border-slate-800 pt-4"
                >
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <input
                      type="text"
                      required
                      placeholder="Case name"
                      value={caseName}
                      onChange={(e) => setCaseName(e.target.value)}
                      className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                    />
                    <select
                      value={caseGrader}
                      onChange={(e) =>
                        setCaseGrader(e.target.value as GraderType)
                      }
                      className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
                    >
                      <option value="ast">AST Grader</option>
                      <option value="json_schema">JSON Schema Grader</option>
                      <option value="sandbox">Docker Sandbox Grader</option>
                      <option value="llm_judge">LLM Judge</option>
                    </select>
                  </div>

                  <textarea
                    required
                    rows={2}
                    placeholder="Input prompt..."
                    value={casePrompt}
                    onChange={(e) => setCasePrompt(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                  />

                  {caseGrader === "ast" && (
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <input
                        type="text"
                        placeholder="Expected symbols (comma-separated)"
                        value={expectedSymbols}
                        onChange={(e) => setExpectedSymbols(e.target.value)}
                        className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                      />
                      <input
                        type="text"
                        placeholder="Expected imports (comma-separated)"
                        value={expectedImports}
                        onChange={(e) => setExpectedImports(e.target.value)}
                        className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                      />
                    </div>
                  )}

                  {caseGrader === "json_schema" && (
                    <textarea
                      rows={3}
                      placeholder='Expected JSON Schema (e.g. {"type": "object", "required": ["status"]})'
                      value={expectedJsonSchema}
                      onChange={(e) => setExpectedJsonSchema(e.target.value)}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                    />
                  )}

                  {caseGrader === "sandbox" && (
                    <div className="space-y-3">
                      <input
                        type="text"
                        placeholder="Expected stdout substring (optional)"
                        value={expectedStdout}
                        onChange={(e) => setExpectedStdout(e.target.value)}
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                      />
                      <textarea
                        rows={2}
                        placeholder="Test harness assertions (optional Python code)"
                        value={harnessCode}
                        onChange={(e) => setHarnessCode(e.target.value)}
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                      />
                    </div>
                  )}

                  {caseGrader === "llm_judge" && (
                    <div className="space-y-3">
                      <textarea
                        rows={2}
                        placeholder="Custom evaluation rubric (optional)"
                        value={judgeRubric}
                        onChange={(e) => setJudgeRubric(e.target.value)}
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                      />
                      <div className="flex items-center gap-3">
                        <label
                          htmlFor="judge-threshold"
                          className="text-xs text-slate-400"
                        >
                          Pass Threshold (0.0 – 1.0)
                        </label>
                        <input
                          id="judge-threshold"
                          type="number"
                          step="0.05"
                          min="0"
                          max="1"
                          value={judgeThreshold}
                          onChange={(e) => setJudgeThreshold(e.target.value)}
                          className="w-24 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
                        />
                      </div>
                    </div>
                  )}

                  <button
                    type="submit"
                    className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white transition hover:bg-indigo-500"
                  >
                    <Plus className="h-4 w-4" />
                    Add Test Case
                  </button>
                </form>
              </div>
            </>
          )}
        </section>
      </div>

      {detail && (
        <TriggerRunModal
          suite={detail}
          isOpen={isRunModalOpen}
          onClose={() => setIsRunModalOpen(false)}
          onRunCompleted={(run) => {
            setLastRunBanner(run);
            onSuiteDataChanged?.();
          }}
        />
      )}
    </div>
  );
}
