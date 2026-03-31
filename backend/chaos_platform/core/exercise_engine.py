"""Exercise orchestration engine for managing exercise lifecycle."""

import uuid
from typing import Dict, Any, Optional
from elasticsearch import Elasticsearch
import structlog

from chaos_platform.core.cluster_manager import (
    ElasticCloudManager,
    DeploymentConfig,
)
from chaos_platform.utils.state import StateManager
from chaos_platform.models.exercise import ValidationResult
from chaos_platform.exercises.ex01_shard_hotspot import Exercise01ShardHotspot
from chaos_platform.exercises.ex02_ilm_explosion import Exercise02ILMExplosion
from chaos_platform.exercises.ex03_master_contention import Exercise03MasterContention
from chaos_platform.exercises.ex04_page_cache_starvation import Exercise04PageCacheStarvation
from chaos_platform.exercises.ex05_noisy_neighbor import Exercise05NoisyNeighbor

logger = structlog.get_logger()

# Map exercise IDs to classes
EXERCISE_REGISTRY = {
    "ex01_shard_hotspot": Exercise01ShardHotspot,
    "ex02_ilm_explosion": Exercise02ILMExplosion,
    "ex03_master_contention": Exercise03MasterContention,
    "ex04_page_cache_starvation": Exercise04PageCacheStarvation,
    "ex05_noisy_neighbor": Exercise05NoisyNeighbor,
}


class ExerciseEngine:
    """Orchestrate exercise lifecycle: create cluster, setup, validate, cleanup."""

    def __init__(
        self,
        cloud_manager: ElasticCloudManager,
        state_manager: StateManager,
    ):
        """
        Initialize exercise engine.

        Args:
            cloud_manager: Elastic Cloud API client
            state_manager: State persistence manager
        """
        self.cloud_manager = cloud_manager
        self.state_manager = state_manager

    async def start_exercise(
        self, exercise_id: str, user_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Start an exercise: estimate cost, create cluster, setup exercise.

        Args:
            exercise_id: Exercise identifier (e.g., "ex01_shard_hotspot")
            user_id: Optional user identifier

        Returns:
            Exercise start status with cluster info

        Raises:
            ValueError: If exercise_id is invalid
        """
        logger.info("starting_exercise", exercise_id=exercise_id, user_id=user_id)

        # Validate exercise exists
        if exercise_id not in EXERCISE_REGISTRY:
            raise ValueError(f"Unknown exercise: {exercise_id}")

        exercise_class = EXERCISE_REGISTRY[exercise_id]

        # Check if exercise already has active cluster
        existing_cluster = self.state_manager.get_cluster_by_exercise(exercise_id)
        if existing_cluster and existing_cluster["deleted_at"] is None:
            logger.warning(
                "exercise_already_active",
                exercise_id=exercise_id,
                cluster_id=existing_cluster["id"],
            )
            return {
                "status": "already_active",
                "cluster_id": existing_cluster["id"],
                "message": "Exercise already has an active cluster",
                "cluster": existing_cluster,
            }

        # Get cluster configuration from exercise
        cluster_config = exercise_class.get_cluster_config()

        # Estimate cost
        cost_estimate = self.cloud_manager.estimate_cost(
            size_mb=cluster_config.hot_tier_size_mb,
            nodes=cluster_config.hot_tier_nodes,
            duration_hours=4,  # Default 4-hour duration
        )

        logger.info(
            "cost_estimate",
            exercise_id=exercise_id,
            hourly_rate=cost_estimate["hourly_rate"],
            estimated_total=cost_estimate["estimated_total"],
        )

        # Warn if cost is high
        if cost_estimate["warning"]:
            logger.warning(
                "high_cost_detected",
                estimated_total=cost_estimate["estimated_total"],
            )

        # Create cluster ID
        cluster_id = str(uuid.uuid4())

        # Create cluster record (status: creating)
        self.state_manager.create_cluster(
            cluster_id=cluster_id,
            exercise_id=exercise_id,
            deployment_id="",  # Will update after creation
            region=cluster_config.region,
            hourly_rate=cost_estimate["hourly_rate"],
            estimated_cost=cost_estimate["estimated_total"],
        )

        # Mark exercise as started
        self.state_manager.start_exercise(exercise_id)

        try:
            # Create Elastic Cloud deployment
            logger.info("creating_deployment", cluster_id=cluster_id)
            deployment_result = await self.cloud_manager.create_stateful_deployment(
                config=cluster_config
            )

            deployment_id = deployment_result["deployment_id"]
            credentials = deployment_result["credentials"]

            # Update cluster with deployment info (status: ready)
            self.state_manager.update_cluster_status(
                cluster_id=cluster_id,
                status="ready",
                es_url=credentials["elasticsearch_url"],
                kibana_url=credentials["kibana_url"],
                username=credentials["username"],
                password=credentials["password"],
            )

            # Create Elasticsearch client
            es_client = Elasticsearch(
                credentials["elasticsearch_url"],
                basic_auth=(credentials["username"], credentials["password"]),
                verify_certs=True,
            )

            # Run exercise setup (create index, load data)
            logger.info("running_exercise_setup", exercise_id=exercise_id)
            setup_result = await exercise_class.setup(es_client)

            logger.info(
                "exercise_started_successfully",
                exercise_id=exercise_id,
                cluster_id=cluster_id,
                deployment_id=deployment_id,
            )

            return {
                "status": "ready",
                "cluster_id": cluster_id,
                "deployment_id": deployment_id,
                "credentials": credentials,
                "cost_estimate": cost_estimate,
                "setup_result": setup_result,
            }

        except Exception as e:
            logger.error(
                "exercise_start_failed",
                exercise_id=exercise_id,
                cluster_id=cluster_id,
                error=str(e),
            )

            # Update cluster status to failed
            self.state_manager.update_cluster_status(
                cluster_id=cluster_id,
                status="failed",
            )

            raise

    async def validate_exercise(
        self, exercise_id: str, cluster_id: str
    ) -> ValidationResult:
        """
        Validate student's solution for an exercise.

        Args:
            exercise_id: Exercise identifier
            cluster_id: Cluster ID

        Returns:
            Validation result with checks

        Raises:
            ValueError: If exercise or cluster not found
        """
        logger.info(
            "validating_exercise", exercise_id=exercise_id, cluster_id=cluster_id
        )

        # Validate exercise exists
        if exercise_id not in EXERCISE_REGISTRY:
            raise ValueError(f"Unknown exercise: {exercise_id}")

        exercise_class = EXERCISE_REGISTRY[exercise_id]

        # Get cluster info
        cluster = self.state_manager.get_cluster(cluster_id)
        if not cluster:
            raise ValueError(f"Cluster not found: {cluster_id}")

        if cluster["status"] != "ready":
            raise ValueError(f"Cluster not ready: {cluster['status']}")

        # Create Elasticsearch client
        es_client = Elasticsearch(
            cluster["es_url"],
            basic_auth=(cluster["username"], cluster["password"]),
            verify_certs=True,
        )

        # Run validation
        validation_result = await exercise_class.validate(es_client)

        # Get validation attempt count
        attempts = self.state_manager.get_validation_attempts(exercise_id)
        attempt_number = len(attempts) + 1

        # Record validation attempt
        self.state_manager.record_validation_attempt(
            exercise_id=exercise_id,
            cluster_id=cluster_id,
            attempt_number=attempt_number,
            passed=validation_result.passed,
            checks=[check.model_dump() for check in validation_result.checks],
        )

        # If passed, mark exercise as completed
        if validation_result.passed:
            self.state_manager.complete_exercise(exercise_id)
            logger.info(
                "exercise_completed",
                exercise_id=exercise_id,
                attempt_number=attempt_number,
            )

        logger.info(
            "validation_complete",
            exercise_id=exercise_id,
            passed=validation_result.passed,
            attempt=attempt_number,
        )

        return validation_result

    async def get_exercise_status(self, exercise_id: str) -> Dict[str, Any]:
        """
        Get current status of an exercise.

        Args:
            exercise_id: Exercise identifier

        Returns:
            Exercise status information
        """
        # Get exercise progress
        progress = self.state_manager.get_exercise_progress(exercise_id)

        # Get active cluster
        cluster = self.state_manager.get_cluster_by_exercise(exercise_id)

        # Get validation attempts
        attempts = self.state_manager.get_validation_attempts(exercise_id)

        return {
            "exercise_id": exercise_id,
            "progress": progress,
            "cluster": cluster,
            "validation_attempts": len(attempts),
            "latest_attempt": attempts[0] if attempts else None,
        }

    async def cleanup_exercise(self, cluster_id: str) -> None:
        """
        Cleanup exercise by deleting cluster.

        Args:
            cluster_id: Cluster ID to delete
        """
        logger.info("cleaning_up_exercise", cluster_id=cluster_id)

        # Get cluster info
        cluster = self.state_manager.get_cluster(cluster_id)
        if not cluster:
            raise ValueError(f"Cluster not found: {cluster_id}")

        if cluster["deleted_at"] is not None:
            logger.warning("cluster_already_deleted", cluster_id=cluster_id)
            return

        # Delete deployment
        if cluster["deployment_id"]:
            try:
                await self.cloud_manager.delete_deployment(cluster["deployment_id"])
                logger.info(
                    "deployment_deleted",
                    cluster_id=cluster_id,
                    deployment_id=cluster["deployment_id"],
                )
            except Exception as e:
                logger.error(
                    "deployment_deletion_failed",
                    cluster_id=cluster_id,
                    error=str(e),
                )

        # Mark cluster as deleted
        self.state_manager.mark_cluster_deleted(cluster_id)

        logger.info("exercise_cleanup_complete", cluster_id=cluster_id)

    def get_hints(self, exercise_id: str, attempt: int) -> str:
        """
        Get progressive hints for an exercise.

        Args:
            exercise_id: Exercise identifier
            attempt: Validation attempt number

        Returns:
            Hint text
        """
        if exercise_id not in EXERCISE_REGISTRY:
            raise ValueError(f"Unknown exercise: {exercise_id}")

        exercise_class = EXERCISE_REGISTRY[exercise_id]
        return exercise_class.get_hints(attempt)

    def get_instructions(self, exercise_id: str) -> str:
        """
        Get exercise instructions.

        Args:
            exercise_id: Exercise identifier

        Returns:
            Instructions in Markdown format
        """
        if exercise_id not in EXERCISE_REGISTRY:
            raise ValueError(f"Unknown exercise: {exercise_id}")

        exercise_class = EXERCISE_REGISTRY[exercise_id]
        return exercise_class.get_instructions()
