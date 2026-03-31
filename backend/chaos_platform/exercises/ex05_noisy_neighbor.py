"""Exercise 5: The Unpredictable Performance (Noisy Neighbor)

Learn to identify and fix multi-tenant resource contention by working with a cluster
where one tenant's workload affects others.
"""

from elasticsearch import Elasticsearch
from typing import Dict, Any
import structlog

from chaos_platform.core.cluster_manager import DeploymentConfig
from chaos_platform.core.data_generator import ChaosDataGenerator
from chaos_platform.core.validator import ExerciseValidator
from chaos_platform.models.exercise import ValidationResult

logger = structlog.get_logger()


class Exercise05NoisyNeighbor:
    """Exercise 5: The Unpredictable Performance."""

    # Exercise metadata
    ID = "ex05_noisy_neighbor"
    TITLE = "The Unpredictable Performance"
    DIFFICULTY = "advanced"
    ESTIMATED_DURATION_MINUTES = 75

    # Cluster configuration
    CLUSTER_CONFIG = DeploymentConfig(
        name="chaos-ex05-noisy-neighbor",
        version="8.17.0",
        region="us-east-1",
        hot_tier_size_mb=4096,  # 4GB per node
        hot_tier_nodes=2,
        zone_count=1,
    )

    # Multi-tenant indices
    TENANT_A_INDEX = "tenant-a-logs"
    TENANT_B_INDEX = "tenant-b-logs"
    TENANT_C_INDEX = "tenant-c-logs"

    INDEX_SETTINGS = {
        "number_of_shards": 2,
        "number_of_replicas": 1,
    }

    INDEX_MAPPINGS = {
        "properties": {
            "@timestamp": {"type": "date"},
            "tenant_id": {"type": "keyword"},
            "log.level": {"type": "keyword"},
            "message": {"type": "text"},
            "service": {"type": "keyword"},
            "host": {"type": "keyword"},
        }
    }

    DATA_COUNT_PER_TENANT = 100_000  # 100K per tenant
    DATA_RATE = 3000

    @classmethod
    def get_cluster_config(cls) -> DeploymentConfig:
        """Get cluster configuration for this exercise."""
        return cls.CLUSTER_CONFIG

    @classmethod
    async def setup(cls, es_client: Elasticsearch) -> Dict[str, Any]:
        """
        Setup the exercise by creating multi-tenant indices and loading data.

        This creates multiple tenant indices without proper isolation, allowing
        one tenant to affect others' performance.

        Args:
            es_client: Elasticsearch client

        Returns:
            Setup status
        """
        logger.info("setup_exercise_05")

        generator = ChaosDataGenerator(es_client)

        # Step 1: Create tenant indices
        for index_name in [cls.TENANT_A_INDEX, cls.TENANT_B_INDEX, cls.TENANT_C_INDEX]:
            logger.info("creating_tenant_index", index=index_name)
            success = generator.create_index_with_settings(
                index=index_name,
                settings=cls.INDEX_SETTINGS,
                mappings=cls.INDEX_MAPPINGS,
            )

            if not success:
                return {
                    "status": "failed",
                    "error": f"Failed to create index {index_name}",
                }

        # Step 2: Load data for each tenant
        total_indexed = 0
        for index_name in [cls.TENANT_A_INDEX, cls.TENANT_B_INDEX, cls.TENANT_C_INDEX]:
            logger.info("loading_tenant_data", index=index_name)
            indexed = await generator.generate_logs(
                index=index_name,
                count=cls.DATA_COUNT_PER_TENANT,
                rate_per_second=cls.DATA_RATE,
                show_progress=True,
            )
            total_indexed += indexed

        # Step 3: Simulate heavy load on Tenant A (noisy neighbor)
        logger.info("simulating_noisy_neighbor", tenant="A")
        # Tenant A generates 3x more load
        await generator.generate_logs(
            index=cls.TENANT_A_INDEX,
            count=cls.DATA_COUNT_PER_TENANT * 2,
            rate_per_second=cls.DATA_RATE * 2,
            show_progress=False,
        )

        logger.info(
            "exercise_05_setup_complete",
            total_indexed=total_indexed,
        )

        return {
            "status": "ready",
            "total_indexed": total_indexed,
            "tenants": 3,
        }

    @classmethod
    async def validate(cls, es_client: Elasticsearch) -> ValidationResult:
        """
        Validate student's solution.

        Checks:
        1. Search rate limiting configured
        2. Index rate limiting configured
        3. Shard allocation awareness enabled
        4. Cluster health is green

        Args:
            es_client: Elasticsearch client

        Returns:
            Validation result
        """
        logger.info("validating_exercise_05")

        validator = ExerciseValidator(es_client)

        # Run all checks
        checks = [
            await validator.check_search_throttling_enabled(),
            await validator.check_index_throttling_enabled(),
            await validator.check_shard_allocation_awareness(),
            await validator.check_cluster_health(expected_status="green"),
        ]

        result = validator.create_validation_result(checks)

        logger.info(
            "exercise_05_validation_complete",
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
            "Check current cluster settings: GET _cluster/settings?include_defaults=true&filter_path=*.search*,*.indexing*",
            # Attempt 2
            "Look at shard allocation for each tenant: GET _cat/shards/tenant-*?v&h=index,shard,node",
            # Attempt 3
            "One tenant (Tenant A) is generating significantly more load than others, "
            "but there's no rate limiting or resource isolation configured.",
            # Attempt 4
            "Configure search and indexing throttling to prevent one tenant from consuming all resources. "
            "Also consider shard allocation awareness to distribute tenants across nodes.",
            # Attempt 5+ (solution)
            "Solution:\n"
            "1. Enable search throttling: indices.search.slowlog.threshold.*\n"
            "2. Enable index throttling: indices.indexing.slowlog.threshold.*\n"
            "3. Configure shard allocation awareness with tenant labels\n"
            "4. Set per-index rate limits if using index-level settings",
        ]

        idx = min(attempt - 1, len(hints) - 1)
        return hints[idx]

    @classmethod
    def get_instructions(cls) -> str:
        """Get exercise instructions in Markdown format."""
        return f"""
# Exercise 5: The Unpredictable Performance

## Scenario

Your multi-tenant logging cluster has inconsistent performance. Some tenants experience
fast searches while others see timeouts. The pattern seems random - sometimes Tenant B
is slow, other times Tenant C. Performance varies throughout the day.

## What's Broken?

The cluster has no resource isolation between tenants. When one tenant generates heavy
load (Tenant A is the "noisy neighbor"), it consumes cluster resources, degrading
performance for other tenants.

## Observable Symptoms

- Inconsistent query performance across tenants
- Some tenants timeout while others respond quickly
- No correlation between data size and performance
- Performance degrades when certain tenants are active
- Queue build-up during peak times

## Your Mission

Implement tenant isolation and resource limits to ensure fair resource allocation.

## Debugging Steps

1. **Check shard distribution**: `GET _cat/shards/tenant-*?v&h=index,shard,node`
2. **View cluster settings**: `GET _cluster/settings`
3. **Analyze search performance**: `GET _cat/thread_pool/search?v`
4. **Check throttling**: Look for rate limiting configuration

## Learning Objectives

- Understand multi-tenancy challenges in shared clusters
- Learn resource isolation strategies (throttling, quotas)
- Implement shard allocation awareness for tenant separation
- Configure fair resource allocation policies

## Success Criteria

✅ Search rate limiting configured
✅ Index rate limiting configured
✅ Shard allocation awareness enabled
✅ Cluster health is GREEN

## Hints

Stuck? Click "Get Hint" to receive progressive guidance.

## Solution Approach

<details>
<summary>Click to reveal solution approach (spoiler!)</summary>

To fix noisy neighbor issues:

1. **Enable search slowlog and throttling**:
   - Configure per-tenant search rate limits
   - Set slowlog thresholds to identify heavy queries

2. **Enable indexing throttling**:
   - Limit indexing rate per tenant
   - Configure bulk queue sizes

3. **Shard allocation awareness**:
   - Label nodes by zone/rack
   - Configure allocation awareness attributes
   - Spread tenant shards across nodes

4. **Consider dedicated node groups per tenant tier** (for strict isolation)

</details>

---

**Estimated Time**: 75 minutes
**Difficulty**: Advanced
"""
