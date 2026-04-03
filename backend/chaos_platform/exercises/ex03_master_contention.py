"""Exercise 3: The Overworked Master (Master Node Contention)

All 3 nodes carry every role. Heavy indexing combined with rapid index creation and
deletion generates continuous cluster state churn. The master is overwhelmed with
pending tasks, and every operation — from a simple search to index creation — slows
to a crawl.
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


class Exercise03MasterContention:
    """Exercise 3: The Overworked Master (Master Node Contention)."""

    ID = "ex03_master_contention"
    TITLE = "The Overworked Coordinator"
    DIFFICULTY = "advanced"
    ESTIMATED_DURATION_MINUTES = 60

    # 3 nodes, 1 per AZ — all carry master+data+ingest roles (the broken state).
    # 8 GB per node is realistic; the problem is role mixing, not small memory.
    CLUSTER_CONFIG = DeploymentConfig(
        name="chaos-ex03-master-contention",
        version="9.3.2",
        region="aws-us-east-2",
        hot_tier_size_mb=8192,   # 8 GB per node
        hot_tier_nodes=3,
        zone_count=3,
    )

    # Primary write target — a log index under constant heavy indexing pressure.
    INDEX_NAME = "logs-app"
    INDEX_SETTINGS = {
        "number_of_shards": 3,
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

    # 16 parallel workers hammer INDEX_NAME while a separate coroutine creates
    # and deletes small indices every few seconds to simulate cluster state churn.
    DATA_COUNT = 5_000_000        # 5 million docs for initial flood
    DATA_WORKERS = 16             # parallel bulk-indexing workers
    CONTINUOUS_WRITE_RATE = 4000  # docs/sec sustained after setup
    CONTINUOUS_WRITE_WORKERS = 8  # parallel workers for continuous load

    # How many ephemeral indices to create during setup to seed the churn.
    CHURN_INDEX_COUNT = 30

    @classmethod
    def get_cluster_config(cls) -> DeploymentConfig:
        return cls.CLUSTER_CONFIG

    @classmethod
    async def setup(cls, es_client: Elasticsearch) -> Dict[str, Any]:
        """Create the primary log index, flood it from 16 parallel workers,
        and concurrently generate index-creation/deletion churn to overwhelm
        the master's task queue."""
        logger.info("setup_exercise_03", index=cls.INDEX_NAME)

        generator = ChaosDataGenerator(es_client)

        # Step 1: Create the primary write index.
        logger.info("creating_primary_index", index=cls.INDEX_NAME)
        success = generator.create_index_with_settings(
            index=cls.INDEX_NAME,
            settings=cls.INDEX_SETTINGS,
            mappings=cls.INDEX_MAPPINGS,
        )
        if not success:
            return {"status": "failed", "error": "Failed to create index"}

        # Step 2: Create index churn synchronously before the data flood so
        # the master is already processing state updates when writes start.
        logger.info("seeding_index_churn", count=cls.CHURN_INDEX_COUNT)
        for i in range(cls.CHURN_INDEX_COUNT):
            temp_index = f"temp-churn-{i:04d}"
            try:
                es_client.indices.create(
                    index=temp_index,
                    body={
                        "settings": {
                            "number_of_shards": 1,
                            "number_of_replicas": 0,
                        }
                    },
                )
            except Exception as e:
                logger.warning("churn_index_create_failed", index=temp_index, error=str(e))

        # Step 3: Fire DATA_WORKERS parallel bulk indexers AND a background churn
        # coroutine simultaneously. The data flood saturates write thread pools;
        # the churn coroutine adds continuous cluster state updates on top.
        per_worker = cls.DATA_COUNT // cls.DATA_WORKERS
        logger.info(
            "flooding_index_with_churn",
            total=cls.DATA_COUNT,
            workers=cls.DATA_WORKERS,
            per_worker=per_worker,
        )

        async def _index_churn():
            """Create and delete small indices every few seconds during the flood."""
            churn_wave = 0
            while churn_wave < 20:
                wave_index = f"temp-wave-{churn_wave:04d}"
                try:
                    es_client.indices.create(
                        index=wave_index,
                        body={"settings": {"number_of_shards": 1, "number_of_replicas": 0}},
                    )
                    await asyncio.sleep(3)
                    es_client.indices.delete(index=wave_index, ignore_unavailable=True)
                except Exception as e:
                    logger.warning("wave_churn_failed", wave=churn_wave, error=str(e))
                churn_wave += 1
                await asyncio.sleep(2)

        results = await asyncio.gather(
            _index_churn(),
            *[
                generator.generate_logs(
                    index=cls.INDEX_NAME,
                    count=per_worker,
                    show_progress=False,
                )
                for _ in range(cls.DATA_WORKERS)
            ],
        )
        # First result is None (from _index_churn), remainder are doc counts.
        indexed = sum(r for r in results[1:] if isinstance(r, int))

        # Step 4: Capture cluster state snapshot to expose the problem.
        try:
            pending = es_client.cluster.pending_tasks()
            task_count = len(pending.get("tasks", []))
            logger.info("pending_tasks_at_setup_end", count=task_count)
        except Exception as e:
            logger.error("failed_to_get_pending_tasks", error=str(e))
            task_count = 0

        stats = generator.get_index_stats(cls.INDEX_NAME)

        logger.info(
            "exercise_03_setup_complete",
            indexed=indexed,
            pending_tasks=task_count,
            stats=stats,
        )

        return {
            "status": "ready",
            "indexed_docs": indexed,
            "pending_tasks": task_count,
            "index_name": cls.INDEX_NAME,
            "stats": stats,
        }

    @classmethod
    async def validate(cls, es_client: Elasticsearch) -> ValidationResult:
        """
        Validate the fix.

        Checks:
        1. Pending task count is <= 5 (master not overwhelmed)
        2. No node carries an excessive shard count (max 200 shards per node)
        3. Cluster health is green
        """
        logger.info("validating_exercise_03")

        validator = ExerciseValidator(es_client)

        checks = [
            await validator.check_pending_tasks(max_tasks=5),
            await validator.check_shard_count_per_node(max_shards=200),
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
        hints = [
            # Attempt 1
            "Start by observing node roles and current master task backlog:\n"
            "GET /_cat/nodes?v&h=name,node.role,master,cpu,load_1m,heap.percent\n"
            "GET /_cluster/pending_tasks",
            # Attempt 2
            "Every node shows role 'mdi' — master, data, and ingest all on the same JVM. "
            "Check how many pending tasks the master is juggling:\n"
            "GET /_cluster/pending_tasks\n"
            "Also look at how many temp-churn-* and temp-wave-* indices are alive:\n"
            "GET /_cat/indices/temp-*?v",
            # Attempt 3
            "The master is being asked to process cluster state updates (index creation, "
            "deletion, alias changes) while simultaneously serving as a data node under "
            "heavy indexing pressure. Two fixes work in combination:\n"
            "1. Delete the ephemeral churn indices to drain the task queue.\n"
            "2. Set cluster.max_shards_per_node to cap future shard growth:\n"
            "   PUT /_cluster/settings {\"persistent\": {\"cluster.max_shards_per_node\": 200}}",
            # Attempt 4
            "To stop the churn and let pending tasks drain:\n"
            "DELETE /temp-churn-*\n"
            "DELETE /temp-wave-*\n"
            "Then verify tasks drain:\n"
            "GET /_cluster/pending_tasks\n"
            "For a long-term fix, enable an ILM policy on logs-app to manage shard lifecycle, "
            "and consider whether dedicated master nodes should be enabled (cluster size >= 6 "
            "data nodes is Elastic's threshold for dedicated masters).",
            # Attempt 5+
            "Solution:\n"
            "1. Delete the churn indices:\n"
            "   DELETE /temp-churn-*\n"
            "   DELETE /temp-wave-*\n"
            "2. Set shard ceiling:\n"
            "   PUT /_cluster/settings\n"
            "   { \"persistent\": { \"cluster.max_shards_per_node\": 200 } }\n"
            "3. Verify pending tasks drop to near-zero:\n"
            "   GET /_cluster/pending_tasks\n"
            "4. Confirm cluster health:\n"
            "   GET /_cluster/health\n"
            "5. Optional — add ILM to logs-app so old shards age off:\n"
            "   PUT /_ilm/policy/logs-policy {\"policy\":{\"phases\":{\"hot\":"
            "{\"actions\":{\"rollover\":{\"max_age\":\"1d\",\"max_size\":\"50gb\"}}}}}}",
        ]
        idx = min(attempt - 1, len(hints) - 1)
        return hints[idx]

    @classmethod
    def get_instructions(cls) -> str:
        """Get exercise instructions in Markdown format."""
        return """
# Exercise 3: The Overworked Coordinator

## Scenario

Your production logging cluster has three nodes — one per availability zone — all running
version 9.3.2. Every node carries all roles: master, data, ingest, and transform. The
cluster ingests logs from 40 microservices around the clock.

Over the past week, the on-call rotation has been paged multiple times. The symptoms are
inconsistent:

- Sometimes `GET /_cluster/health` takes 30 seconds to respond
- Index creation occasionally times out entirely
- Kibana shows "no data" for recent time windows
- `GET /_cat/nodes?v` always shows CPU above 80% on all three nodes
- The cluster is always green — no node failures, no unassigned shards

The team has already ruled out disk pressure and network issues. Something is consuming
master resources and causing a task backlog.

---

## Background: The Mixed-Role Problem

Elasticsearch nodes can hold multiple roles simultaneously. In small clusters it is tempting
to give every node all roles — it simplifies operations and avoids having "idle" nodes.
But the master role is fundamentally different from the data role, and mixing them under
heavy load creates a resource contention problem.

### What the master node does

The master is responsible for the **cluster state** — a single authoritative document
that records every index, every shard assignment, every mapping, every alias, and every
cluster setting. Every cluster state change must:

1. Be proposed by the master
2. Be validated and committed via a raft-like consensus protocol
3. Be serialised, compressed, and broadcast to all nodes
4. Be acknowledged by a quorum

This is CPU-intensive serialisation and network work. Under normal conditions it is fast
because cluster state changes are infrequent. Under heavy index churn (create/delete cycles)
the master is processing dozens of state updates per minute — each requiring full
serialisation and broadcast.

### What happens when master shares a JVM with data

A data node under heavy indexing pressure:
- Uses high CPU for segment merging, compression, and Lucene writes
- Allocates large Java objects in the bulk thread pool
- Triggers frequent JVM garbage collection pauses

When the master role lives in that same JVM, GC pauses stall the consensus protocol.
The raft heartbeat misses its deadline. The cluster detects a master "timeout" and
potentially re-elects — causing a brief period where no master is available, which
queues **all** cluster state operations behind the election.

Even without re-election, the shared CPU means the master thread pool competes with
the bulk indexing thread pool for CPU time slices. The cluster state update queue
(visible as pending tasks) grows faster than it drains.

### The index churn multiplier

Creating and deleting indices is especially expensive because each operation requires:
- A new cluster state version (create) or a tombstone entry (delete)
- A new ILM state machine entry
- Shard allocation decisions from the master
- Node acknowledgement of the new state

If you are creating and deleting 10 indices per minute — for example, as part of a
misconfigured test framework or a rapidly cycling ILM policy — the master is constantly
processing state updates even when no user data is being written.

---

## Investigation

### Step 1: Inspect node roles

```
GET /_cat/nodes?v&h=name,node.role,master,cpu,load_1m,heap.percent,shards
```

Expected output (the broken state):

```
name     node.role   master  cpu  load_1m  heap.percent  shards
node-1   himrst      *       89    2.45        71           312
node-2   himrst      -       87    2.41        68           310
node-3   himrst      -       91    2.52        73           315
```

All three nodes show `himrst` — hot, ingest, master, remote cluster client, search,
transform. The elected master (`*`) is running at 89% CPU while also carrying 312 shards
worth of indexing load.

### Step 2: Check the pending task queue

```
GET /_cluster/pending_tasks
```

Expected output (the broken state):

```json
{
  "tasks": [
    { "insert_order": 1042, "priority": "URGENT", "source": "create-index [temp-churn-0012]", "time_in_queue_millis": 4521 },
    { "insert_order": 1043, "priority": "URGENT", "source": "delete-index [temp-wave-0009]",  "time_in_queue_millis": 3210 },
    { "insert_order": 1044, "priority": "HIGH",   "source": "put-mapping [logs-app]",          "time_in_queue_millis": 2880 },
    { "insert_order": 1045, "priority": "HIGH",   "source": "create-index [temp-churn-0013]", "time_in_queue_millis": 1450 }
  ]
}
```

Multiple pending tasks in queue, all with multi-second wait times. Under normal
conditions this list should be empty or have at most 1–2 items.

### Step 3: Count the ephemeral churn indices

```
GET /_cat/indices/temp-*?v&s=index&h=index,health,pri,rep,docs.count
```

These are transient indices created during setup to simulate developer tooling or a
misconfigured CI pipeline that creates and destroys test indices constantly. Each
create/delete cycle adds two cluster state updates to the master queue.

### Step 4: Measure the actual shard load per node

```
GET /_cat/nodes?v&h=name,shards,heap.percent,cpu
```

Then check what the cluster considers the safe ceiling:

```
GET /_cluster/settings?include_defaults=true&filter_path=*.cluster.max_shards_per_node
```

### Step 5: Watch the master election counter

```
GET /_nodes/stats/discovery?filter_path=nodes.*.discovery.cluster_state_queue,nodes.*.discovery.published_cluster_states
```

A healthy cluster shows low queue depths and infrequent state publications. A stressed
master shows high `committed` counts and non-zero `incompatible_diff` or `full` values,
indicating the master cannot publish compressed diffs and must send full state broadcasts.

### Step 6: Check thread pool saturation

```
GET /_cat/thread_pool/write,management?v&h=node_name,name,active,queue,rejected,completed
```

Look for a backed-up `management` thread pool — that is the master's task execution
pool. If `queue` is non-zero on the master node, state updates are waiting behind
each other.

---

## The Fix

Two complementary actions drain the backlog and prevent recurrence:

1. **Delete the churn indices** — removes the source of continuous state updates
2. **Set `cluster.max_shards_per_node`** — adds a circuit breaker to prevent future
   shard explosion from misconfigured ILM or runaway index creation

<details>
<summary>Hint: Delete the churn indices</summary>

```
DELETE /temp-churn-*
DELETE /temp-wave-*
```

Then immediately watch pending tasks drain:

```
GET /_cluster/pending_tasks
```

Within 10–30 seconds the queue should go to zero and master CPU should drop noticeably.

</details>

<details>
<summary>Hint: Set a shard ceiling</summary>

```
PUT /_cluster/settings
{
  "persistent": {
    "cluster.max_shards_per_node": 200
  }
}
```

This setting prevents any single node from exceeding 200 active shards. Attempts to
create an index that would push a node over the limit will fail with a `429 Too Many
Requests` error, making the problem immediately visible rather than silently degrading
performance.

With 3 nodes the total cluster shard ceiling is 600. For 3 primaries + 3 replicas on
`logs-app` that is 6 shards — well within budget. The ceiling gives headroom for
additional indices while preventing unbounded growth.

</details>

<details>
<summary>Hint: Add ILM to manage shard lifecycle</summary>

```
PUT /_ilm/policy/logs-policy
{
  "policy": {
    "phases": {
      "hot": {
        "actions": {
          "rollover": {
            "max_age": "1d",
            "max_size": "50gb",
            "max_docs": 200000000
          }
        }
      },
      "delete": {
        "min_age": "30d",
        "actions": {
          "delete": {}
        }
      }
    }
  }
}
```

Attach this policy to `logs-app`:

```
PUT /logs-app/_settings
{
  "index.lifecycle.name": "logs-policy"
}
```

</details>

<details>
<summary>Full solution</summary>

1. Delete all churn indices:

```
DELETE /temp-churn-*
DELETE /temp-wave-*
```

2. Set shard ceiling to prevent recurrence:

```
PUT /_cluster/settings
{
  "persistent": {
    "cluster.max_shards_per_node": 200
  }
}
```

3. Verify pending tasks have cleared:

```
GET /_cluster/pending_tasks
```

Expected: `{ "tasks": [] }` or at most 1–2 items.

4. Verify shard counts are reasonable:

```
GET /_cat/nodes?v&h=name,shards,cpu,heap.percent
```

5. Confirm cluster health:

```
GET /_cluster/health
```

Expected: `"status": "green"`, `"unassigned_shards": 0`.

6. Optional — add ILM to logs-app for long-term shard lifecycle management.

</details>

---

## Success Criteria

✅ Pending cluster task count is <= 5 (master task queue is clear)
✅ No single node has more than 200 active shards
✅ Cluster health is GREEN

## Key Takeaways

- **Mixed roles are fine until they are not** — a 3-node all-roles cluster works well
  under low load; under heavy combined indexing + cluster state churn the master role
  starves of CPU time slices
- **Index churn is the multiplier** — each create/delete cycle adds two cluster state
  updates; 10 cycles per minute generates 20 master tasks per minute continuously
- **`cluster.max_shards_per_node` is a safety net** — it converts unbounded shard growth
  from a silent performance degradation into an explicit 429 error
- **Pending tasks are the diagnostic signal** — `GET /_cluster/pending_tasks` is the
  first command to run when cluster operations are slow for no obvious reason
- **Dedicated masters become necessary at scale** — Elastic's threshold is 6+ data nodes;
  below that the overhead of a dedicated master tier often outweighs the benefit

---

**Estimated Time**: 60 minutes | **Difficulty**: Advanced
"""
