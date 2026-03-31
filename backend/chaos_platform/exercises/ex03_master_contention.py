"""Exercise 3: The Overworked Coordinator (Master Node Contention)

Learn to identify and fix master node performance issues by working with a cluster
that has mixed-role nodes causing coordination bottlenecks.
"""

from elasticsearch import Elasticsearch
from typing import Dict, Any
import structlog
import asyncio

from chaos_platform.core.cluster_manager import DeploymentConfig
from chaos_platform.core.data_generator import ChaosDataGenerator
from chaos_platform.core.validator import ExerciseValidator
from chaos_platform.models.exercise import ValidationResult

logger = structlog.get_logger()


class Exercise03MasterContention:
    """Exercise 3: The Overworked Coordinator."""

    # Exercise metadata
    ID = "ex03_master_contention"
    TITLE = "The Overworked Coordinator"
    DIFFICULTY = "advanced"
    ESTIMATED_DURATION_MINUTES = 60

    # Cluster configuration (PROBLEMATIC: mixed-role masters)
    CLUSTER_CONFIG = DeploymentConfig(
        name="chaos-ex03-master-contention",
        version="8.17.0",
        region="us-east-1",
        hot_tier_size_mb=2048,  # 2GB RAM (too small for mixed roles)
        hot_tier_nodes=3,  # All nodes are master+data+ingest
        zone_count=1,
    )

    # Index for workload
    INDEX_NAME = "products"
    INDEX_SETTINGS = {
        "number_of_shards": 5,
        "number_of_replicas": 1,
        "refresh_interval": "5s",
    }

    INDEX_MAPPINGS = {
        "properties": {
            "@timestamp": {"type": "date"},
            "product_id": {"type": "keyword"},
            "name": {"type": "text"},
            "description": {"type": "text"},
            "category": {"type": "keyword"},
            "price": {"type": "float"},
            "stock": {"type": "integer"},
            "rating": {"type": "float"},
        }
    }

    DATA_COUNT = 100_000  # 100K documents
    DATA_RATE = 3000

    @classmethod
    def get_cluster_config(cls) -> DeploymentConfig:
        """Get cluster configuration for this exercise."""
        return cls.CLUSTER_CONFIG

    @classmethod
    async def setup(cls, es_client: Elasticsearch) -> Dict[str, Any]:
        """
        Setup the exercise by creating index and running multi-threaded workload.

        This creates a cluster where all nodes have mixed roles (master+data+ingest),
        then runs multiple concurrent operations to stress the master responsibilities.

        Args:
            es_client: Elasticsearch client

        Returns:
            Setup status
        """
        logger.info("setup_exercise_03", index=cls.INDEX_NAME)

        generator = ChaosDataGenerator(es_client)

        # Step 1: Create index
        logger.info("creating_index")
        success = generator.create_index_with_settings(
            index=cls.INDEX_NAME,
            settings=cls.INDEX_SETTINGS,
            mappings=cls.INDEX_MAPPINGS,
        )

        if not success:
            return {
                "status": "failed",
                "error": "Failed to create index",
            }

        # Step 2: Load initial data
        logger.info("loading_initial_data", count=cls.DATA_COUNT)
        indexed = await generator.generate_user_events(
            index=cls.INDEX_NAME,
            count=cls.DATA_COUNT,
            rate_per_second=cls.DATA_RATE,
            show_progress=True,
        )

        # Step 3: Start background workload (index churn to stress master)
        logger.info("starting_background_workload")
        # Create and delete temporary indices to stress master node
        for i in range(5):
            temp_index = f"temp-index-{i}"
            try:
                es_client.indices.create(
                    index=temp_index,
                    body={
                        "settings": {"number_of_shards": 1, "number_of_replicas": 0}
                    }
                )
                logger.info("created_temp_index", index=temp_index)
            except Exception as e:
                logger.error("failed_to_create_temp_index", index=temp_index, error=str(e))

        # Step 4: Get cluster stats to show contention
        try:
            pending_tasks = es_client.cluster.pending_tasks()
            task_count = len(pending_tasks.get("tasks", []))
            logger.info("pending_tasks_detected", count=task_count)
        except Exception as e:
            logger.error("failed_to_get_pending_tasks", error=str(e))
            task_count = 0

        logger.info(
            "exercise_03_setup_complete",
            indexed=indexed,
            pending_tasks=task_count,
        )

        return {
            "status": "ready",
            "indexed_docs": indexed,
            "pending_tasks": task_count,
            "index_name": cls.INDEX_NAME,
        }

    @classmethod
    async def validate(cls, es_client: Elasticsearch) -> ValidationResult:
        """
        Validate student's solution.

        Checks:
        1. Cluster has dedicated master nodes
        2. Master nodes have only master role (not data/ingest)
        3. Pending task count is low
        4. Cluster health is green

        Args:
            es_client: Elasticsearch client

        Returns:
            Validation result
        """
        logger.info("validating_exercise_03")

        validator = ExerciseValidator(es_client)

        # Run all checks
        checks = [
            await validator.check_has_dedicated_masters(),
            await validator.check_master_nodes_sizing(min_ram_gb=4),
            await validator.check_pending_tasks(max_pending=10),
            await validator.check_cluster_health(expected_status="green"),
        ]

        result = validator.create_validation_result(checks)

        logger.info(
            "exercise_03_validation_complete",
            passed=result.passed,
            checks_passed=result.passed_count,
            checks_total=result.total_count,
        )

        return result

    @classmethod
    def get_hints(cls, attempt: int) -> str:
        """
        Get progressive hints based on validation attempt.

        Args:
            attempt: Validation attempt number (1-based)

        Returns:
            Hint text
        """
        hints = [
            # Attempt 1
            "Check cluster nodes and their roles: GET _cat/nodes?v&h=name,node.role,master",
            # Attempt 2
            "Look at pending tasks: GET _cluster/pending_tasks",
            # Attempt 3
            "All nodes are acting as masters AND data nodes. This causes the master role "
            "to compete with indexing/search for resources.",
            # Attempt 4
            "Master nodes should be dedicated (only 'master' role). You need to add dedicated "
            "master-only nodes and remove the master role from data nodes.",
            # Attempt 5+ (solution)
            "Solution:\n"
            "1. Add 3 dedicated master-only nodes (small, 2-4GB RAM)\n"
            "2. Remove master role from existing nodes (make them data-only)\n"
            "3. Master nodes should have node.roles: ['master']\n"
            "4. Data nodes should have node.roles: ['data_hot', 'ingest']",
        ]

        idx = min(attempt - 1, len(hints) - 1)
        return hints[idx]

    @classmethod
    def get_instructions(cls) -> str:
        """Get exercise instructions in Markdown format."""
        return f"""
# Exercise 3: The Overworked Coordinator

## Scenario

Your production cluster is experiencing slow operations. Index creation, cluster state updates,
and even simple API calls are taking longer than normal. The cluster health API sometimes
times out. You notice high CPU usage on all nodes.

## What's Broken?

All nodes in the cluster have mixed roles (master + data + ingest). This means the nodes
responsible for cluster coordination (masters) are also handling indexing and search workload,
leading to resource contention and slow coordination.

## Observable Symptoms

- High pending task count (> 10)
- Slow cluster operations (index creation, updates)
- High CPU on all nodes (80-100%)
- `GET _cluster/health` slow to respond
- `GET _cluster/pending_tasks` shows queued operations

## Your Mission

Implement proper node role separation to isolate master responsibilities from data workload.

## Debugging Steps

1. **Check node roles**: `GET _cat/nodes?v&h=name,node.role,master,cpu,ram.percent`
2. **View pending tasks**: `GET _cluster/pending_tasks`
3. **Check master responsibilities**: Notice all nodes have 'm' (master role)
4. **Analyze resource usage**: See high CPU/RAM on all nodes

## Learning Objectives

- Understand Elasticsearch node roles and responsibilities
- Recognize symptoms of master node resource contention
- Learn master node sizing and separation best practices
- Implement dedicated master-only architecture

## Success Criteria

✅ Cluster has dedicated master-only nodes
✅ Master nodes sized appropriately (>= 4GB RAM)
✅ Pending task count is low (< 10)
✅ Cluster health is GREEN and responsive

## Hints

Stuck? Click "Get Hint" to receive progressive guidance.

## Solution Approach

<details>
<summary>Click to reveal solution approach (spoiler!)</summary>

To fix master node contention:

1. **Add dedicated master nodes** (3 nodes recommended):
   - Small size (2-4GB RAM sufficient)
   - Role: `master` only
   - Do NOT give them data or ingest roles

2. **Update existing nodes**:
   - Remove master role
   - Set roles to: `data_hot`, `data_content`, `ingest`

3. **Verify**:
   - `GET _cat/nodes` shows separate master and data nodes
   - Pending tasks drop to near-zero
   - Cluster operations respond quickly

</details>

---

**Estimated Time**: 60 minutes
**Difficulty**: Advanced
"""
