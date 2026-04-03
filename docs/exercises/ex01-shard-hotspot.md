# Exercise 1: The Overloaded Log Node

> **Difficulty**: Beginner | **Estimated time**: 30 minutes | **Cost**: ~$2–3

---

## Scenario

Your team runs a centralised logging cluster ingesting application logs from 15 microservices. The cluster has **3 hot nodes across 3 availability zones** — one node per zone, each with 8 GB RAM.

The on-call team keeps getting paged: **ingest lag on the logging pipeline**. Logs are backing up, dashboards go stale, and alerts fire late. The cluster is green and all nodes are up.

But one node is saturated — CPU pinned, write queue backing up, JVM heap at 85%. The other two nodes are nearly idle.

---

## What's Actually Broken

The `logs-app` index was created with **1 primary shard**. In Elasticsearch, writes always go to the primary shard only. With a single primary, every log line from every microservice flows through exactly one node — regardless of how many nodes the cluster has.

The other two nodes hold a replica each. Replicas absorb read traffic but **never receive writes**. They are online and healthy, just watching one node burn.

---

## Background: Shard Strategy for Logging Workloads

Logging is **write-dominant**. Elastic's recommended shard formula for an active write index:

```
num_shards         = hot_nodes / 2   →  3 / 2 = 1.5 → round up = 2, practical choice = 3
number_of_replicas = 1
total_shards_per_node = 1            (enforces exactly 1 shard per node)
```

With 3 primaries + 3 replicas = 6 total shards across 3 nodes and `total_shards_per_node: 1`, each node holds exactly one shard. Writes distribute across the 3 primary-holding nodes.

**Why `total_shards_per_node: 1`?** Without it, Elasticsearch may co-locate a primary and replica on the same node, wasting capacity. The constraint enforces clean placement on active write indices.

---

## Investigation

### Step 1: Check node load distribution

```
GET /_cat/nodes?v&h=name,node.role,cpu,load_1m,heap.percent,disk.used_percent
```

One node will stand out. The other two are nearly idle.

### Step 2: Find where the primary shard lives

```
GET /_cat/shards/logs-app?v&h=index,shard,prirep,state,docs,store,node
```

You will see 1 primary (`p`) shard and 1 replica (`r`). The primary is on the hot node.

### Step 3: Check the index settings

```
GET /logs-app/_settings
```

Look for `number_of_shards: 1`. Notice `total_shards_per_node` is not set.

### Step 4: Check write thread pool pressure

```
GET /_cat/thread_pool/write?v&h=node_name,active,queue,rejected,completed
```

One node will show a backed-up queue. The others show zero. This is the signature of primary shard concentration.

### Step 5: Confirm shard count is immutable

```
PUT /logs-app/_settings
{
  "index": { "number_of_shards": 3 }
}
```

You will get an `illegal_argument_exception`. **Shard count cannot be changed after index creation.** The only path forward is reindex.

---

## The Fix

Create `logs-app-v2` with the correct shard strategy, reindex the data, then swap the alias.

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

Each of the 3 nodes should hold exactly 1 shard. Write thread pool queues should now be spread across the 3 primary-holding nodes:

```
GET /_cat/thread_pool/write?v&h=node_name,active,queue,rejected,completed
```

</details>

<details>
<summary>Full solution</summary>

1. Create `logs-app-v2` with 3 primaries, 1 replica, `total_shards_per_node: 1`
2. Reindex:
   ```
   POST /_reindex
   { "source": { "index": "logs-app" }, "dest": { "index": "logs-app-v2" } }
   ```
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

## Validation Criteria

The platform checks:

1. ✅ `logs-app` or `logs-app-v2` has **3–6 primary shards**
2. ✅ Shards are **evenly distributed** across all nodes (max 30% deviation)
3. ✅ **Node utilization is balanced** across zones (max 50% deviation)
4. ✅ Cluster health is **GREEN**

---

## Key Takeaways

- **Writes go to primaries only** — replicas absorb reads, not writes
- **`num_shards = hot_nodes / 2`** — for maximum write throughput with 1 replica
- **`total_shards_per_node: 1`** — enforces clean placement on active write indices; remove in ILM warm phase
- **More primaries ≠ more throughput** — throughput gains only materialise when shards use additional hardware
- **Shard count is immutable** — plan it correctly at index creation; `_reindex` is the only fix

---

**Next**: [Exercise 2 — The Index Explosion](./ex02-ilm-explosion.md)
