# Exercise 4: The Vector Search Meltdown

> **Difficulty**: Advanced | **Estimated time**: 60 minutes | **Cost**: ~$3–4

---

## Scenario

Your team built a product recommendation engine backed by Elasticsearch vector search (kNN). It worked well in staging with 10,000 documents. In production it grew to 1M+ products, each with a 768-dimensional dense vector embedding.

Now:
- kNN queries that used to return in 50ms now take 10–30 seconds
- Some queries return `circuit_breaking_exception` — the field data circuit breaker is tripping
- Heap pressure on all nodes is climbing toward 85%+
- Nodes are occasionally entering GC pressure mode, causing yellow health

The data is there. The index is there. The mappings are correct. But the cluster is suffocating under the memory demands of the HNSW graph.

---

## What's Actually Broken

Dense vector HNSW graphs are **memory-intensive**. Elasticsearch loads the HNSW graph into the JVM heap (pre-9.0) or into off-heap native memory (post-9.0, when `element_type: float` with `int8_hnsw` quantization is used). Either way:

1. **Heap sizing**: The default JVM heap is 50% of node RAM. On an 8 GB node, that's 4 GB. A 768-dim float HNSW graph for 1M documents occupies roughly **3–4 GB just for the graph structure** — before any other data.

2. **Circuit breakers**: When queries try to load more data into heap than available, the circuit breaker trips. The `field data` circuit breaker defaults to 40% of heap. On a 4 GB heap, that's 1.6 GB — far less than the graph requires.

3. **GC pressure**: When heap is near capacity, the JVM runs frequent GC cycles. During GC pauses, nodes stop responding to queries. The master may temporarily mark them as unresponsive.

**The fix**: Enable circuit breaker protection (ensure it's configured), reduce heap pressure by enabling vector quantization (`int8_hnsw`), and ensure heap is sized correctly.

---

## Investigation

### Step 1: Check heap usage

```
GET /_cat/nodes?v&h=name,heap.percent,heap.current,heap.max,ram.percent,cpu
```

What percentage of heap is in use? Are any nodes above 75%?

### Step 2: Check circuit breaker state

```
GET /_nodes/stats/breaker?pretty
```

Look at `field_data.tripped` — has it been triggered? What is the limit?

### Step 3: Check the index mapping

```
GET /products/_mapping
```

Look at the `embedding` field. What `type`, `dims`, and `similarity` are set? Is any quantization (`int8_hnsw`) configured?

### Step 4: Check the HNSW graph memory usage

```
GET /_cat/segments/products?v&h=index,shard,segment,docs.count,size,memory
```

### Step 5: Check for GC pressure

```
GET /_nodes/stats/jvm?pretty&filter_path=nodes.*.jvm.gc
```

Look at `collection_count` and `collection_time_in_millis` for the old-gen collector. Frequent old-gen GC is a memory pressure indicator.

### Step 6: Check cluster health

```
GET /_cluster/health?pretty
```

Are there any `initializing_shards` or `relocating_shards` from node instability?

---

## The Fix

Reindex with quantized vectors (`int8_hnsw`) and ensure circuit breakers are correctly configured.

<details>
<summary>Hint: Understand quantization impact</summary>

A 768-dim `float` vector = 768 × 4 bytes = 3,072 bytes per document.
1M documents × 3,072 bytes = ~3 GB just for raw vectors, before the HNSW graph overhead.

Switching to `int8_hnsw` quantizes each dimension to 1 byte:
768-dim `int8` = 768 × 1 byte = 768 bytes per document.
1M documents × 768 bytes = ~768 MB — a 4× reduction.

Search accuracy is minimally impacted (typically 95–99% recall).

</details>

<details>
<summary>Hint: Create a quantized replacement index</summary>

```
PUT /products-v2
{
  "mappings": {
    "properties": {
      "@timestamp": { "type": "date" },
      "product_id": { "type": "keyword" },
      "name":       { "type": "text" },
      "description":{ "type": "text" },
      "category":   { "type": "keyword" },
      "price":      { "type": "float" },
      "embedding": {
        "type": "dense_vector",
        "dims": 768,
        "index": true,
        "similarity": "cosine",
        "index_options": {
          "type": "int8_hnsw",
          "m": 16,
          "ef_construction": 100
        }
      }
    }
  }
}
```

</details>

<details>
<summary>Hint: Fix circuit breaker configuration</summary>

Ensure circuit breakers are enabled and sized appropriately:

```
PUT /_cluster/settings
{
  "persistent": {
    "indices.breaker.fielddata.limit": "40%",
    "indices.breaker.request.limit": "40%",
    "indices.breaker.total.limit": "70%"
  }
}
```

Do NOT disable circuit breakers — they prevent OOM crashes. If they're tripping, reduce memory usage instead.

</details>

<details>
<summary>Full solution</summary>

1. Create `products-v2` with `int8_hnsw` quantization
2. Reindex: `POST /_reindex { "source": {"index": "products"}, "dest": {"index": "products-v2"} }`
3. Verify heap pressure drops after reindex completes
4. Ensure circuit breakers are enabled (do not disable them)
5. Monitor with `GET /_cat/nodes?v&h=name,heap.percent` until stable

</details>

---

## Validation Criteria

1. ✅ All nodes have **heap usage ≤ 50%**
2. ✅ **Circuit breakers are enabled** (fielddata limit > 0)
3. ✅ Cluster health is **GREEN**

---

## Key Takeaways

- **768-dim float vectors are large** — 3 GB/million documents before HNSW graph overhead
- **`int8_hnsw` quantization** — 4× memory reduction with minimal recall impact; use it for production
- **Circuit breakers protect against OOM** — if they trip, reduce memory usage, not the breaker limits
- **Heap is precious** — Elasticsearch shares heap between query caches, field data, indexing buffers, and vector graphs; size them carefully
- **Test at production scale** — vector search behavior at 10k documents is completely different from 1M+

---

**Next**: [Exercise 5 — The Noisy Neighbor](./ex05-noisy-neighbor.md)
