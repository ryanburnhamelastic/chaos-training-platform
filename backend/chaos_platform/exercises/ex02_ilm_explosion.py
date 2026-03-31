"""Exercise 2: The Growing Cluster State (ILM Explosion)

Learn to identify and fix index lifecycle management rollover issues by working with a
cluster that creates hundreds of tiny indices due to misconfigured ILM policies.
"""

from elasticsearch import Elasticsearch
from typing import Dict, Any
import structlog

from chaos_platform.core.cluster_manager import DeploymentConfig
from chaos_platform.core.data_generator import ChaosDataGenerator
from chaos_platform.core.validator import ExerciseValidator
from chaos_platform.models.exercise import ValidationResult

logger = structlog.get_logger()


class Exercise02ILMExplosion:
    """Exercise 2: The Growing Cluster State."""

    # Exercise metadata
    ID = "ex02_ilm_explosion"
    TITLE = "The Growing Cluster State"
    DIFFICULTY = "intermediate"
    ESTIMATED_DURATION_MINUTES = 45

    # Cluster configuration
    CLUSTER_CONFIG = DeploymentConfig(
        name="chaos-ex02-ilm-explosion",
        version="8.17.0",
        region="us-east-1",
        hot_tier_size_mb=4096,  # 4GB RAM per node
        hot_tier_nodes=2,
        zone_count=1,
    )

    # ILM policy (PROBLEMATIC: too frequent rollover)
    ILM_POLICY_NAME = "logs-policy"
    ILM_POLICY_PROBLEMATIC = {
        "policy": {
            "phases": {
                "hot": {
                    "actions": {
                        "rollover": {
                            "max_age": "6h"  # PROBLEM: No max_size or max_docs!
                        }
                    }
                }
            }
        }
    }

    # Index template
    INDEX_TEMPLATE_NAME = "logs-template"
    INDEX_PATTERN = "logs-app-*"

    INDEX_MAPPINGS = {
        "properties": {
            "@timestamp": {"type": "date"},
            "log.level": {"type": "keyword"},
            "message": {"type": "text"},
            "service.name": {"type": "keyword"},
            "host.name": {"type": "keyword"},
            "host.ip": {"type": "ip"},
            "trace.id": {"type": "keyword"},
            "event.duration": {"type": "long"},
        }
    }

    # Data generation parameters
    DATA_COUNT = 500_000  # 500K documents
    DATA_RATE = 2000  # docs per second

    @classmethod
    def get_cluster_config(cls) -> DeploymentConfig:
        """Get cluster configuration for this exercise."""
        return cls.CLUSTER_CONFIG

    @classmethod
    async def setup(cls, es_client: Elasticsearch) -> Dict[str, Any]:
        """
        Setup the exercise by creating ILM policy, index template, and loading data.

        This creates a problematic ILM policy that rolls over too frequently
        without size/doc limits, causing index explosion.

        Args:
            es_client: Elasticsearch client

        Returns:
            Setup status
        """
        logger.info("setup_exercise_02", policy=cls.ILM_POLICY_NAME)

        generator = ChaosDataGenerator(es_client)

        # Step 1: Create problematic ILM policy
        logger.info("creating_ilm_policy", policy=cls.ILM_POLICY_NAME)
        try:
            es_client.ilm.put_lifecycle(
                name=cls.ILM_POLICY_NAME,
                body=cls.ILM_POLICY_PROBLEMATIC
            )
            logger.info("ilm_policy_created")
        except Exception as e:
            logger.error("ilm_policy_creation_failed", error=str(e))
            return {
                "status": "failed",
                "error": f"Failed to create ILM policy: {str(e)}",
            }

        # Step 2: Create index template with ILM policy
        logger.info("creating_index_template", template=cls.INDEX_TEMPLATE_NAME)
        try:
            es_client.indices.put_index_template(
                name=cls.INDEX_TEMPLATE_NAME,
                body={
                    "index_patterns": [cls.INDEX_PATTERN],
                    "template": {
                        "settings": {
                            "number_of_shards": 2,
                            "number_of_replicas": 1,
                            "index.lifecycle.name": cls.ILM_POLICY_NAME,
                            "index.lifecycle.rollover_alias": "logs-app",
                        },
                        "mappings": cls.INDEX_MAPPINGS,
                    },
                }
            )
            logger.info("index_template_created")
        except Exception as e:
            logger.error("index_template_creation_failed", error=str(e))
            return {
                "status": "failed",
                "error": f"Failed to create index template: {str(e)}",
            }

        # Step 3: Create initial index
        initial_index = "logs-app-000001"
        logger.info("creating_initial_index", index=initial_index)
        try:
            es_client.indices.create(
                index=initial_index,
                body={
                    "aliases": {
                        "logs-app": {
                            "is_write_index": True
                        }
                    }
                }
            )
            logger.info("initial_index_created")
        except Exception as e:
            logger.error("initial_index_creation_failed", error=str(e))
            return {
                "status": "failed",
                "error": f"Failed to create initial index: {str(e)}",
            }

        # Step 4: Load data (will cause multiple rollovers)
        logger.info("loading_data", count=cls.DATA_COUNT)
        indexed = await generator.generate_logs(
            index="logs-app",  # Write to alias
            count=cls.DATA_COUNT,
            rate_per_second=cls.DATA_RATE,
            show_progress=True,
        )

        # Step 5: Get index count to show the explosion
        try:
            indices = es_client.cat.indices(index="logs-app-*", format="json")
            index_count = len(indices)
            logger.info("index_explosion_detected", index_count=index_count)
        except Exception as e:
            logger.error("failed_to_count_indices", error=str(e))
            index_count = 0

        logger.info(
            "exercise_02_setup_complete",
            indexed=indexed,
            index_count=index_count,
        )

        return {
            "status": "ready",
            "indexed_docs": indexed,
            "index_count": index_count,
            "ilm_policy": cls.ILM_POLICY_NAME,
        }

    @classmethod
    async def validate(cls, es_client: Elasticsearch) -> ValidationResult:
        """
        Validate student's solution.

        Checks:
        1. ILM policy has max_size condition
        2. ILM policy has max_docs condition
        3. Rollover age is reasonable (>= 1 day)
        4. Index count is controlled (not exploding)

        Args:
            es_client: Elasticsearch client

        Returns:
            Validation result
        """
        logger.info("validating_exercise_02", policy=cls.ILM_POLICY_NAME)

        validator = ExerciseValidator(es_client)

        # Run all checks
        checks = [
            await validator.check_ilm_has_size_condition(cls.ILM_POLICY_NAME),
            await validator.check_ilm_has_docs_condition(cls.ILM_POLICY_NAME),
            await validator.check_ilm_rollover_age(cls.ILM_POLICY_NAME, min_age_days=1),
            await validator.check_index_count_controlled(
                pattern="logs-app-*", max_indices=10
            ),
        ]

        result = validator.create_validation_result(checks)

        logger.info(
            "exercise_02_validation_complete",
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
            "Check how many indices you have: GET _cat/indices/logs-app-*?v",
            # Attempt 2
            "Look at your ILM policy: GET _ilm/policy/logs-policy",
            # Attempt 3
            "The rollover is happening too frequently. ILM policies should have max_size "
            "and max_docs conditions in addition to max_age.",
            # Attempt 4
            "Update the ILM policy to add max_size (e.g., 50gb) and max_docs (e.g., 10000000) "
            "to the rollover action. Also increase max_age to at least 1 day.",
            # Attempt 5+ (solution)
            "Solution:\n"
            "1. PUT _ilm/policy/logs-policy with rollover: "
            "{max_age: '7d', max_size: '50gb', max_docs: 10000000}\n"
            "2. Consider using data streams for better lifecycle management",
        ]

        idx = min(attempt - 1, len(hints) - 1)
        return hints[idx]

    @classmethod
    def get_instructions(cls) -> str:
        """Get exercise instructions in Markdown format."""
        return f"""
# Exercise 2: The Growing Cluster State

## Scenario

Your logging cluster is experiencing operational issues. The cluster state is growing rapidly,
and you're seeing hundreds of small indices. API operations are becoming slower, and the
master node is showing high CPU usage.

## What's Broken?

The ILM policy is configured to rollover indices too frequently without proper size
or document count limits. This causes index explosion - many tiny indices that
overwhelm the cluster state.

## Observable Symptoms

- Hundreds of small indices (each with few documents)
- Growing cluster state size
- Slow cluster operations (index creation, searches)
- Master node CPU high
- `GET _cat/indices` returns a very long list

## Your Mission

Fix the ILM policy to prevent index explosion while maintaining proper data lifecycle management.

## Debugging Steps

1. **Check index count**: `GET _cat/indices/logs-app-*?v&s=index`
2. **View ILM policy**: `GET _ilm/policy/logs-policy`
3. **Check rollover conditions**: Look at the `phases.hot.actions.rollover` settings
4. **Analyze index sizes**: Notice most indices are very small

## Learning Objectives

- Understand ILM rollover conditions and their impact
- Recognize index explosion anti-patterns
- Learn proper rollover configuration (age + size + docs)
- Understand data stream patterns for time-series data

## Success Criteria

✅ ILM policy has max_size condition (prevents tiny indices)
✅ ILM policy has max_docs condition (controls index size)
✅ Rollover age is >= 1 day (prevents too frequent rollovers)
✅ Index count is controlled (<10 indices for the dataset)

## Hints

Stuck? Click "Get Hint" to receive progressive guidance.

## Solution Approach

<details>
<summary>Click to reveal solution approach (spoiler!)</summary>

To fix ILM explosion:

1. Update the ILM policy with balanced rollover conditions:
   - max_age: "7d" (not too frequent)
   - max_size: "50gb" (prevent tiny indices)
   - max_docs: 10000000 (reasonable doc count per shard)

2. Optionally: Migrate to data streams for better lifecycle management

3. Clean up old tiny indices if needed

</details>

---

**Estimated Time**: 45 minutes
**Difficulty**: Intermediate
"""
