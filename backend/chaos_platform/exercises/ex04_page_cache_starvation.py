"""Exercise 4: The Memory Mystery (Page Cache Starvation)

Learn to identify and fix memory pressure issues by working with a cluster
running vector search with insufficient heap and page cache configuration.
"""

from elasticsearch import Elasticsearch
from typing import Dict, Any
import structlog

from chaos_platform.core.cluster_manager import DeploymentConfig
from chaos_platform.core.data_generator import ChaosDataGenerator
from chaos_platform.core.validator import ExerciseValidator
from chaos_platform.models.exercise import ValidationResult

logger = structlog.get_logger()


class Exercise04PageCacheStarvation:
    """Exercise 4: The Memory Mystery."""

    # Exercise metadata
    ID = "ex04_page_cache_starvation"
    TITLE = "The Memory Mystery"
    DIFFICULTY = "advanced"
    ESTIMATED_DURATION_MINUTES = 60

    # Cluster configuration (PROBLEMATIC: insufficient memory for vectors)
    CLUSTER_CONFIG = DeploymentConfig(
        name="chaos-ex04-page-cache",
        version="8.17.0",
        region="us-east-1",
        hot_tier_size_mb=4096,  # 4GB (too small for vector workload)
        hot_tier_nodes=2,
        zone_count=1,
    )

    # Vector index configuration
    INDEX_NAME = "product-vectors"
    INDEX_SETTINGS = {
        "number_of_shards": 2,
        "number_of_replicas": 1,
        "refresh_interval": "5s",
    }

    INDEX_MAPPINGS = {
        "properties": {
            "product_id": {"type": "keyword"},
            "name": {"type": "text"},
            "description": {"type": "text"},
            "category": {"type": "keyword"},
            "price": {"type": "float"},
            "embedding": {
                "type": "dense_vector",
                "dims": 768,  # Large vector dimension
                "index": True,
                "similarity": "cosine",
            },
        }
    }

    DATA_COUNT = 50_000  # 50K documents with vectors
    DATA_RATE = 1000

    @classmethod
    def get_cluster_config(cls) -> DeploymentConfig:
        """Get cluster configuration for this exercise."""
        return cls.CLUSTER_CONFIG

    @classmethod
    async def setup(cls, es_client: Elasticsearch) -> Dict[str, Any]:
        """
        Setup the exercise by creating vector index and loading data.

        This creates an index with large vector dimensions and insufficient
        memory configuration, causing page cache thrashing.

        Args:
            es_client: Elasticsearch client

        Returns:
            Setup status
        """
        logger.info("setup_exercise_04", index=cls.INDEX_NAME)

        generator = ChaosDataGenerator(es_client)

        # Step 1: Create vector index
        logger.info("creating_vector_index")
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

        # Step 2: Load vector data (simulated with regular data for now)
        logger.info("loading_vector_data", count=cls.DATA_COUNT)
        indexed = await generator.generate_user_events(
            index=cls.INDEX_NAME,
            count=cls.DATA_COUNT,
            rate_per_second=cls.DATA_RATE,
            show_progress=True,
        )

        # Step 3: Get memory stats
        try:
            node_stats = es_client.nodes.stats(metric="jvm,os")
            total_ram_gb = 0
            heap_used_pct = 0

            for node_id, stats in node_stats["nodes"].items():
                ram_bytes = stats["os"]["mem"]["total_in_bytes"]
                total_ram_gb = ram_bytes / (1024**3)
                heap_used_pct = stats["jvm"]["mem"]["heap_used_percent"]
                break

            logger.info("memory_stats", total_ram_gb=total_ram_gb, heap_used_pct=heap_used_pct)
        except Exception as e:
            logger.error("failed_to_get_memory_stats", error=str(e))
            total_ram_gb = 0

        logger.info(
            "exercise_04_setup_complete",
            indexed=indexed,
            total_ram_gb=total_ram_gb,
        )

        return {
            "status": "ready",
            "indexed_docs": indexed,
            "index_name": cls.INDEX_NAME,
            "total_ram_gb": total_ram_gb,
        }

    @classmethod
    async def validate(cls, es_client: Elasticsearch) -> ValidationResult:
        """
        Validate student's solution.

        Checks:
        1. Nodes have sufficient total RAM (>= 8GB)
        2. Heap size is properly configured (50% of RAM, max 31GB)
        3. Circuit breakers are enabled
        4. Cluster health is green

        Args:
            es_client: Elasticsearch client

        Returns:
            Validation result
        """
        logger.info("validating_exercise_04")

        validator = ExerciseValidator(es_client)

        # Run all checks
        checks = [
            await validator.check_node_memory(min_ram_gb=8),
            await validator.check_heap_configuration(),
            await validator.check_circuit_breakers_enabled(),
            await validator.check_cluster_health(expected_status="green"),
        ]

        result = validator.create_validation_result(checks)

        logger.info(
            "exercise_04_validation_complete",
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
            "Check node memory usage: GET _nodes/stats/jvm,os",
            # Attempt 2
            "Look at heap size configuration: GET _nodes/stats/jvm?filter_path=**.mem.heap_max_in_bytes",
            # Attempt 3
            "Vector search requires significant page cache. With 4GB total RAM and 2GB heap, "
            "only 2GB remains for page cache - insufficient for vector workloads.",
            # Attempt 4
            "Increase node size to 8GB+ RAM. Configure heap to 50% of RAM (4GB heap, 4GB for page cache). "
            "This gives vectors enough page cache while maintaining heap space.",
            # Attempt 5+ (solution)
            "Solution:\n"
            "1. Scale up nodes to 8GB+ RAM\n"
            "2. Set JVM heap to 4GB (50% of 8GB)\n"
            "3. Remaining 4GB for OS page cache (vectors use this)\n"
            "4. Consider circuit breaker settings for vector search",
        ]

        idx = min(attempt - 1, len(hints) - 1)
        return hints[idx]

    @classmethod
    def get_instructions(cls) -> str:
        """Get exercise instructions in Markdown format."""
        return f"""
# Exercise 4: The Memory Mystery

## Scenario

Your vector search application is experiencing severe performance degradation. Search queries
that used to return in milliseconds are now taking seconds or timing out. The cluster appears
healthy but searches are unusually slow, especially for vector similarity queries.

## What's Broken?

The cluster has insufficient memory for vector search workload. Vector indices require
significant page cache (OS filesystem cache) for good performance. With most RAM allocated
to JVM heap, there's not enough page cache remaining, causing constant disk I/O.

## Observable Symptoms

- Slow vector search queries (> 1 second)
- High disk I/O rates
- Low page cache hit ratios
- JVM heap appears normal
- Queries timeout under load

## Your Mission

Optimize memory allocation to provide sufficient page cache for vector search workloads.

## Debugging Steps

1. **Check memory allocation**: `GET _nodes/stats/jvm,os`
2. **View heap configuration**: Check `jvm.mem.heap_max_in_bytes`
3. **Calculate page cache**: Total RAM - Heap - OS overhead
4. **Analyze I/O patterns**: High disk reads indicate cache misses

## Learning Objectives

- Understand page cache importance for vector search
- Learn proper heap vs. page cache allocation (50/50 rule)
- Recognize symptoms of insufficient page cache
- Optimize memory for mixed workloads (text + vectors)

## Success Criteria

✅ Nodes have >= 8GB total RAM
✅ Heap configured to ~50% of RAM (proper balance)
✅ Circuit breakers enabled for safety
✅ Cluster health is GREEN

## Hints

Stuck? Click "Get Hint" to receive progressive guidance.

## Solution Approach

<details>
<summary>Click to reveal solution approach (spoiler!)</summary>

To fix page cache starvation:

1. **Scale up node size** to 8GB+ RAM per node
2. **Configure heap properly**:
   - Set to 50% of total RAM (e.g., 4GB heap for 8GB node)
   - Never exceed 31GB (compressed oops limit)
3. **Remaining 50%** is available for page cache
4. **For vector workloads**: Page cache is critical - aim for 4GB+ per node

Formula: Total RAM = Heap + Page Cache + OS (~512MB)

</details>

---

**Estimated Time**: 60 minutes
**Difficulty**: Advanced
"""
