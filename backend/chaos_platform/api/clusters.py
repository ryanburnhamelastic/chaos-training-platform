"""Cluster management API endpoints."""

from fastapi import APIRouter, HTTPException, Depends
from typing import List
import structlog

from chaos_platform.models.cluster import Cluster
from chaos_platform.core.exercise_engine import ExerciseEngine
from chaos_platform.core.cluster_manager import ElasticCloudManager
from chaos_platform.utils.state import get_state_manager

logger = structlog.get_logger()

router = APIRouter()


def get_exercise_engine() -> ExerciseEngine:
    """Dependency injection for ExerciseEngine."""
    cloud_manager = ElasticCloudManager()
    state_manager = get_state_manager()
    return ExerciseEngine(cloud_manager, state_manager)


@router.get("/")
async def list_clusters():
    """List all active clusters for the current user."""
    logger.info("list_clusters")

    state_manager = get_state_manager()
    clusters = state_manager.get_active_clusters()
    return clusters


@router.get("/{cluster_id}")
async def get_cluster(cluster_id: str):
    """Get details about a specific cluster."""
    logger.info("get_cluster", cluster_id=cluster_id)

    state_manager = get_state_manager()
    cluster = state_manager.get_cluster(cluster_id)

    if not cluster:
        raise HTTPException(status_code=404, detail="Cluster not found")

    return cluster


@router.delete("/{cluster_id}")
async def delete_cluster(
    cluster_id: str,
    engine: ExerciseEngine = Depends(get_exercise_engine)
):
    """Manually delete a cluster."""
    logger.info("delete_cluster", cluster_id=cluster_id)

    try:
        await engine.cleanup_exercise(cluster_id)
        return {"status": "deleted", "cluster_id": cluster_id}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error("delete_failed", cluster_id=cluster_id, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to delete cluster: {str(e)}")


@router.get("/cost/summary")
async def cost_summary():
    """Get cost summary for all clusters."""
    logger.info("cost_summary")

    state_manager = get_state_manager()
    summary = state_manager.get_cost_summary()
    return summary
