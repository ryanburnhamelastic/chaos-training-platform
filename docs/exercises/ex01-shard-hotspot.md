# Exercise 1: The Unbalanced Cluster (Single-Shard Hotspot)

## 🎯 Scenario

Your e-commerce platform's **user-events** index is experiencing severe performance degradation. Despite running on a 2-node Elasticsearch cluster with 4GB RAM per node, users are reporting:

- Slow product searches (2-3 second latency)
- Delayed event tracking
- Periodic indexing failures
- Inconsistent response times

The ops team has noticed that **one node is maxed out at 90%+ CPU** while the other node is sitting idle at 20-30% CPU. Something is fundamentally wrong with how work is distributed in this cluster.

## 🔍 What's Actually Broken?

The `user-events` index was created with only **1 primary shard**. In Elasticsearch, each shard is an independent unit of work that runs on a single node. With only 1 shard, all 1 million documents and all query traffic are being handled by a single node, while the second node remains mostly idle.

This is a **classic shard allocation bottleneck** — a common mistake when developers don't plan for scale.

## 📊 Observable Symptoms

You'll see these symptoms in the cluster:

### CPU & Load
- Node 1: 90-95% CPU utilization
- Node 2: 15-30% CPU utilization
- Uneven thread pool queues across nodes

### Disk Usage
- Node 1: ~2GB used (all the data)
- Node 2: ~100MB used (just system indices)

### Performance
- Bulk indexing latency spikes (200-500ms)
- Search query latency varies wildly
- High JVM heap pressure on Node 1

## 🎓 Learning Objectives

By completing this exercise, you'll learn:

1. ✅ How **shard count affects cluster resource distribution**
2. ✅ Why **shard count cannot be changed** after index creation
3. ✅ How to use the **`_reindex` API** to migrate data
4. ✅ Best practices for **choosing shard count** based on data volume
5. ✅ How to **diagnose unbalanced clusters** using Kibana Dev Tools

## 🔬 Investigation Steps

Use Kibana Dev Tools to investigate the problem. Follow these steps:

### Step 1: Check Cluster Health

```json
GET /_cluster/health
```

**What to look for:**
- Status should be `green` or `yellow`
- Note the `number_of_nodes` (should be 2)
- Check `active_primary_shards` count

### Step 2: View Shard Allocation

```json
GET /_cat/shards/user-events?v&h=index,shard,prirep,state,docs,store,node
```

**What to look for:**
- How many primary shards? (You should see only **1 primary**)
- Which node is hosting the shard?
- How many replicas exist?

**Expected output:**
```
index       shard prirep state   docs    store      node
user-events 0     p      STARTED 1000000 450mb      instance-0000000001
user-events 0     r      STARTED 1000000 450mb      instance-0000000002
```

**The problem:** Only 1 shard (shard 0)! All data lives on one shard.

### Step 3: Check Index Settings

```json
GET /user-events/_settings
```

**What to look for:**
```json
{
  "user-events": {
    "settings": {
      "index": {
        "number_of_shards": "1",    // ❌ THIS IS THE PROBLEM!
        "number_of_replicas": "1"
      }
    }
  }
}
```

### Step 4: Check Node Statistics

```json
GET /_nodes/stats/os,process,jvm,indices,thread_pool
```

**What to look for:**
- Compare CPU usage across nodes
- Check `indices.docs.count` per node (unbalanced)
- Look at `thread_pool.write.queue` and `thread_pool.search.queue`

### Step 5: Verify the Problem

Try to change the shard count (spoiler: it won't work):

```json
PUT /user-events/_settings
{
  "index": {
    "number_of_shards": 5
  }
}
```

**Expected result:**
```json
{
  "error": {
    "type": "illegal_argument_exception",
    "reason": "Can't update non dynamic settings [[index.number_of_shards]] for open indices"
  }
}
```

**Key insight:** Shard count is **immutable** after index creation! 🔒

## 💡 Hints (Progressive)

### Hint 1: Count Your Shards
Run `GET /_cat/shards/user-events?v` to see how many shards exist. Is this enough to distribute load across 2 nodes?

### Hint 2: Check the Settings
Run `GET /user-events/_settings` to see the configured shard count. What number do you see?

### Hint 3: Shards Are Immutable
You cannot change the `number_of_shards` setting after index creation. What API allows you to create a new index and copy data?

### Hint 4: Reindex to the Rescue
Use the `_reindex` API to copy data from the old index to a new index with more shards. What's the ideal shard count for 1M documents across 2 nodes?

### Hint 5: Shard Count Formula
A good rule of thumb: **shard size should be 10-50GB**. For 1M documents (~500MB), you could use **4-6 shards** to distribute across 2 nodes evenly.

## ✅ The Solution

### Part 1: Create a New Index with Proper Sharding

```json
PUT /user-events-v2
{
  "settings": {
    "number_of_shards": 5,
    "number_of_replicas": 1
  },
  "mappings": {
    "properties": {
      "@timestamp": { "type": "date" },
      "user_id": { "type": "keyword" },
      "session_id": { "type": "keyword" },
      "action": { "type": "keyword" },
      "product_id": { "type": "keyword" },
      "product_name": { "type": "text" },
      "category": { "type": "keyword" },
      "price": { "type": "float" },
      "duration_ms": { "type": "integer" },
      "user_agent": { "type": "keyword" },
      "ip_address": { "type": "ip" },
      "country": { "type": "keyword" },
      "city": { "type": "keyword" }
    }
  }
}
```

**Why 5 shards?**
- 5 primary shards can distribute across 2 nodes
- Each shard will be ~100MB (manageable size)
- Allows for future growth to 5+ nodes
- Balances search performance vs overhead

### Part 2: Reindex the Data

```json
POST /_reindex
{
  "source": {
    "index": "user-events"
  },
  "dest": {
    "index": "user-events-v2"
  }
}
```

**This will:**
- Copy all 1M documents to the new index
- Take 2-5 minutes depending on cluster performance
- Distribute data across 5 shards automatically

**Monitor progress:**
```json
GET /_tasks?detailed=true&actions=*reindex
```

### Part 3: Verify the Fix

Check the new shard distribution:

```json
GET /_cat/shards/user-events-v2?v&h=index,shard,prirep,state,docs,store,node
```

**Expected output:**
```
index           shard prirep state   docs    store   node
user-events-v2  0     p      STARTED 200000  90mb    instance-0000000001
user-events-v2  0     r      STARTED 200000  90mb    instance-0000000002
user-events-v2  1     p      STARTED 200000  90mb    instance-0000000002
user-events-v2  1     r      STARTED 200000  90mb    instance-0000000001
user-events-v2  2     p      STARTED 200000  90mb    instance-0000000001
user-events-v2  2     r      STARTED 200000  90mb    instance-0000000002
user-events-v2  3     p      STARTED 200000  90mb    instance-0000000002
user-events-v2  3     r      STARTED 200000  90mb    instance-0000000001
user-events-v2  4     p      STARTED 200000  90mb    instance-0000000001
user-events-v2  4     r      STARTED 200000  90mb    instance-0000000002
```

**Notice:** Now both nodes have multiple primary shards! Load is distributed.

### Part 4: (Optional) Switch Using an Alias

```json
POST /_aliases
{
  "actions": [
    { "remove": { "index": "user-events", "alias": "user-events-live" } },
    { "add": { "index": "user-events-v2", "alias": "user-events-live" } }
  ]
}
```

Then update your application to use `user-events-live` instead of `user-events`.

### Part 5: Delete the Old Index (Optional)

```json
DELETE /user-events
```

⚠️ **Only do this after verifying the new index works correctly!**

## ✅ Validation Criteria

When you click **"Validate Solution"**, the platform checks:

1. ✅ **Shard Count**: Index has 4-6 primary shards (not 1)
2. ✅ **Shard Distribution**: Shards are evenly distributed across nodes (max 30% deviation)
3. ✅ **Node Utilization**: CPU/disk usage is balanced across nodes (max 50% deviation)
4. ✅ **Cluster Health**: Cluster status is GREEN

If all checks pass, you've successfully fixed the shard hotspot! 🎉

## 📚 Key Takeaways

### What You Learned

1. **Shard count is immutable** — Choose wisely during index creation!
2. **One shard = one node** — Shards don't split across nodes
3. **Reindexing is the fix** — The `_reindex` API is your friend
4. **Shard sizing matters** — Aim for 10-50GB per shard for optimal performance
5. **Plan for growth** — More shards allow horizontal scaling

### Real-World Applications

- **E-commerce platforms**: User events, product catalogs
- **Logging systems**: Application logs, audit trails
- **Metrics & observability**: APM data, infrastructure metrics
- **Time-series data**: IoT sensors, financial tickers

### Shard Count Guidelines

| Data Volume | Documents | Recommended Shards | Nodes |
|-------------|-----------|-------------------|--------|
| < 5 GB      | < 10M     | 1-2               | 1-2    |
| 5-50 GB     | 10M-100M  | 3-5               | 2-5    |
| 50-500 GB   | 100M-1B   | 5-10              | 5-10   |
| > 500 GB    | > 1B      | 10-20             | 10+    |

**Remember:** These are guidelines, not rules. Adjust based on your query patterns and hardware.

## 🚀 Next Steps

After completing this exercise:

- Try **Exercise 2: The Growing Cluster State** (ILM explosion)
- Experiment with different shard counts (what happens with 10 shards? 20?)
- Read the [Elasticsearch shard sizing guide](https://www.elastic.co/guide/en/elasticsearch/reference/current/size-your-shards.html)

---

**Estimated Time:** 30 minutes
**Difficulty:** Beginner
**Cost:** ~$2-3 (cluster auto-deletes after 4 hours)
