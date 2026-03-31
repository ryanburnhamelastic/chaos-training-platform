"""Pydantic models for exercises and validation."""

from pydantic import BaseModel, Field
from typing import List, Optional, Literal
from datetime import datetime


class Exercise(BaseModel):
    """Exercise definition."""

    id: str = Field(..., description="Unique exercise identifier")
    title: str = Field(..., description="Exercise title")
    description: str = Field(..., description="Short description")
    difficulty: Literal["beginner", "intermediate", "advanced"] = Field(
        ..., description="Difficulty level"
    )
    estimated_duration_minutes: int = Field(..., description="Estimated time to complete")
    learning_objectives: List[str] = Field(..., description="Learning objectives")


class ExerciseStatus(BaseModel):
    """Current status of a running exercise."""

    exercise_id: str
    status: Literal["not_started", "creating", "ready", "in_progress", "completed", "failed"]
    cluster_id: Optional[str] = None
    cluster_status: Optional[Literal["creating", "ready", "deleting", "deleted"]] = None
    cluster_url: Optional[str] = None
    cluster_username: Optional[str] = None
    cluster_password: Optional[str] = None
    kibana_url: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    validation_attempts: int = 0
    cost_estimate: Optional[float] = None


class ValidationCheck(BaseModel):
    """Individual validation check result."""

    name: str
    description: str
    passed: bool
    actual_value: Optional[str] = None
    expected_value: Optional[str] = None
    severity: Literal["critical", "warning", "info"] = "critical"
    hint: Optional[str] = None


class ValidationResult(BaseModel):
    """Result of exercise validation."""

    passed: bool
    checks: List[ValidationCheck]
    total_count: int
    passed_count: int
    hint: Optional[str] = None

    @property
    def all_passed(self) -> bool:
        """Check if all critical checks passed."""
        return all(check.passed for check in self.checks if check.severity == "critical")
