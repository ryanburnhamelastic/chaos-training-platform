"""Pydantic models for cluster management."""

from pydantic import BaseModel, Field
from typing import Optional, Literal
from datetime import datetime


class Cluster(BaseModel):
    """Cluster information."""

    id: str = Field(..., description="Internal cluster ID")
    deployment_id: str = Field(..., description="Elastic Cloud deployment ID")
    exercise_id: str = Field(..., description="Associated exercise ID")
    region: str = Field(..., description="Cloud region")
    status: Literal["creating", "ready", "deleting", "deleted", "failed"]
    es_url: Optional[str] = None
    kibana_url: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None
    created_at: datetime
    deleted_at: Optional[datetime] = None
    hourly_rate: float = Field(..., description="Hourly cost in USD")
    estimated_cost: float = Field(..., description="Total estimated cost in USD")


class ClusterConfig(BaseModel):
    """Configuration for creating a new cluster."""

    name: str
    version: str = "8.17.0"
    region: str = "us-east-1"
    size: Literal["small", "medium", "large"] = "small"
    hot_tier_nodes: int = 2
    hot_tier_size_mb: int = 4096  # 4GB RAM per node
    zone_count: int = 1


class CostEstimate(BaseModel):
    """Cost estimation for a cluster."""

    hourly_rate: float
    estimated_duration_hours: int
    estimated_total: float
    warning: bool = False
    message: Optional[str] = None
