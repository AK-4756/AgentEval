from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TestSuite(Base):
    __tablename__ = "test_suites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )

    test_cases: Mapped[list["TestCase"]] = relationship(
        "TestCase", cascade="all, delete-orphan", back_populates="suite"
    )
    prompt_versions: Mapped[list["PromptVersion"]] = relationship(
        "PromptVersion", cascade="all, delete-orphan", back_populates="suite"
    )
    eval_runs: Mapped[list["EvalRun"]] = relationship(
        "EvalRun", cascade="all, delete-orphan", back_populates="suite"
    )


class TestCase(Base):
    __tablename__ = "test_cases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    suite_id: Mapped[int] = mapped_column(
        ForeignKey("test_suites.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    input_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    grader_type: Mapped[str] = mapped_column(String(50), nullable=False, default="ast")
    expected_symbols: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    expected_imports: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    expected_json_schema: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    expected_stdout: Mapped[str | None] = mapped_column(Text, nullable=True)
    test_harness_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    judge_rubric: Mapped[str | None] = mapped_column(Text, nullable=True)
    judge_pass_threshold: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.7
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )

    suite: Mapped["TestSuite"] = relationship("TestSuite", back_populates="test_cases")
    case_results: Mapped[list["CaseResult"]] = relationship(
        "CaseResult", cascade="all, delete-orphan", back_populates="test_case"
    )


class PromptVersion(Base):
    __tablename__ = "prompt_versions"
    __table_args__ = (
        UniqueConstraint("suite_id", "version_tag", name="uq_suite_version_tag"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    suite_id: Mapped[int] = mapped_column(
        ForeignKey("test_suites.id", ondelete="CASCADE"), index=True, nullable=False
    )
    version_tag: Mapped[str] = mapped_column(String(100), nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    model_name: Mapped[str] = mapped_column(
        String(100), nullable=False, default="gemini-2.5-flash"
    )
    temperature: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )

    suite: Mapped["TestSuite"] = relationship("TestSuite", back_populates="prompt_versions")
    eval_runs: Mapped[list["EvalRun"]] = relationship(
        "EvalRun", cascade="all, delete-orphan", back_populates="prompt_version"
    )


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    suite_id: Mapped[int] = mapped_column(
        ForeignKey("test_suites.id", ondelete="CASCADE"), index=True, nullable=False
    )
    prompt_version_id: Mapped[int] = mapped_column(
        ForeignKey("prompt_versions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending")
    total_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    passed_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pass_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    p50_latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    p95_latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    suite: Mapped["TestSuite"] = relationship("TestSuite", back_populates="eval_runs")
    prompt_version: Mapped["PromptVersion"] = relationship(
        "PromptVersion", back_populates="eval_runs"
    )
    case_results: Mapped[list["CaseResult"]] = relationship(
        "CaseResult", cascade="all, delete-orphan", back_populates="eval_run"
    )


class CaseResult(Base):
    __tablename__ = "case_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("eval_runs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    test_case_id: Mapped[int] = mapped_column(
        ForeignKey("test_cases.id", ondelete="CASCADE"), index=True, nullable=False
    )
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    generated_output: Mapped[str] = mapped_column(Text, nullable=False, default="")
    sandbox_stdout: Mapped[str | None] = mapped_column(Text, nullable=True)
    sandbox_stderr: Mapped[str | None] = mapped_column(Text, nullable=True)
    sandbox_exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    grader_details: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )

    eval_run: Mapped["EvalRun"] = relationship("EvalRun", back_populates="case_results")
    test_case: Mapped["TestCase"] = relationship("TestCase", back_populates="case_results")
