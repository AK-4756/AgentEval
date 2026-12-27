import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

import app.models  # noqa: F401
from app.database import Base, engine, get_db
from app.github_webhook import (
    GitHubWebhookPayload,
    GitHubWebhookResponse,
    handle_pr_webhook,
    verify_github_signature,
)
from app.models import CaseResult, EvalRun, PromptVersion, TestCase, TestSuite
from app.runner import compare_eval_runs, execute_eval_run
from app.schemas import (
    EvalRunCreate,
    EvalRunDetail,
    EvalRunRead,
    PromptVersionCreate,
    PromptVersionRead,
    RunCompareResponse,
    TestCaseCreate,
    TestCaseRead,
    TestCaseUpdate,
    TestSuiteCreate,
    TestSuiteDetail,
    TestSuiteRead,
    TestSuiteUpdate,
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="AgentEval API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


# --- TestSuite CRUD ---


@app.post(
    "/api/suites",
    response_model=TestSuiteRead,
    status_code=status.HTTP_201_CREATED,
)
def create_suite(
    payload: TestSuiteCreate,
    db: Session = Depends(get_db),
) -> TestSuite:
    suite = TestSuite(**payload.model_dump())
    db.add(suite)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Test suite with this name already exists",
        ) from exc
    db.refresh(suite)
    return suite


@app.get("/api/suites", response_model=list[TestSuiteRead])
def list_suites(db: Session = Depends(get_db)) -> list[TestSuite]:
    stmt = select(TestSuite).order_by(TestSuite.id.asc())
    return list(db.scalars(stmt).all())


@app.get("/api/suites/{suite_id}", response_model=TestSuiteDetail)
def get_suite(suite_id: int, db: Session = Depends(get_db)) -> TestSuite:
    stmt = (
        select(TestSuite)
        .where(TestSuite.id == suite_id)
        .options(
            selectinload(TestSuite.test_cases),
            selectinload(TestSuite.prompt_versions),
        )
    )
    suite = db.scalars(stmt).first()
    if suite is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Test suite not found",
        )
    return suite


@app.patch("/api/suites/{suite_id}", response_model=TestSuiteRead)
def update_suite(
    suite_id: int,
    payload: TestSuiteUpdate,
    db: Session = Depends(get_db),
) -> TestSuite:
    suite = db.get(TestSuite, suite_id)
    if suite is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Test suite not found",
        )
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(suite, field, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Test suite with this name already exists",
        ) from exc
    db.refresh(suite)
    return suite


@app.delete("/api/suites/{suite_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_suite(suite_id: int, db: Session = Depends(get_db)) -> Response:
    suite = db.get(TestSuite, suite_id)
    if suite is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Test suite not found",
        )
    db.delete(suite)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- TestCase CRUD ---


@app.post(
    "/api/suites/{suite_id}/cases",
    response_model=TestCaseRead,
    status_code=status.HTTP_201_CREATED,
)
def create_case(
    suite_id: int,
    payload: TestCaseCreate,
    db: Session = Depends(get_db),
) -> TestCase:
    suite = db.get(TestSuite, suite_id)
    if suite is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Test suite not found",
        )
    case = TestCase(suite_id=suite_id, **payload.model_dump())
    db.add(case)
    db.commit()
    db.refresh(case)
    return case


@app.get("/api/suites/{suite_id}/cases", response_model=list[TestCaseRead])
def list_cases(suite_id: int, db: Session = Depends(get_db)) -> list[TestCase]:
    suite = db.get(TestSuite, suite_id)
    if suite is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Test suite not found",
        )
    stmt = (
        select(TestCase)
        .where(TestCase.suite_id == suite_id)
        .order_by(TestCase.id.asc())
    )
    return list(db.scalars(stmt).all())


@app.patch("/api/cases/{case_id}", response_model=TestCaseRead)
def update_case(
    case_id: int,
    payload: TestCaseUpdate,
    db: Session = Depends(get_db),
) -> TestCase:
    case = db.get(TestCase, case_id)
    if case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Test case not found",
        )
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(case, field, value)
    db.commit()
    db.refresh(case)
    return case


@app.delete("/api/cases/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_case(case_id: int, db: Session = Depends(get_db)) -> Response:
    case = db.get(TestCase, case_id)
    if case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Test case not found",
        )
    db.delete(case)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- PromptVersion CRUD ---


@app.post(
    "/api/suites/{suite_id}/prompts",
    response_model=PromptVersionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_prompt_version(
    suite_id: int,
    payload: PromptVersionCreate,
    db: Session = Depends(get_db),
) -> PromptVersion:
    suite = db.get(TestSuite, suite_id)
    if suite is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Test suite not found",
        )
    prompt = PromptVersion(suite_id=suite_id, **payload.model_dump())
    db.add(prompt)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Prompt version tag already exists in this suite",
        ) from exc
    db.refresh(prompt)
    return prompt


@app.get("/api/suites/{suite_id}/prompts", response_model=list[PromptVersionRead])
def list_prompt_versions(
    suite_id: int,
    db: Session = Depends(get_db),
) -> list[PromptVersion]:
    suite = db.get(TestSuite, suite_id)
    if suite is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Test suite not found",
        )
    stmt = (
        select(PromptVersion)
        .where(PromptVersion.suite_id == suite_id)
        .order_by(PromptVersion.id.asc())
    )
    return list(db.scalars(stmt).all())


@app.delete("/api/prompts/{prompt_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_prompt_version(prompt_id: int, db: Session = Depends(get_db)) -> Response:
    prompt = db.get(PromptVersion, prompt_id)
    if prompt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prompt version not found",
        )
    db.delete(prompt)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- EvalRun & Regression Diff ---


@app.post(
    "/api/runs",
    response_model=EvalRunDetail,
    status_code=status.HTTP_201_CREATED,
)
async def create_eval_run(
    payload: EvalRunCreate,
    db: Session = Depends(get_db),
) -> EvalRun:
    try:
        eval_run = await execute_eval_run(
            db=db,
            suite_id=payload.suite_id,
            prompt_version_id=payload.prompt_version_id,
            mock_outputs=payload.mock_outputs,
            mock_judge_outputs=payload.mock_judge_outputs,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    stmt = (
        select(EvalRun)
        .where(EvalRun.id == eval_run.id)
        .options(selectinload(EvalRun.case_results))
    )
    loaded = db.scalars(stmt).first()
    if loaded is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Eval run not found after execution",
        )
    return loaded


@app.get("/api/runs", response_model=list[EvalRunRead])
def list_eval_runs(
    suite_id: int | None = None,
    db: Session = Depends(get_db),
) -> list[EvalRun]:
    stmt = select(EvalRun).order_by(EvalRun.id.desc())
    if suite_id is not None:
        stmt = stmt.where(EvalRun.suite_id == suite_id)
    return list(db.scalars(stmt).all())


@app.get("/api/runs/compare", response_model=RunCompareResponse)
def compare_runs(
    baseline_id: int,
    candidate_id: int,
    db: Session = Depends(get_db),
) -> RunCompareResponse:
    stmt_opts = selectinload(EvalRun.case_results).selectinload(CaseResult.test_case)
    baseline_run = db.scalars(
        select(EvalRun).where(EvalRun.id == baseline_id).options(stmt_opts)
    ).first()
    if baseline_run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Baseline EvalRun {baseline_id} not found",
        )

    candidate_run = db.scalars(
        select(EvalRun).where(EvalRun.id == candidate_id).options(stmt_opts)
    ).first()
    if candidate_run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Candidate EvalRun {candidate_id} not found",
        )

    if baseline_run.suite_id != candidate_run.suite_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot compare runs from different test suites",
        )

    return compare_eval_runs(baseline_run, candidate_run)


@app.get("/api/runs/{run_id}", response_model=EvalRunDetail)
def get_eval_run(run_id: int, db: Session = Depends(get_db)) -> EvalRun:
    stmt = (
        select(EvalRun)
        .where(EvalRun.id == run_id)
        .options(selectinload(EvalRun.case_results))
    )
    eval_run = db.scalars(stmt).first()
    if eval_run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Eval run not found",
        )
    return eval_run


# --- GitHub PR Webhook ---


@app.post("/api/webhooks/github", response_model=GitHubWebhookResponse)
async def github_pr_webhook(
    request: Request,
    db: Session = Depends(get_db),
) -> GitHubWebhookResponse:
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")
    secret = os.getenv("GITHUB_WEBHOOK_SECRET")
    if not verify_github_signature(raw_body, signature, secret):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid GitHub webhook signature",
        )

    try:
        payload = GitHubWebhookPayload.model_validate_json(raw_body)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.errors(),
        ) from exc

    try:
        return await handle_pr_webhook(db=db, payload=payload)
    except ValueError as exc:
        detail = str(exc)
        status_code = (
            status.HTTP_404_NOT_FOUND
            if "not found" in detail.lower()
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=status_code, detail=detail) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
