"""Progress tracking API endpoints."""

from fastapi import APIRouter
from typing import Dict, Any
import structlog

from chaos_platform.utils.state import get_state_manager

logger = structlog.get_logger()

router = APIRouter()


@router.get("/summary")
async def get_progress_summary() -> Dict[str, Any]:
    """
    Get overall progress summary.

    Returns completion statistics across all exercises.
    """
    logger.info("get_progress_summary")

    state_manager = get_state_manager()
    stats = state_manager.get_completion_stats()

    return stats


@router.get("/exercises")
async def get_all_exercise_progress() -> Dict[str, Dict[str, Any]]:
    """
    Get progress for all exercises.

    Returns a map of exercise_id to progress information.
    """
    logger.info("get_all_exercise_progress")

    state_manager = get_state_manager()
    progress = state_manager.get_all_exercise_progress()

    # Add default "not_started" status for exercises without progress
    all_exercise_ids = [
        "ex01_shard_hotspot",
        "ex02_ilm_explosion",
        "ex03_master_contention",
        "ex04_page_cache_starvation",
        "ex05_noisy_neighbor",
    ]

    for exercise_id in all_exercise_ids:
        if exercise_id not in progress:
            progress[exercise_id] = {
                "status": "not_started",
                "started_at": None,
                "completed_at": None,
                "validation_attempts": 0,
            }

    return progress


@router.get("/exercises/{exercise_id}")
async def get_exercise_progress(exercise_id: str) -> Dict[str, Any]:
    """
    Get progress for a specific exercise.

    Args:
        exercise_id: Exercise identifier

    Returns:
        Exercise progress information
    """
    logger.info("get_exercise_progress", exercise_id=exercise_id)

    state_manager = get_state_manager()
    progress = state_manager.get_exercise_progress(exercise_id)

    if not progress:
        return {
            "exercise_id": exercise_id,
            "status": "not_started",
            "started_at": None,
            "completed_at": None,
            "validation_attempts": 0,
        }

    return {
        "exercise_id": exercise_id,
        **progress,
    }


@router.post("/exercises/{exercise_id}/reset")
async def reset_exercise_progress(exercise_id: str) -> Dict[str, Any]:
    """
    Reset progress for a specific exercise.

    This allows students to retry an exercise from the beginning.

    Args:
        exercise_id: Exercise identifier

    Returns:
        Reset confirmation
    """
    logger.info("reset_exercise_progress", exercise_id=exercise_id)

    state_manager = get_state_manager()

    # Delete progress for this exercise
    cursor = state_manager.conn.cursor()
    cursor.execute(
        "DELETE FROM exercise_progress WHERE exercise_id = ?",
        (exercise_id,),
    )
    state_manager.conn.commit()

    # Delete validation attempts for this exercise
    cursor.execute(
        "DELETE FROM validation_attempts WHERE exercise_id = ?",
        (exercise_id,),
    )
    state_manager.conn.commit()

    logger.info("exercise_progress_reset", exercise_id=exercise_id)

    return {
        "exercise_id": exercise_id,
        "status": "reset",
        "message": "Exercise progress reset successfully",
    }
