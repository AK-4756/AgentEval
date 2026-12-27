# AgentEval — Master Blueprint & Progress Tracker

## Locked Architecture & Constraints
- **Repo Path:** D:\Projects\AgentEval
- **Backend:** Python 3.12, FastAPI, SQLAlchemy (SQLite local / Postgres-ready), Pydantic v2, docker-py, httpx, pytest
- **Frontend:** React, Vite, TypeScript, Tailwind CSS (dark theme)
- **Sandbox Image:** python:3.12-alpine (
etwork_disabled=True, mem_limit="128m", 
ano_cpus=500000000, uto_remove=True, 10s timeout)
- **Folder Layout:**
  - ackend/app/main.py — FastAPI entry & CORS
  - ackend/app/database.py — SQLAlchemy engine & session
  - ackend/app/models.py — TestSuite, TestCase, PromptVersion, EvalRun, CaseResult
  - ackend/app/schemas.py — Pydantic request/response contracts
  - ackend/app/graders.py — AST syntax/structure + JSON schema + LLM-judge graders
  - ackend/app/sandbox.py — Isolated docker-py execution runner
  - ackend/app/runner.py — Async evaluation orchestrator & metrics (p50/p95 latency, token cost)
  - ackend/app/github_webhook.py — PR diff trigger & summary comment formatter
  - ackend/tests/ — Automated pytest suite
  - rontend/src/ — Dark-mode React + TypeScript dashboard

## Progress Tracker (0 / 20 Subtasks Complete — 0%)

| Phase | Task | Subtask ID | Subtask Description | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 1: Backend Core & Graders** | **1.1 Project & DB Setup** | 1.1.1 | Scaffold ackend/ folder, .venv, equirements.txt, and database.py | [ ] |
| **Phase 1: Backend Core & Graders** | **1.1 Project & DB Setup** | 1.1.2 | Create SQLAlchemy models & Pydantic schemas (models.py, schemas.py) | [ ] |
| **Phase 1: Backend Core & Graders** | **1.2 Suite & Version APIs** | 1.2.1 | Build CRUD routes for TestSuite, TestCase, and PromptVersion in main.py | [ ] |
| **Phase 1: Backend Core & Graders** | **1.2 Suite & Version APIs** | 1.2.2 | Write and pass pytest tests for database models and CRUD routes | [ ] |
| **Phase 1: Backend Core & Graders** | **1.3 Deterministic Graders** | 1.3.1 | Implement Python st syntax/function/import validator & JSON schema grader in graders.py | [ ] |
| **Phase 1: Backend Core & Graders** | **1.3 Deterministic Graders** | 1.3.2 | Write and pass pytest unit tests covering valid, syntax-broken, and missing-symbol cases | [ ] |
| **Phase 2: Docker Sandbox & Eval Runner** | **2.1 Isolated Sandbox** | 2.1.1 | Pull python:3.12-alpine and build sandbox.py with docker-py (
etwork_disabled=True, 128m RAM, 10s timeout) | [ ] |
| **Phase 2: Docker Sandbox & Eval Runner** | **2.1 Isolated Sandbox** | 2.1.2 | Write and pass pytest tests verifying stdout/stderr capture, infinite-loop timeout kill, and container cleanup | [ ] |
| **Phase 2: Docker Sandbox & Eval Runner** | **2.2 Eval Engine & Diff API** | 2.2.1 | Build unner.py to execute suites asynchronously, compute pass rate, p50/p95 latency, and token cost | [ ] |
| **Phase 2: Docker Sandbox & Eval Runner** | **2.2 Eval Engine & Diff API** | 2.2.2 | Add POST /api/runs, GET /api/runs/{id}, and GET /api/runs/compare endpoints + pytest integration tests | [ ] |
| **Phase 3: Dark-Mode React Dashboard** | **3.1 Frontend Scaffold** | 3.1.1 | Initialize Vite + React + TypeScript + Tailwind dark theme in rontend/ and lock src/types/api.ts | [ ] |
| **Phase 3: Dark-Mode React Dashboard** | **3.1 Frontend Scaffold** | 3.1.2 | Build Suite & Prompt Version manager view wired to FastAPI | [ ] |
| **Phase 3: Dark-Mode React Dashboard** | **3.2 Diff & Trace UI** | 3.2.1 | Build side-by-side Prompt Version Regression Diff table (pass rate delta, p50/p95 latency, cost) | [ ] |
| **Phase 3: Dark-Mode React Dashboard** | **3.2 Diff & Trace UI** | 3.2.2 | Build expandable Case Trace drawer (input prompt, generated code, sandbox stderr, grader score) + pass 
px tsc --noEmit | [ ] |
| **Phase 4: GitHub PR Gate & Polish** | **4.1 GitHub Webhook** | 4.1.1 | Implement POST /api/webhooks/github + Markdown PR regression summary generator in github_webhook.py | [ ] |
| **Phase 4: GitHub PR Gate & Polish** | **4.1 GitHub Webhook** | 4.1.2 | Add pytest mock webhook test verifying pass/fail PR summary formatting | [ ] |
| **Phase 4: GitHub PR Gate & Polish** | **4.2 Seed Fixtures & Docs** | 4.2.1 | Add seed script with realistic AutoDoc CLI & FastAPI benchmark test cases | [ ] |
| **Phase 4: GitHub PR Gate & Polish** | **4.2 Seed Fixtures & Docs** | 4.2.2 | Write production README.md with architecture diagram, disk/RAM specs, and quickstart commands | [ ] |
| **Phase 4: GitHub PR Gate & Polish** | **4.3 Final Verification** | 4.3.1 | Run full end-to-end backend pytest + frontend 	sc build check | [ ] |
| **Phase 4: GitHub PR Gate & Polish** | **4.3 Final Verification** | 4.3.2 | Record 60–90s Loom walkthrough showing a prompt regression caught in the sandbox | [ ] |
