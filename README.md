# AgentEval

**Open-Source AI Agent & Prompt Regression Evaluation Platform**

AgentEval helps engineering teams catch prompt and agent regressions before they merge. It combines deterministic AST and JSON Schema grading, isolated Docker code execution, p50/p95 latency and token-cost tracking, side-by-side regression diffs in a dark-mode React dashboard, and automated GitHub PR gating via webhook.

---

## Architecture

```mermaid
flowchart LR
    UI["React + TypeScript Dashboard\n(Vite / Tailwind Dark UI)"] -->|REST API| API["FastAPI REST API\n(backend/app/main.py)"]
    GH["GitHub PR Webhook"] -->|"POST /api/webhooks/github"| WH["Webhook Handler\n(github_webhook.py)"]
    WH --> Runner
    API --> Runner["Async Eval Runner\n(runner.py)"]
    Runner --> DB["SQLAlchemy 2.0\n(SQLite / Postgres)"]
    Runner --> Graders["Deterministic Graders\n(AST / JSON Schema)"]
    Runner --> Sandbox["Isolated Docker Sandbox\n(python:3.12-alpine)"]
```

---

## Core Features

- **Suite, Case & Prompt Version Management** — Full CRUD API (`TestSuite`, `TestCase`, `PromptVersion`) with SQLAlchemy 2.0 cascade deletes and composite `(suite_id, version_tag)` uniqueness.
- **Deterministic Graders** —
  - `ast`: Markdown code-fence extraction, syntax validation, `def`/`async def`/`class` symbol checks, `import`/`from ... import ...` verification, and proportional scoring.
  - `json_schema`: JSON parsing, schema validation with `jsonschema`, graceful handling of invalid schemas, and non-dict root support.
  - `sandbox`: Runs generated Python + optional `test_harness_code` inside an isolated ephemeral container and verifies exit code and stdout.
  - `llm_judge`: Structured-JSON LLM-as-a-Judge grader with custom `judge_rubric` and `judge_pass_threshold` on `TestCase`, live Gemini JSON-mode support, offline `mock_judge_outputs` support, malformed-JSON/non-dict/boolean-score guards, and non-empty heuristic fallback.
- **Async Evaluation Runner** — Concurrent execution bounded by `asyncio.Semaphore`, linear-interpolated `p50`/`p95` latency metrics, token estimation, per-model USD cost accounting, and offline `mock_outputs` mode.
- **Dashboard, Trigger Run & Run History** — React dark-mode UI with `SuiteManager` (including `judge_rubric` / threshold inputs), **Trigger Run** modal (`TriggerRunModal.tsx` for live `GEMINI_API_KEY` or offline mock mode), **Run History** (`RunHistory.tsx` with pure-SVG pass-rate trend chart and history table), side-by-side `RunDiffTable`, and slide-over `TraceDrawer`.
- **GitHub PR Webhook Gate** — HMAC-SHA256 signature verification (`X-Hub-Signature-256`), Markdown regression summary generator, and optional posting to the PR `comments_url`.
- **Lightweight CLI & GitHub Actions CI** — Standard-library `argparse` CLI (`python -m app.cli list-suites` / `run --compare-latest --fail-on-regression --min-pass-rate --markdown-out`) and CI workflow in `.github/workflows/agenteval.yml`.

### Sandbox & Resource Specifications

| Setting | Value |
| --- | --- |
| Image | `python:3.12-alpine` (~74 MB) |
| Network | `network_disabled=True` |
| Memory Limit | `128m` |
| CPU Limit | `0.5 vCPU` (`nano_cpus=500_000_000`) |
| Process Limit | `pids_limit=64` |
| Filesystem | `read_only=True` (`security_opt=["no-new-privileges:true"]`) |
| Execution Timeout | `10s` default with forced kill + guaranteed `finally` container removal |

---

## Repository Layout

```text
AgentEval/
├── .github/
│   └── workflows/
│       └── agenteval.yml       # GitHub Actions CI & CLI gate example
├── .gitignore
├── README.md
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── __init__.py
│   │   ├── cli.py              # Lightweight argparse CLI runner & regression gate
│   │   ├── database.py         # SQLAlchemy 2.0 engine & get_db dependency
│   │   ├── models.py           # TestSuite, TestCase, PromptVersion, EvalRun, CaseResult
│   │   ├── schemas.py          # Pydantic v2 request/response & diff contracts
│   │   ├── main.py             # FastAPI app, CORS, CRUD, runs, compare & webhook routes
│   │   ├── graders.py          # AST, JSON Schema & LLM-as-a-Judge graders
│   │   ├── sandbox.py          # Ephemeral Docker sandbox runner & evaluator
│   │   ├── runner.py           # Async eval orchestrator, metrics, cost & diff comparator
│   │   ├── github_webhook.py   # HMAC verification, PR comment formatter & webhook handler
│   │   └── seed.py             # Idempotent offline benchmark seeder
│   └── tests/
│       ├── __init__.py
│       ├── conftest.py         # In-memory SQLite StaticPool + TestClient fixtures
│       ├── test_suites.py      # CRUD, conflicts & cascade delete tests
│       ├── test_graders.py     # AST, JSON Schema & dispatcher unit tests
│       ├── test_llm_judge.py   # LLM-as-a-Judge rubric, parser & API integration tests
│       ├── test_sandbox.py     # Live Docker sandbox, timeout & isolation tests
│       ├── test_runs.py        # Multi-grader run & regression diff integration tests
│       ├── test_webhook.py     # PR gate, HMAC signature & Markdown formatter tests
│       └── test_cli.py         # CLI runner, regression gate & error handling tests
└── frontend/
    ├── index.html
    ├── package.json
    ├── tsconfig.json
    ├── vite.config.ts
    └── src/
        ├── index.css
        ├── main.tsx
        ├── vite-env.d.ts
        ├── App.tsx
        ├── types/
        │   └── api.ts          # Strict 1:1 TypeScript interfaces matching schemas.py
        ├── api/
        │   └── client.ts       # Typed fetch wrapper handling 204 & FastAPI errors
        └── components/
            ├── SuiteManager.tsx
            ├── TriggerRunModal.tsx
            ├── RunHistory.tsx
            ├── RunDiffTable.tsx
            └── TraceDrawer.tsx
```

---

## Quickstart

### Prerequisites
- Python **3.12**
- Node.js **20+**
- Docker Desktop *(optional for offline/seeded mode; required for live `sandbox` grader runs and `test_sandbox.py`)*

### 1. Backend Setup & Seed

**Windows PowerShell:**
```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --no-cache-dir -r requirements.txt
python -m app.seed --reset
uvicorn app.main:app --reload --port 8000
```

**Bash (macOS / Linux):**
```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --no-cache-dir -r requirements.txt
python -m app.seed --reset
uvicorn app.main:app --reload --port 8000
```

The seed script is idempotent (run `python -m app.seed` without `--reset` to keep existing data). It populates `"AutoDoc CLI & FastAPI Benchmark"` with 5 test cases, 2 prompt versions (`v1.0-baseline` vs. `v1.1-terse-candidate`), and 2 pre-graded eval runs (5/5 passing vs. 3/5 passing with 2 regressions).

### 2. Frontend Setup

```powershell
cd frontend
npm install          # add --cache D:\DevCache\npm-cache on low-disk Windows setups
npm run dev          # opens at http://localhost:5173
```

### 3. Running Tests, CLI & Builds

```powershell
# Full backend test suite (requires Docker Desktop running)
cd backend
pytest -v

# Docker-free backend subset
pytest tests/test_suites.py tests/test_graders.py tests/test_webhook.py tests/test_llm_judge.py tests/test_cli.py -v

# Frontend type-check and production build
cd frontend
npx tsc --noEmit && npm run build
```

### 4. CLI Usage

```powershell
cd backend
python -m app.cli list-suites

python -m app.cli run `
  --suite-id 1 --prompt-version-id 2 `
  --compare-latest --fail-on-regression `
  --markdown-out pr-summary.md
```

---

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./agenteval.db` | SQLAlchemy database URL (Postgres-ready; SQLite `check_same_thread` is enabled automatically only for `sqlite` URLs). |
| `GEMINI_API_KEY` | *(unset)* | Optional. When omitted, use `mock_outputs` in `POST /api/runs` or `POST /api/webhooks/github` for deterministic offline evaluation. |
| `GITHUB_WEBHOOK_SECRET` | *(unset)* | Optional. Enables HMAC-SHA256 `X-Hub-Signature-256` verification on `POST /api/webhooks/github`. |
| `GITHUB_TOKEN` | *(unset)* | Optional. When set alongside `pull_request.comments_url`, posts the formatted Markdown regression summary directly to the PR. |
| `VITE_API_BASE_URL` | `http://localhost:8000` | Base URL used by the React frontend API client. |

---

## API Reference Summary

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Service health check (`{"status": "ok"}`). |
| `POST` / `GET` | `/api/suites` | Create or list test suites. |
| `GET` / `PATCH` / `DELETE` | `/api/suites/{suite_id}` | Fetch suite detail (with cases & prompts), update, or cascade-delete a suite. |
| `POST` / `GET` | `/api/suites/{suite_id}/cases` | Create or list test cases in a suite. |
| `PATCH` / `DELETE` | `/api/cases/{case_id}` | Update or delete a test case. |
| `POST` / `GET` | `/api/suites/{suite_id}/prompts` | Create or list prompt versions in a suite. |
| `DELETE` | `/api/prompts/{prompt_id}` | Delete a prompt version. |
| `POST` / `GET` | `/api/runs` | Trigger an async evaluation run or list runs (optional `?suite_id=`). |
| `GET` | `/api/runs/compare` | Compare two runs (`?baseline_id=&candidate_id=`) and return per-case diffs. |
| `GET` | `/api/runs/{run_id}` | Fetch full run details with nested `case_results`. |
| `POST` | `/api/webhooks/github` | Process a GitHub PR webhook, run the candidate eval, and return a Markdown regression summary. |
