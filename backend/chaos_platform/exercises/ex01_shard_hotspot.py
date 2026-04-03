"""Exercise 1: Logging Cluster Shard Hotspot (Beginner)

A high-volume logging cluster with a single-shard index funneling all write
traffic through one zone while the other two sit idle.
"""

from elasticsearch import Elasticsearch
from typing import Dict, Any
import asyncio
import structlog

from chaos_platform.core.cluster_manager import DeploymentConfig
from chaos_platform.core.data_generator import ChaosDataGenerator
from chaos_platform.core.validator import ExerciseValidator
from chaos_platform.models.exercise import ValidationResult

logger = structlog.get_logger()


class Exercise01ShardHotspot:
    """Exercise 1: Logging Cluster Shard Hotspot."""

    ID = "ex01_shard_hotspot"
    TITLE = "The Overloaded Log Node"
    DIFFICULTY = "beginner"
    ESTIMATED_DURATION_MINUTES = 30

    # 3 nodes, 1 per AZ — lean cluster intentionally under-sharded.
    # 8 GB per node keeps cost low; the hotspot is painfully obvious
    # because ALL writes funnel through one 8 GB node.
    CLUSTER_CONFIG = DeploymentConfig(
        name="chaos-ex01-shard-hotspot",
        version="9.3.2",
        region="aws-us-east-2",
        hot_tier_size_mb=8192,   # 8 GB per node
        hot_tier_nodes=3,
        zone_count=3,
    )

    # ECS-compliant log index — PROBLEMATIC: single shard on a write-heavy workload
    INDEX_NAME = "logs-app"
    INDEX_SETTINGS = {
        "number_of_shards": 1,   # BOTTLENECK — all writes hit one node
        "number_of_replicas": 1,
        "refresh_interval": "5s",
    }

    INDEX_MAPPINGS = {
        "properties": {
            "@timestamp": {"type": "date"},
            "log": {
                "properties": {
                    "level": {"type": "keyword"},
                    "logger": {"type": "keyword"},
                }
            },
            "message": {"type": "text"},
            "service": {
                "properties": {
                    "name": {"type": "keyword"},
                }
            },
            "host": {
                "properties": {
                    "name": {"type": "keyword"},
                    "ip": {"type": "ip"},
                }
            },
            "trace": {
                "properties": {
                    "id": {"type": "keyword"},
                }
            },
            "event": {
                "properties": {
                    "duration": {"type": "long"},
                }
            },
        }
    }

    # Correct settings for 3 hot nodes with 1 replica:
    #   num_shards = hot_nodes / 2 → round up = 2, but 3 is the practical choice
    #   (3 primaries + 3 replicas = 6 shards across 3 nodes = 2 per node)
    #   total_shards_per_node = 2 (enforces clean placement)
    CORRECT_SHARDS = 3
    CORRECT_REPLICAS = 1

    # Flood the cluster from 16 parallel workers to make the hotspot unmistakable.
    # 16 × 1000-doc batches fire concurrently — the single primary node will
    # hit 100% CPU, write queue will back up, JVM GC will spike.
    DATA_COUNT = 5_000_000        # 5 million docs for initial flood
    DATA_WORKERS = 16             # parallel bulk-indexing goroutines
    CONTINUOUS_WRITE_RATE = 5000  # docs/sec sustained after setup (8 workers × 625/s each)
    CONTINUOUS_WRITE_WORKERS = 8  # parallel workers for continuous load

    @classmethod
    def get_cluster_config(cls) -> DeploymentConfig:
        return cls.CLUSTER_CONFIG

    @classmethod
    async def setup(cls, es_client: Elasticsearch) -> Dict[str, Any]:
        """Create a single-shard log index and load ECS log data."""
        logger.info("setup_exercise_01", index=cls.INDEX_NAME)

        generator = ChaosDataGenerator(es_client)

        logger.info("creating_problematic_index", shards=1)
        success = generator.create_index_with_settings(
            index=cls.INDEX_NAME,
            settings=cls.INDEX_SETTINGS,
            mappings=cls.INDEX_MAPPINGS,
        )

        if not success:
            return {"status": "failed", "error": "Failed to create index"}

        # Fire DATA_WORKERS parallel bulk indexers simultaneously.
        # All of them hammer the single primary shard — this is the point.
        per_worker = cls.DATA_COUNT // cls.DATA_WORKERS
        logger.info(
            "flooding_index",
            total=cls.DATA_COUNT,
            workers=cls.DATA_WORKERS,
            per_worker=per_worker,
        )
        results = await asyncio.gather(*[
            generator.generate_logs(
                index=cls.INDEX_NAME,
                count=per_worker,
                show_progress=False,
            )
            for _ in range(cls.DATA_WORKERS)
        ])
        indexed = sum(results)

        stats = generator.get_index_stats(cls.INDEX_NAME)

        logger.info("exercise_01_setup_complete", indexed=indexed, stats=stats)

        return {
            "status": "ready",
            "indexed_docs": indexed,
            "index_name": cls.INDEX_NAME,
            "stats": stats,
        }

    @classmethod
    async def validate(cls, es_client: Elasticsearch) -> ValidationResult:
        """
        Validate the fix.

        Checks:
        1. logs-app (or logs-app-v2) has 3-9 primary shards (multiple of 3)
        2. Shards are distributed evenly across all 3 nodes
        3. Node utilization is balanced across zones
        4. Cluster health is green
        """
        logger.info("validating_exercise_01", index=cls.INDEX_NAME)

        validator = ExerciseValidator(es_client)

        # hot_nodes / 2 = 3 primary shards with 1 replica (Elastic shard strategy spec)
        checks = [
            await validator.check_shard_count(
                index=cls.INDEX_NAME, min_shards=3, max_shards=6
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
        hints = [
            # Attempt 1
            "Start by looking at where the shards actually live: "
            "GET /_cat/shards/logs-app?v&h=index,shard,prirep,state,docs,store,node",
            # Attempt 2
            "The index has 1 primary shard — all writes go to one node. "
            "Check write pressure: GET /_cat/thread_pool/write?v&h=node_name,active,queue,rejected. "
            "Also check settings: GET /logs-app/_settings",
            # Attempt 3
            "Shard count is immutable after index creation. "
            "For 6 hot nodes, the formula is: num_shards = hot_nodes / 2 = 3 primaries with 1 replica. "
            "Also set total_shards_per_node: 1 to enforce one shard per node on the write index.",
            # Attempt 4
            "Create logs-app-v2 with number_of_shards: 3, number_of_replicas: 1, "
            "and routing.allocation.total_shards_per_node: 1. "
            "Then POST /_reindex from logs-app to logs-app-v2.",
            # Attempt 5+
            "Solution:\n"
            "1. PUT /logs-app-v2 with number_of_shards: 3, number_of_replicas: 1, "
            "index.routing.allocation.total_shards_per_node: 1\n"
            "2. POST /_reindex { \"source\": {\"index\": \"logs-app\"}, \"dest\": {\"index\": \"logs-app-v2\"} }\n"
            "3. Verify: GET /_cat/shards/logs-app-v2?v — each node holds exactly 1 shard\n"
            "4. POST /_aliases to swap the logs alias to logs-app-v2",
        ]
        idx = min(attempt - 1, len(hints) - 1)
        return hints[idx]

    @classmethod
    def get_instructions(cls) -> str:
        """Get exercise instructions in Markdown format."""
        return """
# Exercise 1: The Overloaded Log Node

## Scenario

Your team runs a centralised logging cluster ingesting application logs from 15 microservices. The cluster has **6 hot nodes across 3 availability zones** — 2 nodes per zone, each with 60 GB RAM.

The on-call team keeps getting paged: **ingest lag on the logging pipeline**. Logs are backing up, dashboards go stale, and alerts fire late. The cluster is green, all 6 nodes are up.

But one node in Zone A is saturated — CPU pinned, write queue backing up, JVM heap at 85%. The other 5 nodes are nearly idle.

Your job is to diagnose why all write traffic is concentrating on one node and fix it with the correct shard strategy.

---

## Background: Shard strategy for logging workloads

Logging is **write-dominant**. Replicas absorb read traffic but **writes always go to the primary shard only**. With one primary shard, every log line from every service flows through exactly one node regardless of how large the cluster is.

Elastic's shard strategy for a 6-hot-node active write index:

```
num_shards          = hot_nodes / 2   →  6 / 2 = 3 primary shards
number_of_replicas  = 1
total_shards_per_node = 1             (enforces exactly 1 shard per node)
```

With 3 primaries + 3 replicas = 6 total shards across 6 nodes, and `total_shards_per_node: 1`, each node holds exactly one shard. Writes distribute across the 3 primary-holding nodes. The remaining 3 nodes each hold one replica, available for reads and promotion on failure.

**Why not primaries = nodes?** With 1 replica that would be 12 total shards across 6 nodes — 2 per node. That doubles the shard overhead without improving write throughput beyond what 3 primaries already provides. More shards means more coordination overhead, more small segments, and slower force-merges. The `total_shards_per_node` constraint is the correct way to enforce placement, not by inflating primary count.

The [Rally logging track](https://github.com/elastic/rally-tracks/tree/master/logging) benchmarks this workload pattern. Running it against a 1-shard vs 3-shard index on this cluster makes the difference immediately visible.

---

## Investigation

### Step 1: Check node load distribution

```
GET /_cat/nodes?v&h=name,node.role,cpu,load_1m,heap.percent,disk.used_percent
```

One node should stand out significantly from the others.

### Step 2: Find where the primary shard lives

```
GET /_cat/shards/logs-app?v&h=index,shard,prirep,state,docs,store,node
```

How many primary shards does `logs-app` have? Which node hosts it?

### Step 3: Check the index settings

```
GET /logs-app/_settings
```

Look at `number_of_shards`. Is `total_shards_per_node` set?

### Step 4: Check write thread pool pressure

```
GET /_cat/thread_pool/write?v&h=node_name,active,queue,rejected,completed
```

One node will show a backed-up queue. The other five show zero. This is the signature of primary shard concentration.

### Step 5: Confirm shard count cannot be changed live

```
PUT /logs-app/_settings
{
  "index": {
    "number_of_shards": 3
  }
}
```

Note the error. Shard count is set at index creation and cannot be changed. The only fix is reindex into a correctly-configured index.

---

## The Fix

Create a replacement index with the correct shard strategy — **3 primaries, 1 replica, `total_shards_per_node: 1`** — then migrate the data using `_reindex`.

<details>
<summary>Hint: Create the replacement index</summary>

```
PUT /logs-app-v2
{
  "settings": {
    "number_of_shards": 3,
    "number_of_replicas": 1,
    "refresh_interval": "5s",
    "routing.allocation.total_shards_per_node": 1
  },
  "mappings": {
    "properties": {
      "@timestamp": { "type": "date" },
      "log": {
        "properties": {
          "level":  { "type": "keyword" },
          "logger": { "type": "keyword" }
        }
      },
      "message": { "type": "text" },
      "service": {
        "properties": {
          "name": { "type": "keyword" }
        }
      },
      "host": {
        "properties": {
          "name": { "type": "keyword" },
          "ip":   { "type": "ip" }
        }
      },
      "trace": {
        "properties": {
          "id": { "type": "keyword" }
        }
      },
      "event": {
        "properties": {
          "duration": { "type": "long" }
        }
      }
    }
  }
}
```

Note: remove `total_shards_per_node` in the ILM warm phase to avoid conflicts with shrink actions.

</details>

<details>
<summary>Hint: Reindex the data</summary>

```
POST /_reindex
{
  "source": { "index": "logs-app" },
  "dest":   { "index": "logs-app-v2" }
}
```

Monitor while it runs:

```
GET /_tasks?detailed=true&actions=*reindex
```

</details>

<details>
<summary>Hint: Verify the fix</summary>

```
GET /_cat/shards/logs-app-v2?v&h=index,shard,prirep,state,docs,store,node
```

Each of the 6 nodes should hold exactly 1 shard (either a primary or replica). Write thread pool queues should now be spread across the 3 primary-holding nodes.

```
GET /_cat/thread_pool/write?v&h=node_name,active,queue,rejected,completed
```

</details>

<details>
<summary>Full solution</summary>

1. Create `logs-app-v2` with 3 primaries, 1 replica, `total_shards_per_node: 1`
2. Reindex: `POST /_reindex` from `logs-app` → `logs-app-v2`
3. Swap the alias:

```
POST /_aliases
{
  "actions": [
    { "remove": { "index": "logs-app",    "alias": "logs" } },
    { "add":    { "index": "logs-app-v2", "alias": "logs" } }
  ]
}
```

4. Delete the original: `DELETE /logs-app`

</details>

---

## Success Criteria

✅ `logs-app` (or `logs-app-v2`) has 3–6 primary shards
✅ Shards are evenly distributed across all 6 nodes (max 30% deviation)
✅ Node utilization is balanced across zones (max 50% deviation)
✅ Cluster health is GREEN

## Key Takeaways

- **Writes go to primaries only** — replicas absorb reads, not writes
- **num_shards = hot_nodes / 2** — for maximum write throughput with 1 replica
- **total_shards_per_node: 1** — enforces clean placement on active write indices; remove in ILM warm phase
- **More primaries ≠ more throughput** — throughput gains only materialise when shards use additional hardware; inflating shard count adds overhead without benefit
- **Shard count is immutable** — plan it correctly at index creation; `_reindex` is the only fix

---

**Estimated Time**: 30 minutes | **Difficulty**: Beginner
"""
