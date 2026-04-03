# Exercise 5: The Noisy Neighbor

> **Difficulty**: Advanced | **Estimated time**: 75 minutes | **Cost**: ~$3–5

---

## Scenario

You operate a multi-tenant logging cluster hosting three tenants:
- **Tenant A** — a high-throughput SaaS application generating the majority of log volume
- **Tenant B** — a financial services team with strict SLA requirements
- **Tenant C** — a development team running periodic batch jobs

Tenant A is a firehose. Its write rate is orders of magnitude higher than B and C combined.

Tenants B and C are complaining:
- Bulk indexing latency spikes when Tenant A's traffic surges
- Search queries for Tenant B occasionally time out during Tenant A's peak hours
- Tenant C's batch jobs sometimes fail to start indexing for minutes at a time

The cluster is green. All nodes are up. But Tenant A is monopolising shared resources and starving its neighbors.

---

## What's Actually Broken

On a shared cluster, resource isolation between tenants is not automatic. By default:

1. **Tenant A's shards and Tenant B/C's shards may be co-located on the same nodes** — competing for the same write thread pool, heap, and disk I/O.

2. **No priority ordering** — when the write thread pool is saturated, all indices compete equally for the available slots. A low-priority batch job from Tenant C gets the same queue position as Tenant B's critical financial logs.

3. **No shard allocation constraints** — Tenant A's high-shard-count index may crowd out the other tenants on the same nodes.

**The fix**:
- Set `routing.allocation.total_shards_per_node` on Tenant A's index to prevent it from monopolising any single node
- Set `index.priority` on Tenant B and C's indices to ensure recovery priority ordering
- Optionally use allocation filtering (`index.routing.allocation.include`) to pin tenant indices to dedicated nodes if isolation requirements are strict

---

## Investigation

### Step 1: Check shard distribution across nodes

```
GET /_cat/shards?v&h=index,shard,prirep,state,node,docs,store&s=index
```

How many shards does `logs-tenant-a` have? Are they spread across nodes or concentrated?

### Step 2: Check write thread pool per node

```
GET /_cat/thread_pool/write?v&h=node_name,active,queue,rejected,completed
```

Which nodes have the highest write queue depth? Are they the same nodes hosting Tenant B and C shards?

### Step 3: Check index settings

```
GET /logs-tenant-a/_settings
GET /logs-tenant-b/_settings
GET /logs-tenant-c/_settings
```

Is `total_shards_per_node` set on Tenant A? Is `index.priority` set on Tenant B or C?

### Step 4: Check node CPU and heap distribution

```
GET /_cat/nodes?v&h=name,cpu,heap.percent,load_1m,disk.used_percent
```

### Step 5: Check for rejected bulk operations

```
GET /_nodes/stats/thread_pool?pretty&filter_path=nodes.*.thread_pool.write
```

Look at `rejected` counts per node.

---

## The Fix

Apply `total_shards_per_node` to Tenant A's index and `index.priority` to Tenant B and C's indices.

<details>
<summary>Hint: Limit Tenant A's shard concentration</summary>

```
PUT /logs-tenant-a/_settings
{
  "index": {
    "routing.allocation.total_shards_per_node": 2
  }
}
```

This limits Tenant A to 2 shards per node, preventing it from dominating any single node's write thread pool.

</details>

<details>
<summary>Hint: Set priority on Tenant B and C indices</summary>

Higher priority = recovered first after a node restart or reallocation event:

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
    "priority": 10
  }
}
```

Default index priority is 1. Set Tenant A low, Tenant B high.

</details>

<details>
<summary>Hint: Advanced — dedicated nodes per tenant (if cluster is large enough)</summary>

For strict isolation on larger clusters, use allocation filtering to pin tenants to dedicated nodes:

```
PUT /logs-tenant-b/_settings
{
  "index.routing.allocation.include.tenant": "b"
}
```

And tag the nodes in `elasticsearch.yml`:
```yaml
node.attr.tenant: b
```

This is heavy-handed for a 3-node cluster but appropriate for larger deployments.

</details>

<details>
<summary>Full solution</summary>

1. Apply `routing.allocation.total_shards_per_node: 2` to `logs-tenant-a`
2. Apply `index.priority: 100` to `logs-tenant-b`
3. Apply `index.priority: 10` to `logs-tenant-c`
4. Apply `index.priority: 1` to `logs-tenant-a` (default, but make it explicit)
5. Monitor write thread pool queues — Tenant B/C should see reduced contention

</details>

---

## Validation Criteria

1. ✅ `logs-tenant-a` has **`total_shards_per_node`** configured
2. ✅ `logs-tenant-b` has **`index.priority`** set > 1
3. ✅ `logs-tenant-c` has **`index.priority`** set > 1
4. ✅ Cluster health is **GREEN**

---

## Key Takeaways

- **Shared clusters ≠ isolated tenants** — resource isolation requires explicit configuration
- **`total_shards_per_node`** — use on high-throughput indices to prevent shard monopolisation on hot nodes
- **`index.priority`** — controls recovery order; higher = recovered first; critical for SLA tenants
- **Write thread pool is shared** — a single high-volume index can saturate the write queue and cause rejections for all other indices on the same node
- **Dedicated nodes** — the ultimate isolation solution for strict SLA requirements, at the cost of hardware efficiency

---

**You've completed all 5 exercises!**

Want to go deeper? Try running the [Elastic Rally logging track](https://github.com/elastic/rally-tracks/tree/master/logging) against the patterns you've diagnosed here.
