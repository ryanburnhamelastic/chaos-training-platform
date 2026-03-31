"""Exercise 1: Single-Shard Hotspot (Beginner)

Learn to identify and fix shard allocation bottlenecks by working with a
cluster that has all traffic hitting a single shard.
"""

from elasticsearch import Elasticsearch
from typing import Dict, Any
import structlog

from chaos_platform.core.cluster_manager import DeploymentConfig
from chaos_platform.core.data_generator import ChaosDataGenerator
from chaos_platform.core.validator import ExerciseValidator
from chaos_platform.models.exercise import ValidationResult

logger = structlog.get_logger()


class Exercise01ShardHotspot:
    """Exercise 1: Single-Shard Hotspot."""

    # Exercise metadata
    ID = "ex01_shard_hotspot"
    TITLE = "Single-Shard Hotspot"
    DIFFICULTY = "beginner"
    ESTIMATED_DURATION_MINUTES = 30

    # Cluster configuration
    CLUSTER_CONFIG = DeploymentConfig(
        name="chaos-ex01-shard-hotspot",
        version="8.17.0",
        region="us-east-1",
        hot_tier_size_mb=4096,  # 4GB RAM per node
        hot_tier_nodes=2,
        zone_count=1,
    )

    # Index configuration (PROBLEMATIC: single shard)
    INDEX_NAME = "user-events"
    INDEX_SETTINGS = {
        "number_of_shards": 1,  # BOTTLENECK!
        "number_of_replicas": 1,
        "refresh_interval": "1s",
    }

    INDEX_MAPPINGS = {
        "properties": {
            "@timestamp": {"type": "date"},
            "user_id": {"type": "keyword"},
            "session_id": {"type": "keyword"},
            "action": {"type": "keyword"},
            "product_id": {"type": "keyword"},
            "product_name": {"type": "text"},
            "category": {"type": "keyword"},
            "price": {"type": "float"},
            "duration_ms": {"type": "integer"},
            "user_agent": {"type": "keyword"},
            "ip_address": {"type": "ip"},
            "country": {"type": "keyword"},
            "city": {"type": "keyword"},
        }
    }

    # Data generation parameters
    DATA_COUNT = 1_000_000  # 1M documents
    DATA_RATE = 5000  # docs per second

    @classmethod
    def get_cluster_config(cls) -> DeploymentConfig:
        """Get cluster configuration for this exercise."""
        return cls.CLUSTER_CONFIG

    @classmethod
    async def setup(cls, es_client: Elasticsearch) -> Dict[str, Any]:
        """
        Setup the exercise by creating index and loading data.

        This creates a problematic single-shard index and loads data,
        demonstrating a shard hotspot.

        Args:
            es_client: Elasticsearch client

        Returns:
            Setup status
        """
        logger.info("setup_exercise_01", index=cls.INDEX_NAME)

        generator = ChaosDataGenerator(es_client)

        # Step 1: Create index with problematic single shard
        logger.info("creating_problematic_index", shards=1)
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

        # Step 2: Load data to demonstrate hotspot
        logger.info("loading_data", count=cls.DATA_COUNT)
        indexed = await generator.generate_user_events(
            index=cls.INDEX_NAME,
            count=cls.DATA_COUNT,
            rate_per_second=cls.DATA_RATE,
            show_progress=True,
        )

        # Step 3: Get index stats
        stats = generator.get_index_stats(cls.INDEX_NAME)

        logger.info(
            "exercise_01_setup_complete",
            indexed=indexed,
            stats=stats,
        )

        return {
            "status": "ready",
            "indexed_docs": indexed,
            "index_name": cls.INDEX_NAME,
            "stats": stats,
        }

    @classmethod
    async def validate(cls, es_client: Elasticsearch) -> ValidationResult:
        """
        Validate student's solution.

        Checks:
        1. Index has 4-6 primary shards (not 1)
        2. Shards are distributed across nodes
        3. Node utilization is balanced
        4. Cluster health is green

        Args:
            es_client: Elasticsearch client

        Returns:
            Validation result
        """
        logger.info("validating_exercise_01", index=cls.INDEX_NAME)

        validator = ExerciseValidator(es_client)

        # Run all checks
        checks = [
            await validator.check_shard_count(
                index=cls.INDEX_NAME, min_shards=4, max_shards=6
            ),
            await validator.check_shard_distribution(
                index=cls.INDEX_NAME, max_deviation=0.3
            ),
            await validator.check_node_utilization(max_deviation=0.5),
            await validator.check_cluster_health(expected_status="green"),
        ]

        result = validator.create_validation_result(checks)

        logger.info(
            "exercise_01_validation_complete",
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
            "Check how many shards the index has using: GET _cat/shards/user-events?v",
            # Attempt 2
            "The index was created with only 1 shard. Check index settings with: "
            "GET /user-events/_settings",
            # Attempt 3
            "Shards cannot be changed after index creation. You need to reindex with "
            "more shards (4-6 recommended).",
            # Attempt 4
            "Create a new index with proper shard count, then use the _reindex API to "
            "copy data from user-events to the new index.",
            # Attempt 5+ (solution)
            "Solution:\n"
            "1. PUT /user-events-v2 with number_of_shards: 5\n"
            "2. POST /_reindex from user-events to user-events-v2\n"
            "3. Optionally update alias to point to new index",
        ]

        idx = min(attempt - 1, len(hints) - 1)
        return hints[idx]

    @classmethod
    def get_instructions(cls) -> str:
        """Get exercise instructions in Markdown format."""
        return f"""
# Exercise 1: Single-Shard Hotspot

## Scenario

Your e-commerce platform's user events index is experiencing severe performance issues.
Despite having a 2-node cluster, only one node is under heavy load while the other sits idle.
Users are complaining about slow search and indexing times.

## What's Broken?

The index was created with only **1 primary shard**, causing all traffic to hit a single node.
This is a classic shard allocation bottleneck.

## Observable Symptoms

- One node at 90%+ CPU, other node at 20-30%
- Bulk indexing latency spikes
- Uneven disk usage across nodes
- `_cat/thread_pool` shows high queue on one node

## Your Mission

Fix the shard allocation to distribute load evenly across the cluster.

## Debugging Steps

1. **Check cluster health**: `GET /_cluster/health`
2. **View shard allocation**: `GET /_cat/shards/user-events?v`
3. **Check index settings**: `GET /user-events/_settings`
4. **View node stats**: `GET /_nodes/stats`

## Learning Objectives

- Understand how shard count affects cluster distribution
- Learn that shard count cannot be changed after index creation
- Practice using the `_reindex` API
- Understand the relationship between shards and nodes

## Success Criteria

✅ Index has 4-6 primary shards
✅ Shards are evenly distributed across nodes
✅ Node utilization is balanced
✅ Cluster health is GREEN

## Hints

Stuck? Click "Get Hint" to receive progressive guidance.

## Solution Approach

<details>
<summary>Click to reveal solution approach (spoiler!)</summary>

The only way to change shard count is to reindex:

1. Create new index with proper shard count (4-6 shards)
2. Use `_reindex` API to copy data
3. Update application to use new index (or use alias)

</details>

---

**Estimated Time**: 30 minutes
**Difficulty**: Beginner
"""
