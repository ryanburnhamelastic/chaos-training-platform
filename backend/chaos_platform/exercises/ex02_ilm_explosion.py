"""Exercise 2: The Growing Cluster State (ILM Explosion)

A logging cluster creating a new index every hour because the ILM rollover policy
has only max_age and no max_size or max_docs. After 30 days that is 720 indices.
Cluster state is huge, shard count is exploding, and every operation is slow.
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


class Exercise02ILMExplosion:
    """Exercise 2: The Growing Cluster State (ILM Explosion)."""

    ID = "ex02_ilm_explosion"
    TITLE = "The Growing Cluster State"
    DIFFICULTY = "intermediate"
    ESTIMATED_DURATION_MINUTES = 45

    # 3 nodes, 1 per AZ, 8 GB each — mirrors a real observability cluster.
    # The shard explosion is painfully visible because every hourly rollover
    # creates 2 new primary shards and 2 replicas (4 total) on a small cluster.
    CLUSTER_CONFIG = DeploymentConfig(
        name="chaos-ex02-ilm-explosion",
        version="9.3.2",
        region="aws-us-east-2",
        hot_tier_size_mb=8192,   # 8 GB per node
        hot_tier_nodes=3,
        zone_count=3,
    )

    # ILM policy — PROBLEMATIC: only max_age, no size or doc guard rails.
    # With a 1h rollover, one month of logs = 720 indices = 720*2 = 1440 shards.
    ILM_POLICY_NAME = "logs-policy"
    ILM_POLICY_PROBLEMATIC = {
        "policy": {
            "phases": {
                "hot": {
                    "actions": {
                        "rollover": {
                            "max_age": "1h"   # PROBLEM: no max_size or max_docs
                        }
                    }
                }
            }
        }
    }

    # Index template and alias wired to the problematic policy
    INDEX_TEMPLATE_NAME = "logs-template"
    INDEX_PATTERN = "logs-app-*"
    INDEX_ALIAS = "logs-app"
    INITIAL_INDEX = "logs-app-000001"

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

    # Flood 16 parallel workers to make rollovers trigger rapidly in real time.
    DATA_COUNT = 5_000_000        # 5 million docs for initial flood
    DATA_WORKERS = 16             # parallel bulk-indexing workers
    CONTINUOUS_WRITE_RATE = 3000  # docs/sec sustained after setup
    CONTINUOUS_WRITE_WORKERS = 6  # parallel workers for continuous load

    @classmethod
    def get_cluster_config(cls) -> DeploymentConfig:
        return cls.CLUSTER_CONFIG

    @classmethod
    async def setup(cls, es_client: Elasticsearch) -> Dict[str, Any]:
        """Create a broken ILM policy, wire it to an index template, create the
        initial write index, and flood it so rollovers begin triggering."""
        logger.info("setup_exercise_02", policy=cls.ILM_POLICY_NAME)

        generator = ChaosDataGenerator(es_client)

        # Step 1: Create the problematic ILM policy (max_age only, no size/docs).
        logger.info("creating_ilm_policy", policy=cls.ILM_POLICY_NAME)
        try:
            es_client.ilm.put_lifecycle(
                name=cls.ILM_POLICY_NAME,
                body=cls.ILM_POLICY_PROBLEMATIC,
            )
            logger.info("ilm_policy_created")
        except Exception as e:
            logger.error("ilm_policy_creation_failed", error=str(e))
            return {"status": "failed", "error": f"Failed to create ILM policy: {e}"}

        # Step 2: Create index template pointing at the broken policy.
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
                            "index.lifecycle.rollover_alias": cls.INDEX_ALIAS,
                        },
                        "mappings": cls.INDEX_MAPPINGS,
                    },
                },
            )
            logger.info("index_template_created")
        except Exception as e:
            logger.error("index_template_creation_failed", error=str(e))
            return {"status": "failed", "error": f"Failed to create index template: {e}"}

        # Step 3: Bootstrap the initial write index with the write alias.
        logger.info("creating_initial_index", index=cls.INITIAL_INDEX)
        try:
            es_client.indices.create(
                index=cls.INITIAL_INDEX,
                body={
                    "aliases": {
                        cls.INDEX_ALIAS: {"is_write_index": True}
                    }
                },
            )
            logger.info("initial_index_created")
        except Exception as e:
            logger.error("initial_index_creation_failed", error=str(e))
            return {"status": "failed", "error": f"Failed to create initial index: {e}"}

        # Step 4: Flood the alias from DATA_WORKERS parallel workers.
        # Writing to the alias means all docs hit the current write index;
        # ILM polls the index age and rolls over every hour, creating a
        # fresh index each time. With 16 workers hammering the cluster the
        # rollover frequency becomes very visible within minutes.
        per_worker = cls.DATA_COUNT // cls.DATA_WORKERS
        logger.info(
            "flooding_index",
            total=cls.DATA_COUNT,
            workers=cls.DATA_WORKERS,
            per_worker=per_worker,
        )
        results = await asyncio.gather(*[
            generator.generate_logs(
                index=cls.INDEX_ALIAS,
                count=per_worker,
                show_progress=False,
            )
            for _ in range(cls.DATA_WORKERS)
        ])
        indexed = sum(results)

        # Step 5: Count how many indices ILM has already created.
        try:
            indices = es_client.cat.indices(index=cls.INDEX_PATTERN, format="json")
            index_count = len(indices)
            logger.info("index_count_after_flood", count=index_count)
        except Exception as e:
            logger.error("failed_to_count_indices", error=str(e))
            index_count = 0

        logger.info("exercise_02_setup_complete", indexed=indexed, index_count=index_count)

        return {
            "status": "ready",
            "indexed_docs": indexed,
            "index_count": index_count,
            "ilm_policy": cls.ILM_POLICY_NAME,
        }

    @classmethod
    async def validate(cls, es_client: Elasticsearch) -> ValidationResult:
        """
        Validate the fix.

        Checks:
        1. ILM policy has max_size condition (prevents tiny indices)
        2. ILM policy has max_docs condition (hard doc ceiling per index)
        3. Index count is controlled (<=20 active indices)
        4. Cluster health is green
        """
        logger.info("validating_exercise_02", policy=cls.ILM_POLICY_NAME)

        validator = ExerciseValidator(es_client)

        checks = [
            await validator.check_ilm_has_size_condition(cls.ILM_POLICY_NAME),
            await validator.check_ilm_has_docs_condition(cls.ILM_POLICY_NAME),
            await validator.check_index_count_controlled(
                pattern=cls.INDEX_PATTERN, max_count=20
            ),
            await validator.check_cluster_health(expected_status="green"),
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
        hints = [
            # Attempt 1
            "Start by counting the indices that ILM has already created: "
            "GET /_cat/indices/logs-app-*?v&s=index&h=index,health,pri,rep,docs.count,store.size",
            # Attempt 2
            "Look at the ILM policy driving those rollovers: "
            "GET /_ilm/policy/logs-policy "
            "Notice that the rollover action has only max_age — no max_size or max_docs guard. "
            "Every hour a new index is born regardless of how much data is in it.",
            # Attempt 3
            "The fix is to add size and doc conditions so the age trigger is a ceiling, "
            "not a hair-trigger. Without max_size and max_docs, an index with 10 documents "
            "will still roll over after one hour. "
            "Update the policy: PUT /_ilm/policy/logs-policy and add "
            "\"max_size\": \"50gb\" and \"max_docs\": 200000000 to the rollover action.",
            # Attempt 4
            "After updating the policy you also need to clean up old indices so the count "
            "drops below 20. Delete stale empty indices: "
            "DELETE /logs-app-000001,logs-app-000002,... "
            "or use a wildcard with a date range filter. "
            "Verify the live rollover conditions: GET /_ilm/explain/logs-app-*",
            # Attempt 5+
            "Solution:\n"
            "1. Update ILM policy:\n"
            "   PUT /_ilm/policy/logs-policy\n"
            "   {\n"
            "     \"policy\": {\n"
            "       \"phases\": {\n"
            "         \"hot\": {\n"
            "           \"actions\": {\n"
            "             \"rollover\": {\n"
            "               \"max_age\": \"1d\",\n"
            "               \"max_size\": \"50gb\",\n"
            "               \"max_docs\": 200000000\n"
            "             }\n"
            "           }\n"
            "         }\n"
            "       }\n"
            "     }\n"
            "   }\n"
            "2. Delete old tiny indices: DELETE /logs-app-000001 (repeat for stale ones)\n"
            "3. Verify: GET /_cat/indices/logs-app-*?v should show <=20 indices\n"
            "4. Verify: GET /_ilm/policy/logs-policy should show all three conditions",
        ]
        idx = min(attempt - 1, len(hints) - 1)
        return hints[idx]

    @classmethod
    def get_instructions(cls) -> str:
        """Get exercise instructions in Markdown format."""
        return """
# Exercise 2: The Growing Cluster State

## Scenario

Your team runs a centralised logging cluster for a fleet of 40 microservices. The cluster
has 3 hot nodes across 3 availability zones — 1 node per zone, each with 8 GB RAM.

The on-call engineer starts getting paged about slow Kibana dashboards, sluggish index
creation, and cluster state timeouts. The cluster is green. No nodes are down. Disk
utilisation looks fine. But every API call is inexplicably slow, and the master node
CPU is running hot even during off-peak hours.

A quick look at the index list reveals the problem:

```
GET /_cat/indices/logs-app-*?v&s=index

health status index            pri rep docs.count store.size
green  open   logs-app-000001    2   1      12453     18.4mb
green  open   logs-app-000002    2   1       9821     14.1mb
green  open   logs-app-000003    2   1      11034     16.2mb
...
green  open   logs-app-000718    2   1       3412      5.1mb
green  open   logs-app-000719    2   1       1822      2.8mb
green  open   logs-app-000720    2   1        344      0.5mb
```

**720 indices. 1440 primary shards. All tiny.** The cluster state is gigabytes of shard
metadata. Every cluster state update must serialise, compress, and broadcast this entire
structure to all nodes. The master cannot keep up.

Your job is to diagnose why ILM is creating a new index every hour and fix it with the
correct rollover policy.

---

## Background: How ILM Rollover Works — and Why It Goes Wrong

Index Lifecycle Management (ILM) watches the current write index and triggers a rollover
when **any one** of its configured conditions is satisfied. The rollover creates a new
index and points the write alias at it.

The problem condition is `max_age` used **alone**. With `max_age: 1h`, ILM rolls over
every hour — regardless of whether the index has 10 documents or 10 million. The result
is dozens of tiny indices per day. Over a month, that is 720 indices on a 3-node cluster.

### Why tiny indices are catastrophic

Each index in Elasticsearch has a minimum of `number_of_shards * (1 + number_of_replicas)`
shards. With 2 primaries and 1 replica that is **4 shards per index**. 720 indices = 2880
shards total on a 3-node cluster — 960 shards per node. The Elastic rule of thumb is
20–25 shards per GB of heap. At 4 GB heap per node (50% of 8 GB), a healthy ceiling is
roughly 80–100 shards per node. 960 is **ten times the recommended limit**.

### What cluster state churn looks like

Every rollover is a cluster state update:
1. Create new index → cluster state update #1 (new index metadata)
2. Update alias to point at new index → cluster state update #2
3. ILM marks old index as read-only → cluster state update #3

With rollovers every hour around the clock, the master node is continuously processing
cluster state updates even when no data is being written. Add 16 concurrent indexing
workers and the master's task queue backs up, causing timeouts on all operations.

### The correct rollover policy

A well-designed rollover policy uses **all three conditions** as a logical OR:

```
max_age: 1d         — roll over after one day even if small (freshness for ILM warm phase)
max_size: 50gb      — roll over when the primary shard data hits 50 GB
max_docs: 200000000 — roll over when the index has 200 million documents
```

The rollover fires when the **first** condition is met. The size and doc conditions act
as guards that prevent the age trigger from creating empty or tiny indices during
low-volume periods (weekends, holidays, maintenance windows).

---

## Investigation

### Step 1: Count the indices

```
GET /_cat/indices/logs-app-*?v&s=index&h=index,health,pri,rep,docs.count,store.size
```

How many indices do you see? Note how small most of them are. The current write index
(the one ILM is actively managing) will have `is_write_index: true` in its alias config.

### Step 2: Check the ILM policy driving the rollovers

```
GET /_ilm/policy/logs-policy
```

Expected output (the broken state):

```json
{
  "logs-policy": {
    "policy": {
      "phases": {
        "hot": {
          "actions": {
            "rollover": {
              "max_age": "1h"
            }
          }
        }
      }
    }
  }
}
```

Notice what is **missing**: there is no `max_size` and no `max_docs`. The policy will
trigger a rollover every single hour regardless of index size.

### Step 3: Confirm how many shards the cluster is managing

```
GET /_cat/shards?v&h=index,shard,prirep,state,node&s=index
```

Count the rows. Then check the shard ceiling health:

```
GET /_cluster/settings?include_defaults=true&filter_path=*.cluster.max_shards_per_node
```

Then compare with actual shard-per-node counts:

```
GET /_cat/nodes?v&h=name,shards,heap.percent,cpu,load_1m
```

### Step 4: Check the master task queue

```
GET /_cluster/pending_tasks
```

Under normal conditions this list is empty or has 1–2 items. During the ILM explosion
you will see a long queue of `update-index-metadata`, `create-index`, and `put-aliases`
tasks stacking up. This is the root cause of the slow API responses.

### Step 5: Check current ILM status for the write index

```
GET /_ilm/explain/logs-app-*?filter_path=indices.*.index,indices.*.phase,indices.*.action,indices.*.step,indices.*.age
```

You will see multiple indices in various ILM phases. The current write index will show
`phase: hot, action: rollover`. Notice that `age` on most indices is well under an hour —
they rolled over almost as soon as they were created, before accumulating meaningful data.

### Step 6: Understand the cluster state size

```
GET /_cluster/state?metric=metadata&pretty | head -50
```

Or more safely:

```
GET /_cluster/stats?filter_path=indices.count,indices.shards
```

Expected output showing the explosion:

```json
{
  "indices": {
    "count": 720,
    "shards": {
      "total": 2880,
      "primaries": 1440,
      "replication": 1.0
    }
  }
}
```

---

## The Fix

Update the ILM policy to add `max_size` and `max_docs` conditions alongside the age
condition. This way the hourly age trigger only fires if the index also has no size
or doc ceiling hit — effectively preventing empty rollovers.

<details>
<summary>Hint: Update the ILM policy</summary>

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
      }
    }
  }
}
```

The change from `max_age: 1h` to `max_age: 1d` reduces the frequency floor.
The addition of `max_size` and `max_docs` means an index will only roll over
when it has actually accumulated 50 GB of data OR 200 million documents OR
has been open for a full day — whichever comes first.

</details>

<details>
<summary>Hint: Apply the policy to existing indices</summary>

Updating the policy only affects future rollovers. Existing indices already in ILM
must be nudged to pick up the new settings:

```
POST /_ilm/retry/logs-app-*
```

To stop ILM cycling through the existing explosion of indices quickly:

```
POST /_ilm/move/logs-app-000001
{
  "current_step": { "phase": "hot", "action": "rollover", "name": "check-rollover-ready" },
  "next_step":   { "phase": "hot", "action": "complete",  "name": "complete" }
}
```

Repeat for each old index, or delete the stale empty ones outright.

</details>

<details>
<summary>Hint: Clean up the index explosion</summary>

Delete the stale tiny indices (replace with the actual range from your cluster):

```
DELETE /logs-app-000001
DELETE /logs-app-000002
```

Or use the delete-by-index-pattern approach if your ES version supports it:

```
GET /_cat/indices/logs-app-*?v&h=index,docs.count&s=docs.count:asc
```

Find indices with very low doc counts and delete them individually. Keep the
current write index (the one with `is_write_index: true`).

After cleanup, verify:

```
GET /_cat/indices/logs-app-*?v&s=index
```

The count should be well below 20.

</details>

<details>
<summary>Full solution</summary>

1. Update the ILM policy with all three rollover conditions:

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
      }
    }
  }
}
```

2. Verify the policy was saved correctly:

```
GET /_ilm/policy/logs-policy
```

Confirm that `max_size` and `max_docs` appear in the rollover action.

3. Delete old tiny indices:

```
GET /_cat/indices/logs-app-*?v&h=index,docs.count,store.size&s=index
```

Delete all but the current write index (keep the highest numbered one).

4. Verify the cleanup:

```
GET /_cluster/stats?filter_path=indices.count,indices.shards
```

Index count should be in single digits; total shards should be under 40.

5. Confirm cluster health is green and pending tasks are gone:

```
GET /_cluster/health
GET /_cluster/pending_tasks
```

</details>

---

## Success Criteria

✅ ILM policy `logs-policy` has `max_size` condition in the rollover action
✅ ILM policy `logs-policy` has `max_docs` condition in the rollover action
✅ Total index count matching `logs-app-*` is <= 20
✅ Cluster health is GREEN

## Key Takeaways

- **`max_age` alone is an anti-pattern** — without size/doc guards, low-traffic periods
  create floods of tiny indices on every rollover tick
- **Each index costs at minimum 4 shards** — with 2 primaries + 1 replica, 720 indices
  means 2880 shards, 10× the healthy per-node ceiling
- **Cluster state is a broadcast** — every shard change must be serialised and sent to
  all nodes; a bloated cluster state causes latency on every cluster operation
- **Three-condition rollover** — `max_age + max_size + max_docs` triggers on whichever
  comes first; age sets a freshness ceiling, size and docs prevent empty rollovers
- **ILM policy updates are live** — changing the policy does not require recreating the
  index template; existing indices pick up the new conditions at their next ILM poll cycle

---

**Estimated Time**: 45 minutes | **Difficulty**: Intermediate
"""
