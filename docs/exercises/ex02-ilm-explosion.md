# Exercise 2: The Index Explosion

> **Difficulty**: Intermediate | **Estimated time**: 45 minutes | **Cost**: ~$3–4

---

## Scenario

Your logging cluster uses ILM (Index Lifecycle Management) to manage the `logs-app-*` rollover alias. When the platform set it up, someone configured the rollover policy with only a `max_age: 1h` condition and no size or document limits.

After 48 hours of operation the cluster has **500+ indices**. Cluster state is ballooning. The master node is spending more and more time processing cluster state updates. Operations that used to be instant — index creation, alias updates, shard allocation — are now noticeably slow. The writing team is starting to see bulk rejections.

---

## What's Actually Broken

ILM's `max_age` condition triggers a rollover every hour regardless of how much data was written. On a low-traffic cluster this creates hundreds of tiny indices (some with only a few thousand documents). Each index adds overhead to cluster state:

- Mappings
- Settings
- Shard routing table entries
- ILM state machine entries

The master node serialises every cluster state change — adding shards, updating ILM phase transitions, acknowledging rollovers. With 500+ indices each going through ILM transitions simultaneously, the master's task queue backs up.

**The fix**: update the ILM policy to include both `max_primary_shard_size` and `max_docs` conditions alongside `max_age`. Rollover only triggers when at least one condition is met. With size and doc limits in place, the number of active indices stays manageable regardless of time.

---

## Investigation

### Step 1: Count the indices

```
GET /_cat/indices/logs-app-*?v&h=index,docs.count,store.size,pri,rep&s=index
```

How many indices exist? What is the average document count per index?

### Step 2: Check the ILM policy

```
GET /_ilm/policy/logs-policy
```

Look for the `hot` phase `rollover` action. Does it have `max_primary_shard_size` or `max_docs` conditions?

### Step 3: Check cluster state size

```
GET /_cluster/stats?filter_path=indices.count,nodes.count
GET /_cat/pending_tasks?v
```

### Step 4: Check ILM status on an index

```
GET /logs-app-*/_ilm/explain?only_managed=true&only_errors=false
```

Look for indices stuck in rollover checks or waiting for conditions.

### Step 5: Check master task queue

```
GET /_cat/pending_tasks?v
GET /_nodes/hot_threads?threads=3&type=wait
```

---

## The Fix

Update the ILM policy to include `max_primary_shard_size` and `max_docs` in the rollover condition.

<details>
<summary>Hint: Check current policy structure</summary>

```
GET /_ilm/policy/logs-policy
```

The rollover action in the `hot` phase should look like this when fixed:

```json
"rollover": {
  "max_age": "7d",
  "max_primary_shard_size": "50gb",
  "max_docs": 100000000
}
```

All conditions are OR'd — rollover triggers when *any* condition is met.

</details>

<details>
<summary>Hint: Update the policy</summary>

```
PUT /_ilm/policy/logs-policy
{
  "policy": {
    "phases": {
      "hot": {
        "actions": {
          "rollover": {
            "max_age": "7d",
            "max_primary_shard_size": "50gb",
            "max_docs": 100000000
          },
          "set_priority": {
            "priority": 100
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

</details>

<details>
<summary>Hint: Clean up existing tiny indices</summary>

After fixing the policy, optionally consolidate the existing tiny indices. For a logging cluster, the simplest path is to let them age into the delete phase or manually delete the backlog:

```
DELETE /logs-app-000001,logs-app-000002,...
```

Or force-delete all but the current write index:
```
GET /logs-app/_alias  ← find the current write index
DELETE /logs-app-*,-logs-app-<current>
```

</details>

<details>
<summary>Full solution</summary>

1. Update `logs-policy` with `max_primary_shard_size: 50gb` and `max_docs: 100000000`
2. Wait for ILM to pick up the policy change (up to 10 min, or force: `POST /_ilm/retry`)
3. Optionally delete backlog indices to recover cluster state overhead
4. Verify index count drops and stays manageable:
   ```
   GET /_cat/indices/logs-app-*?v&s=index | wc -l
   ```

</details>

---

## Validation Criteria

1. ✅ ILM policy has a **`max_primary_shard_size`** condition
2. ✅ ILM policy has a **`max_docs`** condition
3. ✅ Active index count for `logs-app-*` is **≤ 20**
4. ✅ Cluster health is **GREEN**

---

## Key Takeaways

- **`max_age` alone is dangerous** — it creates an index every hour regardless of data volume
- **ILM conditions are OR'd** — rollover triggers when *any* condition is met; use all three
- **Cluster state grows with index count** — each index adds mappings, settings, and shard routing entries
- **Master serialises state changes** — too many concurrent ILM transitions can overwhelm the master
- **Size condition = most predictable** — `max_primary_shard_size: 50gb` keeps shards near the optimal 10–50 GB range

---

**Next**: [Exercise 3 — The Master Under Siege](./ex03-master-contention.md)
