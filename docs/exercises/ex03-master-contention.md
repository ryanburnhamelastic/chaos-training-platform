# Exercise 3: The Master Under Siege

> **Difficulty**: Advanced | **Estimated time**: 60 minutes | **Cost**: ~$3–4

---

## Scenario

Your logging cluster is under heavy continuous write load — 4,000 log documents per second. At the same time, an automated process is continuously creating and deleting indices at high frequency. Together these are overwhelming the master node.

Symptoms:
- `GET /_cat/pending_tasks?v` shows a growing backlog of cluster state updates
- Bulk indexing is occasionally returning `429 Too Many Requests` or `EsRejectedExecutionException`
- Searches occasionally time out
- `GET /_cluster/health` shows `number_of_pending_tasks` growing

The cluster is still green. All nodes are up. But the master is falling behind.

---

## What's Actually Broken

Elasticsearch has **a single elected master node** that serialises all cluster state changes. Every index create, index delete, shard allocation change, ILM transition, and mapping update goes through the master's task queue.

When an external process is creating and deleting indices at high frequency while the cluster is already busy processing ILM rollovers and shard allocations from the write load, the master's queue grows faster than it can drain. This causes:

1. Delayed shard allocation (new indices stay `UNASSIGNED` longer)
2. Write rejections (write thread pools queue up waiting for shard readiness)
3. Slow cluster API responses (every `/_cat` call reads cluster state)
4. Eventual `master_not_discovered_exception` if the master is OOM'd

**The fix**: stop the index churn. Identify the process creating/deleting indices and eliminate it. Then let the pending task queue drain.

---

## Investigation

### Step 1: Check pending tasks

```
GET /_cat/pending_tasks?v
```

Look at the `taskType` column. Are you seeing lots of `create-index`, `delete-index`, or `shard-started` tasks?

### Step 2: Check cluster stats over time

```
GET /_cluster/health?pretty
```

Watch `number_of_pending_tasks` and `task_max_waiting_in_queue_millis`. Is it growing?

### Step 3: Check hot threads on the master

```
GET /_nodes/hot_threads?type=cpu&threads=5
```

The master node should show heavy activity in `MasterService` or `ClusterApplierService` threads.

### Step 4: Check shard allocation

```
GET /_cat/shards?v&h=index,shard,prirep,state,node&s=state
```

Are there `INITIALIZING` or `UNASSIGNED` shards that aren't resolving?

### Step 5: Find the culprit indices

```
GET /_cat/indices?v&h=index,status,docs.count,creation.date.string&s=creation.date.string:desc
```

Look for very recently created indices with low document counts. A flood of short-lived indices is a strong indicator of a runaway automation process.

### Step 6: Check write thread pool

```
GET /_cat/thread_pool/write?v&h=node_name,active,queue,rejected
```

---

## The Fix

Stop the index churn, reduce concurrent metadata operations, and let the master queue drain.

<details>
<summary>Hint: Stop the churn — disable index auto-creation for unknown patterns</summary>

If the churn is from wildcard index auto-creation, disable it:

```
PUT /_cluster/settings
{
  "persistent": {
    "action.auto_create_index": "logs-app-*,metrics-*"
  }
}
```

This allows only explicitly allowed patterns to auto-create and blocks everything else.

</details>

<details>
<summary>Hint: Slow down shard allocation to reduce master load</summary>

Temporarily throttle allocation to reduce the flood of shard assignment tasks:

```
PUT /_cluster/settings
{
  "transient": {
    "cluster.routing.allocation.node_concurrent_recoveries": 2,
    "cluster.routing.allocation.cluster_concurrent_rebalance": 2
  }
}
```

Remove these transient settings once the queue drains.

</details>

<details>
<summary>Hint: Monitor the queue draining</summary>

```
GET /_cluster/health?pretty
```

Watch `number_of_pending_tasks` decrease. If it's not draining, look for indices stuck in an error state:

```
GET /_cluster/allocation/explain
```

</details>

<details>
<summary>Full solution</summary>

1. Identify and stop the index-churning process (check `_cat/indices` for short-lived indices)
2. Restrict auto index creation to allowed patterns
3. Optionally set transient allocation throttles while queue drains
4. Monitor `/_cluster/health` until `number_of_pending_tasks` reaches 0
5. Remove transient throttle settings

</details>

---

## Validation Criteria

1. ✅ **Pending cluster tasks ≤ 5**
2. ✅ **Shards per node ≤ 200**
3. ✅ Cluster health is **GREEN**

---

## Key Takeaways

- **Master is single-threaded for state changes** — all cluster state writes are serialised through one node
- **Index churn is a master killer** — creating/deleting indices is expensive, not just disk I/O
- **`action.auto_create_index`** — restrict to known patterns in production to prevent runaway index creation
- **Monitor `pending_tasks`** — a growing queue is an early warning sign; address it before write rejections start
- **Transient allocation throttles** — useful emergency brake while the master queue drains

---

**Next**: [Exercise 4 — The Vector Search Meltdown](./ex04-page-cache-starvation.md)
