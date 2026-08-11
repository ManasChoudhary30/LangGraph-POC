"""Pydantic schemas — the schema-validated I/O contracts for every step.

The strategy calls out "structured, schema-validated output" as a first-class
requirement (normalization Step 3, classification Step 5). Using Pydantic here
keeps the same validation model end-to-end with your FastAPI + Pydantic stack.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Severity(str, Enum):
    sev1 = "SEV1"
    sev2 = "SEV2"
    sev3 = "SEV3"
    sev4 = "SEV4"


class Category(str, Enum):
    application = "Application"
    database = "Database"
    network = "Network"
    infrastructure = "Infrastructure"
    security = "Security"
    unknown = "Unknown"


class NormalizedTicket(BaseModel):
    """Step 3 — messy free-text ticket cleaned into fields."""

    title: str
    symptom: str = Field(description="What is actually going wrong, one line.")
    affected_service: str = Field(description="Primary service/component impacted.")
    onset: str = Field(description="When it started, e.g. '14:00' or '2pm'.")
    severity: Severity


class Classification(BaseModel):
    """Step 5 — single-shot categorisation, no agent loop."""

    category: Category
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str


class InvestigationPlan(BaseModel):
    """Agent 1 output — an ordered, reviewable plan built from RAG context."""

    steps: list[str] = Field(description="Ordered investigation steps.")
    hypothesis: str = Field(description="Leading hypothesis to test first.")


class ToolCall(BaseModel):
    """Agent 2 decision — which tool to call next, or stop."""

    tool: str = Field(description="Tool name to call, or 'DONE' to stop.")
    query: str = Field(default="", description="Argument/query for the tool.")
    reason: str = Field(description="Why this step, in one line.")


class RootCauseAnalysis(BaseModel):
    """Steps 11-12 — grounded root-cause analysis (the WHY)."""

    root_cause: str
    evidence_summary: str = Field(description="Correlated evidence chain.")
    runbook_ref: str = Field(default="", description="Runbook id if one applies.")
    confidence: float = Field(ge=0.0, le=1.0)


class Resolution(BaseModel):
    """Step 13 — the fix (the WHAT-TO-DO), generated from the RCA + runbook.

    Diagnosis without a fix is only half the job, so this always includes how to
    *validate* the fix worked and how to *prevent* a recurrence.
    """

    resolution_steps: list[str] = Field(description="Ordered remediation actions.")
    validation_steps: list[str] = Field(description="How to confirm the fix worked.")
    preventive_measures: list[str] = Field(description="How to stop it recurring.")
    risk: str = Field(description="Risk of applying the fix, one line.")
