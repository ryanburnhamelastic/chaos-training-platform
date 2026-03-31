"""Exercise-related API endpoints."""

from fastapi import APIRouter, HTTPException, Depends
from typing import List
import structlog

from chaos_platform.models.exercise import Exercise, ExerciseStatus, ValidationResult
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


@router.get("/", response_model=List[Exercise])
async def list_exercises():
    """List all available exercises."""
    # TODO: Load from database or exercise catalog
    exercises = [
        Exercise(
            id="ex01_shard_hotspot",
            title="The Unbalanced Cluster",
            description="Your e-commerce cluster is slow despite having multiple nodes. One node is maxed out while others sit idle.",
            difficulty="beginner",
            estimated_duration_minutes=30,
            learning_objectives=[
                "Diagnose performance bottlenecks in distributed systems",
                "Use Elasticsearch diagnostic APIs effectively",
                "Understand data distribution patterns",
                "Apply corrective actions to rebalance workload",
            ],
        ),
        Exercise(
            id="ex02_ilm_explosion",
            title="The Growing Cluster State",
            description="Your logging cluster is creating hundreds of tiny indices. Cluster state is growing rapidly and operations are slowing down.",
            difficulty="intermediate",
            estimated_duration_minutes=45,
            learning_objectives=[
                "Identify index management anti-patterns",
                "Analyze cluster state size and composition",
                "Implement proper lifecycle policies",
                "Optimize data stream configurations",
            ],
        ),
        Exercise(
            id="ex03_master_contention",
            title="The Overworked Coordinator",
            description="Your cluster is experiencing slow operations and high pending task counts. Something is overwhelming a critical component.",
            difficulty="advanced",
            estimated_duration_minutes=60,
            learning_objectives=[
                "Diagnose cluster coordination issues",
                "Analyze node responsibilities and workload",
                "Understand architectural separation patterns",
                "Implement proper resource allocation",
            ],
        ),
        Exercise(
            id="ex04_page_cache_starvation",
            title="The Memory Mystery",
            description="Your vector search application is experiencing severe performance degradation. Response times are increasing and queries are timing out.",
            difficulty="advanced",
            estimated_duration_minutes=60,
            learning_objectives=[
                "Understand memory management in search workloads",
                "Diagnose cache thrashing and memory pressure",
                "Analyze vector search performance characteristics",
                "Optimize memory allocation for mixed workloads",
            ],
        ),
        Exercise(
            id="ex05_noisy_neighbor",
            title="The Unpredictable Performance",
            description="Your multi-tenant cluster has inconsistent performance. Some tenants experience slowdowns at seemingly random times.",
            difficulty="advanced",
            estimated_duration_minutes=75,
            learning_objectives=[
                "Identify resource contention in shared environments",
                "Implement tenant isolation strategies",
                "Configure resource limits and quotas",
                "Design fair resource allocation policies",
            ],
        ),
    ]
    return exercises


@router.get("/{exercise_id}", response_model=Exercise)
async def get_exercise(exercise_id: str):
    """Get details about a specific exercise."""
    logger.info("get_exercise", exercise_id=exercise_id)

    # Return exercise metadata based on ID
    exercises = {
        "ex01_shard_hotspot": Exercise(
            id="ex01_shard_hotspot",
            title="The Unbalanced Cluster",
            description="Your e-commerce cluster is slow despite having multiple nodes. One node is maxed out while others sit idle.",
            difficulty="beginner",
            estimated_duration_minutes=30,
            learning_objectives=[
                "Diagnose performance bottlenecks in distributed systems",
                "Use Elasticsearch diagnostic APIs effectively",
                "Understand data distribution patterns",
                "Apply corrective actions to rebalance workload",
            ],
        ),
        "ex02_ilm_explosion": Exercise(
            id="ex02_ilm_explosion",
            title="The Growing Cluster State",
            description="Your logging cluster is creating hundreds of tiny indices. Cluster state is growing rapidly and operations are slowing down.",
            difficulty="intermediate",
            estimated_duration_minutes=45,
            learning_objectives=[
                "Identify index management anti-patterns",
                "Analyze cluster state size and composition",
                "Implement proper lifecycle policies",
                "Optimize data stream configurations",
            ],
        ),
        "ex03_master_contention": Exercise(
            id="ex03_master_contention",
            title="The Overworked Coordinator",
            description="Your cluster is experiencing slow operations and high pending task counts. Something is overwhelming a critical component.",
            difficulty="advanced",
            estimated_duration_minutes=60,
            learning_objectives=[
                "Diagnose cluster coordination issues",
                "Analyze node responsibilities and workload",
                "Understand architectural separation patterns",
                "Implement proper resource allocation",
            ],
        ),
        "ex04_page_cache_starvation": Exercise(
            id="ex04_page_cache_starvation",
            title="The Memory Mystery",
            description="Your vector search application is experiencing severe performance degradation. Response times are increasing and queries are timing out.",
            difficulty="advanced",
            estimated_duration_minutes=60,
            learning_objectives=[
                "Understand memory management in search workloads",
                "Diagnose cache thrashing and memory pressure",
                "Analyze vector search performance characteristics",
                "Optimize memory allocation for mixed workloads",
            ],
        ),
        "ex05_noisy_neighbor": Exercise(
            id="ex05_noisy_neighbor",
            title="The Unpredictable Performance",
            description="Your multi-tenant cluster has inconsistent performance. Some tenants experience slowdowns at seemingly random times.",
            difficulty="advanced",
            estimated_duration_minutes=75,
            learning_objectives=[
                "Identify resource contention in shared environments",
                "Implement tenant isolation strategies",
                "Configure resource limits and quotas",
                "Design fair resource allocation policies",
            ],
        ),
    }

    if exercise_id not in exercises:
        raise HTTPException(status_code=404, detail="Exercise not found")

    return exercises[exercise_id]


@router.get("/{exercise_id}/instructions")
async def get_exercise_instructions(
    exercise_id: str,
    engine: ExerciseEngine = Depends(get_exercise_engine)
):
    """Get detailed exercise instructions in Markdown format."""
    logger.info("get_exercise_instructions", exercise_id=exercise_id)

    try:
        instructions = engine.get_instructions(exercise_id)
        return {"instructions": instructions}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{exercise_id}/start")
async def start_exercise(
    exercise_id: str,
    engine: ExerciseEngine = Depends(get_exercise_engine)
):
    """
    Start an exercise by creating a cluster and applying misconfiguration.

    This is a long-running operation that:
    1. Creates an Elastic Cloud cluster
    2. Applies exercise-specific misconfiguration
    3. Loads test data
    4. Returns cluster connection info
    """
    logger.info("start_exercise", exercise_id=exercise_id)

    try:
        result = await engine.start_exercise(exercise_id)
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error("start_exercise_failed", exercise_id=exercise_id, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to start exercise: {str(e)}")


@router.get("/{exercise_id}/status")
async def get_exercise_status(
    exercise_id: str,
    engine: ExerciseEngine = Depends(get_exercise_engine)
):
    """Get current status of a running exercise."""
    logger.info("get_exercise_status", exercise_id=exercise_id)

    try:
        status = await engine.get_exercise_status(exercise_id)
        return status
    except Exception as e:
        logger.error("get_status_failed", exercise_id=exercise_id, error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{exercise_id}/validate", response_model=ValidationResult)
async def validate_solution(
    exercise_id: str,
    engine: ExerciseEngine = Depends(get_exercise_engine)
):
    """
    Validate student's solution to the exercise.

    Runs validation checks against the cluster to determine if the
    issue has been correctly fixed.
    """
    logger.info("validate_solution", exercise_id=exercise_id)

    try:
        # Get cluster for this exercise
        state_manager = get_state_manager()
        cluster = state_manager.get_cluster_by_exercise(exercise_id)

        if not cluster:
            raise HTTPException(status_code=404, detail="No active cluster found for this exercise")

        result = await engine.validate_exercise(exercise_id, cluster["id"])
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error("validate_failed", exercise_id=exercise_id, error=str(e))
        raise HTTPException(status_code=500, detail=f"Validation failed: {str(e)}")


@router.get("/{exercise_id}/hints")
async def get_hints(
    exercise_id: str,
    attempt: int = 1,
    engine: ExerciseEngine = Depends(get_exercise_engine)
):
    """Get progressive hints based on validation attempt number."""
    logger.info("get_hints", exercise_id=exercise_id, attempt=attempt)

    try:
        hint = engine.get_hints(exercise_id, attempt)
        return {"hint": hint, "attempt": attempt}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.delete("/{exercise_id}")
async def stop_exercise(
    exercise_id: str,
    engine: ExerciseEngine = Depends(get_exercise_engine)
):
    """
    Stop an exercise and cleanup resources.

    Deletes the Elastic Cloud cluster and marks exercise as stopped.
    """
    logger.info("stop_exercise", exercise_id=exercise_id)

    try:
        # Get cluster for this exercise
        state_manager = get_state_manager()
        cluster = state_manager.get_cluster_by_exercise(exercise_id)

        if not cluster:
            raise HTTPException(status_code=404, detail="No active cluster found for this exercise")

        await engine.cleanup_exercise(cluster["id"])
        return {"status": "stopped", "cluster_id": cluster["id"]}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error("stop_failed", exercise_id=exercise_id, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to stop exercise: {str(e)}")
