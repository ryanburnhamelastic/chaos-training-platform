"""Exercise 5: The Unpredictable Performance (Noisy Neighbor)

Three tenants share a cluster. Tenant-a has no resource controls and floods write
thread pools with 14 parallel workers. Tenant-b and tenant-c, each using only 1 worker,
experience intermittent search slowdowns and indexing delays that appear random.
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


class Exercise05NoisyNeighbor:
    """Exercise 5: The Unpredictable Performance (Noisy Neighbor)."""

    ID = "ex05_noisy_neighbor"
    TITLE = "The Unpredictable Performance"
    DIFFICULTY = "advanced"
    ESTIMATED_DURATION_MINUTES = 75

    # 3 nodes, 1 per AZ, 8 GB each — realistic shared-cluster configuration.
    CLUSTER_CONFIG = DeploymentConfig(
        name="chaos-ex05-noisy-neighbor",
        version="9.3.2",
        region="aws-us-east-2",
        hot_tier_size_mb=8192,   # 8 GB per node
        hot_tier_nodes=3,
        zone_count=3,
    )

    # Tenant index names — tenant-a is the noisy neighbor.
    TENANT_A_INDEX = "logs-tenant-a"
    TENANT_B_INDEX = "logs-tenant-b"
    TENANT_C_INDEX = "logs-tenant-c"

    # INDEX_NAME points to the noisy tenant for continuous writer compatibility.
    INDEX_NAME = "logs-tenant-a"

    INDEX_SETTINGS_A = {
        "number_of_shards": 3,
        "number_of_replicas": 1,
        "refresh_interval": "5s",
    }

    # Tenant-b and tenant-c are smaller, lower-priority tenants.
    INDEX_SETTINGS_BC = {
        "number_of_shards": 1,
        "number_of_replicas": 1,
        "refresh_interval": "5s",
    }

    INDEX_MAPPINGS = {
        "properties": {
            "@timestamp": {"type": "date"},
            "tenant_id": {"type": "keyword"},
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
        }
    }

    # Tenant-a floods with 14 workers; tenant-b and tenant-c use 1 worker each.
    # The imbalance IS the chaos — 14:1:1 worker ratio overwhelms thread pools.
    DATA_COUNT = 5_000_000        # total docs across all tenants
    DATA_WORKERS = 16             # 14 for tenant-a, 1 each for b and c
    CONTINUOUS_WRITE_RATE = 5000  # docs/sec sustained — all targeting tenant-a
    CONTINUOUS_WRITE_WORKERS = 12 # parallel workers for continuous load on tenant-a

    @classmethod
    def get_cluster_config(cls) -> DeploymentConfig:
        return cls.CLUSTER_CONFIG

    @classmethod
    async def setup(cls, es_client: Elasticsearch) -> Dict[str, Any]:
        """Create three tenant indices, then flood tenant-a from 14 parallel
        workers while tenant-b and tenant-c each use only 1 worker.
        The write thread pool saturation from tenant-a is what degrades
        tenant-b and tenant-c search performance."""
        logger.info("setup_exercise_05")

        generator = ChaosDataGenerator(es_client)

        # Step 1: Create tenant indices — A with 3 shards, B and C with 1 shard each.
        for index_name, settings in [
            (cls.TENANT_A_INDEX, cls.INDEX_SETTINGS_A),
            (cls.TENANT_B_INDEX, cls.INDEX_SETTINGS_BC),
            (cls.TENANT_C_INDEX, cls.INDEX_SETTINGS_BC),
        ]:
            logger.info("creating_tenant_index", index=index_name)
            success = generator.create_index_with_settings(
                index=index_name,
                settings=settings,
                mappings=cls.INDEX_MAPPINGS,
            )
            if not success:
                return {"status": "failed", "error": f"Failed to create index {index_name}"}

        # Step 2: Load baseline data for all three tenants so they each have
        # meaningful doc counts before the imbalanced flood begins.
        logger.info("loading_baseline_data_all_tenants")
        baseline_results = await asyncio.gather(
            *[
                generator.generate_logs(
                    index=cls.TENANT_A_INDEX,
                    count=50_000,
                    show_progress=False,
                )
                for _ in range(2)
            ],
            generator.generate_logs(
                index=cls.TENANT_B_INDEX,
                count=50_000,
                show_progress=False,
            ),
            generator.generate_logs(
                index=cls.TENANT_C_INDEX,
                count=50_000,
                show_progress=False,
            ),
        )
        baseline_indexed = sum(baseline_results)
        logger.info("baseline_data_loaded", total=baseline_indexed)

        # Step 3: Flood tenant-a from 14 parallel workers simultaneously with
        # 1 worker each for tenant-b and tenant-c.
        # The 14:1:1 ratio saturates write thread pools; tenant-b/c searches
        # queue behind tenant-a bulk requests.
        a_per_worker = (cls.DATA_COUNT - 100_000) // 14
        logger.info(
            "flooding_tenant_a",
            workers=14,
            per_worker=a_per_worker,
            tenant_b_workers=1,
            tenant_c_workers=1,
        )
        flood_results = await asyncio.gather(
            *[
                generator.generate_logs(
                    index=cls.TENANT_A_INDEX,
                    count=a_per_worker,
                    show_progress=False,
                )
                for _ in range(14)
            ],
            generator.generate_logs(
                index=cls.TENANT_B_INDEX,
                count=100_000,
                show_progress=False,
            ),
            generator.generate_logs(
                index=cls.TENANT_C_INDEX,
                count=100_000,
                show_progress=False,
            ),
        )
        flood_indexed = sum(r for r in flood_results if isinstance(r, int))

        total_indexed = baseline_indexed + flood_indexed

        # Step 4: Capture thread pool state to show saturation to the student.
        try:
            thread_pool = es_client.cat.thread_pool(
                thread_pool_patterns="write,search",
                format="json",
                h="node_name,name,active,queue,rejected,completed",
            )
            logger.info("thread_pool_state_at_setup_end", pools=thread_pool[:6])
        except Exception as e:
            logger.error("failed_to_get_thread_pool", error=str(e))

        logger.info("exercise_05_setup_complete", total_indexed=total_indexed)

        return {
            "status": "ready",
            "total_indexed": total_indexed,
            "tenant_a_index": cls.TENANT_A_INDEX,
            "tenant_b_index": cls.TENANT_B_INDEX,
            "tenant_c_index": cls.TENANT_C_INDEX,
            "tenants": 3,
        }

    @classmethod
    async def validate(cls, es_client: Elasticsearch) -> ValidationResult:
        """
        Validate the fix.

        Checks:
        1. tenant-a has index.routing.allocation.total_shards_per_node set (<= 2)
           — limits how much of the cluster tenant-a can occupy
        2. tenant-b and tenant-c have higher index.priority than tenant-a
           — ensures their shards are recovered first after a restart
        3. Cluster health is green
        4. Shard distribution across nodes is reasonable (<= 200 shards per node)
        """
        logger.info("validating_exercise_05")

        validator = ExerciseValidator(es_client)

        checks = [
            await validator.check_shard_allocation_per_index(
                index_name=cls.TENANT_A_INDEX, max_shards_per_node=2
            ),
            await validator.check_tenant_priority_configured(
                low_priority_index=cls.TENANT_A_INDEX,
                high_priority_index=cls.TENANT_B_INDEX,
            ),
            await validator.check_cluster_health(expected_status="green"),
            await validator.check_shard_count_per_node(max_shards=200),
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
        hints = [
            # Attempt 1
            "Start by observing how the shards are distributed and what the write thread "
            "pools look like under load:\n"
            "GET /_cat/shards/logs-tenant-*?v&h=index,shard,prirep,state,docs,store,node\n"
            "GET /_cat/thread_pool/write?v&h=node_name,active,queue,rejected",
            # Attempt 2
            "Look at the write thread pool more carefully. Notice that the `queue` column "
            "is non-zero — bulk requests from tenant-a are filling the 200-slot write queue, "
            "and tenant-b/c bulk and search requests queue behind them. "
            "Check how many shards each tenant has per node:\n"
            "GET /_cat/shards/logs-tenant-a?v&h=shard,prirep,node\n"
            "GET /_cat/shards/logs-tenant-b?v&h=shard,prirep,node\n"
            "Tenant-a's 3 primaries + 3 replicas = 6 shards spread across 3 nodes = "
            "2 shards per node. Tenant-b and tenant-c have 1 primary + 1 replica = "
            "2 shards total. The shard footprint is not the only problem — the write "
            "throughput imbalance is.",
            # Attempt 3
            "Two index-level settings address the noisy neighbor problem:\n"
            "1. `index.routing.allocation.total_shards_per_node` — limits how many shards "
            "of a given index can land on a single node. Set this to 1 or 2 on tenant-a "
            "to prevent it from monopolising any node.\n"
            "2. `index.priority` — controls the order in which indices are recovered after "
            "a restart. Give tenant-b and tenant-c higher priority (e.g., 100) than "
            "tenant-a (e.g., 10) so that paying customers recover first.\n"
            "Apply tenant-a limits:\n"
            "PUT /logs-tenant-a/_settings\n"
            "{ \"index\": { \"routing.allocation.total_shards_per_node\": 2, \"priority\": 10 } }",
            # Attempt 4
            "Set priority on all three tenants to make the hierarchy explicit:\n"
            "PUT /logs-tenant-b/_settings { \"index\": { \"priority\": 100 } }\n"
            "PUT /logs-tenant-c/_settings { \"index\": { \"priority\": 100 } }\n"
            "PUT /logs-tenant-a/_settings { \"index\": { \"priority\": 10 } }\n"
            "Then verify the settings took effect:\n"
            "GET /logs-tenant-*/_settings?filter_path=*.settings.index.priority,"
            "*.settings.index.routing.allocation.total_shards_per_node",
            # Attempt 5+
            "Solution:\n"
            "1. Limit tenant-a shard placement and set low priority:\n"
            "   PUT /logs-tenant-a/_settings\n"
            "   { \"index\": { \"routing.allocation.total_shards_per_node\": 2, \"priority\": 10 } }\n"
            "2. Give tenant-b and tenant-c high priority:\n"
            "   PUT /logs-tenant-b/_settings { \"index\": { \"priority\": 100 } }\n"
            "   PUT /logs-tenant-c/_settings { \"index\": { \"priority\": 100 } }\n"
            "3. Verify:\n"
            "   GET /logs-tenant-*/_settings?filter_path=*.settings.index.priority,"
            "*.settings.index.routing.allocation.total_shards_per_node\n"
            "4. Confirm cluster health:\n"
            "   GET /_cluster/health",
        ]
        idx = min(attempt - 1, len(hints) - 1)
        return hints[idx]

    @classmethod
    def get_instructions(cls) -> str:
        """Get exercise instructions in Markdown format."""
        return """
# Exercise 5: The Unpredictable Performance

## Scenario

Your company runs a managed Elasticsearch service for three internal teams:

| Tenant | Use Case | SLA |
|--------|----------|-----|
| tenant-a | Development / CI test logs | Best effort |
| tenant-b | Customer-facing search | 99.9% uptime, p99 < 200 ms |
| tenant-c | Compliance audit logs | 99.5% uptime, p99 < 500 ms |

All three tenants share the same 3-node cluster. For the past week the on-call rotation
for tenant-b has received nightly pages: search latency spikes to 5–10 seconds, alerts
fire, dashboards go blank, and then the problem disappears on its own after a few minutes.

The pattern seems random. Tenant-b's index looks fine — it has the correct shard count,
data is present, and spot-check searches return quickly when the on-call engineer looks.
But the monitoring dashboards consistently show the spikes correlate with periods of
heavy activity from tenant-a.

The cluster is always green. Disk utilisation is normal. There are no rejected requests
in the logs. But the write thread pool queue is regularly hitting 100+ during the spikes.

Your job is to identify the noisy neighbour, understand the resource contention mechanism,
and implement index-level controls so tenant-b and tenant-c are protected from tenant-a's
workload.

---

## Background: Thread Pool Saturation and Noisy Neighbours

### How Elasticsearch handles concurrent writes

Elasticsearch uses a fixed-size **write thread pool** to process all bulk and index
requests. The default configuration is:

```
Size:  number_of_processors (typically 4–8 per node)
Queue: 200 pending requests
```

All tenants sharing a cluster share this thread pool. If tenant-a sends 200 concurrent
bulk requests and fills the queue, the next bulk request from tenant-b or tenant-c
will be **immediately rejected** with a 429 error. No throttling, no backpressure —
just a rejection.

The queue depth is the key metric:

```
GET /_cat/thread_pool/write?v&h=node_name,active,queue,rejected,completed
```

When `queue` approaches 200, the cluster is saturated and latency for all write
operations — including small tenant-b writes that refresh data shown in dashboards —
will spike or fail.

### Why writes affect search performance

During a bulk indexing operation, Elasticsearch must:
1. Parse and validate the JSON documents
2. Route them to the correct shard (requires a cluster state read)
3. Write to the shard's translog
4. Buffer documents for the next Lucene segment refresh

Step 2 holds a read lock on the cluster state. Step 4 uses memory that competes with
the Lucene in-memory buffer used for search. When write throughput is high enough to
keep heap busy, the garbage collector runs more frequently. GC pauses stall both write
and search thread pools simultaneously. This is why tenant-b searches slow down during
tenant-a write spikes even though they are accessing different indices.

### What `total_shards_per_node` does

The index setting `index.routing.allocation.total_shards_per_node` limits how many
shards from a given index can be assigned to any single node. Setting this to `1` on
tenant-a forces its primaries and replicas to be spread across different nodes.

For a 3-node cluster with a 3-primary, 1-replica index:
- Without the setting: up to 2 shards (1 primary + 1 replica) per node is valid
- With `total_shards_per_node: 1`: each node holds exactly 1 shard

This does not directly limit write throughput, but it prevents a failure scenario where
all of tenant-a's write-heavy primaries land on the same node, concentrating write
pressure on one machine.

### What `index.priority` does

When a cluster restarts, Elasticsearch recovers indices in priority order —
highest `index.priority` value first. Setting tenant-b and tenant-c to
`priority: 100` and tenant-a to `priority: 10` ensures that the customer-facing
and compliance indices are available for reads and writes before the development
logs index finishes recovering.

This does not affect runtime write throughput or search latency during normal
operation, but it is a critical SLA control: after a node failure, the indices
that matter most come back online first.

### The longer-term fix: dedicated search thread pools and admission control

Index-level settings are partial mitigations. The production-grade solution for
multi-tenancy isolation in a shared cluster involves:

1. **Search thread pool allocation**: In Elasticsearch 8.x+, you can configure
   per-index search thread pools using task management features.

2. **Index-level rate limiting via Kibana alerting**: Monitor `thread_pool.write.queue`
   per index via the monitoring API and alert when any tenant exceeds a threshold.

3. **Dedicated node groups per tenant tier**: Give tenant-b and tenant-c their own
   data nodes with `index.routing.allocation.require._name` set to those nodes.
   Tenant-a's writes physically cannot reach those nodes.

4. **Elastic Cloud project-level quotas**: On Elastic Cloud, Project-level resource
   quotas provide billing-grade isolation. This is the recommended approach for
   production multi-tenancy.

---

## Investigation

### Step 1: Observe shard distribution across nodes

```
GET /_cat/shards/logs-tenant-*?v&h=index,shard,prirep,state,docs,store,node&s=index,shard
```

How many shards does each tenant have on each node? Is any tenant concentrated
disproportionately?

### Step 2: Check write thread pool saturation

```
GET /_cat/thread_pool/write?v&h=node_name,active,queue,rejected,completed
```

Expected output during tenant-a flood:

```
node_name   active  queue  rejected  completed
node-1           8    187         0    4823991
node-2           8    193         0    4812834
node-3           8    201         3    4798241
```

The `queue` column shows 187–201 out of a 200-slot queue. Tenant-b/c bulk requests
arriving now will be rejected (rejected counter > 0 on node-3). Searches that need
to refresh data will queue behind the backlog.

### Step 3: Check current index settings

```
GET /logs-tenant-*/_settings?filter_path=*.settings.index.number_of_shards,*.settings.index.priority,*.settings.index.routing.allocation.total_shards_per_node
```

Notice that `priority` is not set on any index — all three tenants have equal recovery
priority. Notice that `total_shards_per_node` is not set — tenant-a can place multiple
shards on the same node.

### Step 4: Measure doc counts to understand the imbalance

```
GET /_cat/indices/logs-tenant-*?v&h=index,docs.count,store.size,pri,rep&s=index
```

Expected output:

```
index          docs.count  store.size  pri  rep
logs-tenant-a   4850312      18.2gb     3    1
logs-tenant-b    250000       0.9gb     1    1
logs-tenant-c    250000       0.9gb     1    1
```

Tenant-a has 19× more documents and proportionally more write activity. Yet there
is no priority or placement difference from tenant-b and tenant-c's perspective.

### Step 5: Simulate a tenant-b search during tenant-a flood

During setup, tenant-a's flood is still active via continuous writers. Run a
tenant-b search and check the response time:

```
GET /logs-tenant-b/_search
{
  "size": 10,
  "query": { "match_all": {} },
  "sort": [{ "@timestamp": { "order": "desc" } }]
}
```

Note the `took` value. In a healthy cluster this returns in < 10 ms. Under write
saturation from tenant-a you may see 500 ms–2000 ms.

---

## The Fix

Apply two index-level settings to tenant-a: cap its shard placement with
`total_shards_per_node`, and lower its recovery priority. Raise the priority
of tenant-b and tenant-c so their shards recover first.

<details>
<summary>Hint: Limit tenant-a shard placement</summary>

```
PUT /logs-tenant-a/_settings
{
  "index": {
    "routing.allocation.total_shards_per_node": 2,
    "priority": 10
  }
}
```

Setting `total_shards_per_node: 2` means no single node will hold more than
2 shards from `logs-tenant-a`. With 3 primaries + 3 replicas = 6 shards and
3 nodes, this is the natural balanced placement anyway — but making it explicit
prevents a future shard rebalance from stacking multiple tenant-a shards on one node.

</details>

<details>
<summary>Hint: Raise tenant-b and tenant-c priority</summary>

```
PUT /logs-tenant-b/_settings
{
  "index": {
    "priority": 100
  }
}

PUT /logs-tenant-c/_settings
{
  "index": {
    "priority": 100
  }
}
```

Priority 100 >> 10 means tenant-b and tenant-c shards are recovered before
tenant-a shards after any node restart or failover.

</details>

<details>
<summary>Hint: Verify the settings</summary>

```
GET /logs-tenant-*/_settings?filter_path=*.settings.index.priority,*.settings.index.routing.allocation.total_shards_per_node
```

Expected output:

```json
{
  "logs-tenant-a": {
    "settings": {
      "index": {
        "routing.allocation.total_shards_per_node": "2",
        "priority": "10"
      }
    }
  },
  "logs-tenant-b": {
    "settings": {
      "index": {
        "priority": "100"
      }
    }
  },
  "logs-tenant-c": {
    "settings": {
      "index": {
        "priority": "100"
      }
    }
  }
}
```

</details>

<details>
<summary>Full solution</summary>

1. Apply shard placement limit and low priority to tenant-a:

```
PUT /logs-tenant-a/_settings
{
  "index": {
    "routing.allocation.total_shards_per_node": 2,
    "priority": 10
  }
}
```

2. Apply high priority to tenant-b and tenant-c:

```
PUT /logs-tenant-b/_settings
{
  "index": { "priority": 100 }
}

PUT /logs-tenant-c/_settings
{
  "index": { "priority": 100 }
}
```

3. Verify all settings:

```
GET /logs-tenant-*/_settings?filter_path=*.settings.index.priority,*.settings.index.routing.allocation.total_shards_per_node
```

4. Verify cluster health:

```
GET /_cluster/health
```

5. Verify shard counts per node are reasonable:

```
GET /_cat/nodes?v&h=name,shards,cpu,heap.percent
```

</details>

---

## Success Criteria

✅ `logs-tenant-a` has `index.routing.allocation.total_shards_per_node` set to <= 2
✅ `logs-tenant-b` (or `logs-tenant-c`) has a higher `index.priority` than `logs-tenant-a`
✅ Cluster health is GREEN
✅ No node has more than 200 active shards

## Key Takeaways

- **Thread pools are shared** — all tenants compete for the same write and search thread
  pools; one tenant flooding writes can queue-starve other tenants' operations
- **`index.priority` is a recovery dial** — it does not rate-limit writes, but it ensures
  SLA-critical indices recover first after failures
- **`total_shards_per_node` prevents concentration** — without it, shard rebalancing can
  stack multiple heavy-write shards from the same tenant on a single node
- **Admission control is the real fix** — index settings are partial mitigations; for
  strict isolation, tenants need dedicated node groups or dedicated clusters
- **Green cluster health is not enough** — a cluster can be green while thread pool queues
  are saturated; always check `_cat/thread_pool/write` when investigating write latency

---

**Estimated Time**: 75 minutes | **Difficulty**: Advanced
"""
