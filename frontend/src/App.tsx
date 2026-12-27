import { useState } from "react";
import { GitCompare, History, Layers, ShieldCheck } from "lucide-react";
import { RunDiffTable } from "./components/RunDiffTable";
import { RunHistory } from "./components/RunHistory";
import { SuiteManager } from "./components/SuiteManager";
import { TraceDrawer, type TraceSelection } from "./components/TraceDrawer";

type ActiveTab = "suites" | "history" | "diff";

export default function App() {
  const [selectedSuiteId, setSelectedSuiteId] = useState<number | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>("suites");
  const [refreshKey, setRefreshKey] = useState<number>(0);
  const [traceSelection, setTraceSelection] = useState<TraceSelection | null>(
    null
  );

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/70 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-400 ring-1 ring-indigo-500/30">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-lg font-semibold tracking-tight text-slate-100">
                AgentEval
              </h1>
              <p className="text-xs text-slate-400">
                AI Agent &amp; Prompt Regression Platform
              </p>
            </div>
          </div>

          <nav className="flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 p-1">
            <button
              type="button"
              onClick={() => setActiveTab("suites")}
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
                activeTab === "suites"
                  ? "bg-indigo-600 text-white"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Layers className="h-3.5 w-3.5" />
              Suites &amp; Prompts
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("history")}
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
                activeTab === "history"
                  ? "bg-indigo-600 text-white"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <History className="h-3.5 w-3.5" />
              Run History
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("diff")}
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
                activeTab === "diff"
                  ? "bg-indigo-600 text-white"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <GitCompare className="h-3.5 w-3.5" />
              Regression Diff
            </button>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-6 py-8">
        {activeTab === "suites" && (
          <SuiteManager
            selectedSuiteId={selectedSuiteId}
            onSelectSuite={setSelectedSuiteId}
            onSuiteDataChanged={() => setRefreshKey((k) => k + 1)}
          />
        )}
        {activeTab === "history" && (
          <RunHistory
            selectedSuiteId={selectedSuiteId}
            refreshKey={refreshKey}
            onCompareRuns={() => setActiveTab("diff")}
          />
        )}
        {activeTab === "diff" && (
          <RunDiffTable
            selectedSuiteId={selectedSuiteId}
            onInspectCase={(testCaseId, baselineRunId, candidateRunId) => {
              if (selectedSuiteId === null) return;
              setTraceSelection({
                suiteId: selectedSuiteId,
                testCaseId,
                baselineRunId,
                candidateRunId,
              });
            }}
          />
        )}
      </main>

      <TraceDrawer
        selection={traceSelection}
        onClose={() => setTraceSelection(null)}
      />
    </div>
  );
}
