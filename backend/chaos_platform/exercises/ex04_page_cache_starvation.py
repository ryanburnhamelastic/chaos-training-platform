"""Exercise 4: The Memory Mystery (Page Cache Starvation)

A vector search application runs on nodes with default JVM heap settings. The HNSW
graph for 768-dimensional embeddings cannot stay in the OS page cache because the
heap is consuming too large a share of available RAM. Vector queries that should
return in milliseconds take seconds or time out entirely.
"""

from elasticsearch import Elasticsearch, helpers
from typing import Dict, Any
import asyncio
import random
import structlog

from chaos_platform.core.cluster_manager import DeploymentConfig
from chaos_platform.core.data_generator import ChaosDataGenerator
from chaos_platform.core.validator import ExerciseValidator
from chaos_platform.models.exercise import ValidationResult

logger = structlog.get_logger()


class Exercise04PageCacheStarvation:
    """Exercise 4: The Memory Mystery (Page Cache Starvation)."""

    ID = "ex04_page_cache_starvation"
    TITLE = "The Memory Mystery"
    DIFFICULTY = "advanced"
    ESTIMATED_DURATION_MINUTES = 60

    # 3 nodes, 1 per AZ, 8 GB each — plenty of RAM if allocated correctly.
    # The problem is that the default heap ratio leaves too little for page cache.
    CLUSTER_CONFIG = DeploymentConfig(
        name="chaos-ex04-page-cache",
        version="9.3.2",
        region="aws-us-east-2",
        hot_tier_size_mb=8192,   # 8 GB per node
        hot_tier_nodes=3,
        zone_count=3,
    )

    # Dense-vector index with 768-dim HNSW embeddings (BERT / sentence-transformer size).
    INDEX_NAME = "product-vectors"
    INDEX_SETTINGS = {
        "number_of_shards": 3,
        "number_of_replicas": 1,
        "refresh_interval": "10s",
    }

    INDEX_MAPPINGS = {
        "properties": {
            "@timestamp": {"type": "date"},
            "product_id": {"type": "keyword"},
            "name": {"type": "text"},
            "description": {"type": "text"},
            "category": {"type": "keyword"},
            "price": {"type": "float"},
            "embedding": {
                "type": "dense_vector",
                "dims": 768,
                "index": True,
                "similarity": "cosine",
            },
        }
    }

    # Vector workloads are write-heavy during ingest but the real symptom is
    # slow kNN search caused by page cache eviction. Use 8 workers at a moderate
    # rate so the HNSW graph files accumulate before the search phase begins.
    DATA_COUNT = 200_000          # 200K docs × 768 floats ≈ ~600 MB of raw vector data
    DATA_WORKERS = 8              # parallel bulk workers (heavy payload per doc)
    CONTINUOUS_WRITE_RATE = 500   # docs/sec — vectors are large, keep rate modest
    CONTINUOUS_WRITE_WORKERS = 4  # parallel workers for continuous load

    @classmethod
    def get_cluster_config(cls) -> DeploymentConfig:
        return cls.CLUSTER_CONFIG

    @classmethod
    async def setup(cls, es_client: Elasticsearch) -> Dict[str, Any]:
        """Create the dense-vector index and load documents containing real
        768-dimensional float embeddings to build an HNSW graph large enough
        to demonstrate page cache pressure."""
        logger.info("setup_exercise_04", index=cls.INDEX_NAME)

        generator = ChaosDataGenerator(es_client)

        # Step 1: Create the vector index with HNSW mapping.
        logger.info("creating_vector_index", dims=768)
        success = generator.create_index_with_settings(
            index=cls.INDEX_NAME,
            settings=cls.INDEX_SETTINGS,
            mappings=cls.INDEX_MAPPINGS,
        )
        if not success:
            return {"status": "failed", "error": "Failed to create vector index"}

        # Step 2: Flood from DATA_WORKERS parallel workers, each generating
        # actual 768-dim float vectors. We inline the vector generation here
        # because it is specific to this exercise (not a standard log entry).
        per_worker = cls.DATA_COUNT // cls.DATA_WORKERS
        logger.info(
            "flooding_vector_index",
            total=cls.DATA_COUNT,
            workers=cls.DATA_WORKERS,
            per_worker=per_worker,
            dims=768,
        )

        categories = [
            "Electronics", "Clothing", "Home & Garden",
            "Sports", "Books", "Toys", "Beauty", "Automotive",
        ]

        def _generate_vector_doc() -> dict:
            """Generate a single product document with a random 768-dim embedding."""
            return {
                "@timestamp": "2024-01-01T00:00:00Z",
                "product_id": f"prod_{random.randint(1, 1_000_000)}",
                "name": f"Product {random.randint(1, 100_000)}",
                "description": "A product description for vector similarity search.",
                "category": random.choice(categories),
                "price": round(random.uniform(5.0, 999.99), 2),
                "embedding": [random.uniform(-1.0, 1.0) for _ in range(768)],
            }

        def _bulk_vector_worker(count: int) -> int:
            """Synchronous bulk-indexing worker for vector documents."""
            indexed = 0

            def _actions():
                for _ in range(count):
                    yield {
                        "_index": cls.INDEX_NAME,
                        "_source": _generate_vector_doc(),
                    }

            try:
                for success, info in helpers.streaming_bulk(
                    es_client,
                    _actions(),
                    chunk_size=100,   # small chunks — each doc is ~12 KB of vector data
                    raise_on_error=False,
                ):
                    if success:
                        indexed += 1
                    else:
                        logger.error("vector_indexing_failed", info=info)
            except Exception as e:
                logger.error("vector_bulk_worker_error", error=str(e))
            return indexed

        results = await asyncio.gather(*[
            asyncio.to_thread(_bulk_vector_worker, per_worker)
            for _ in range(cls.DATA_WORKERS)
        ])
        indexed = sum(results)

        # Step 3: Force a merge to compact HNSW segments so page cache pressure
        # is concentrated rather than spread across many small segment files.
        logger.info("force_merging_vector_index")
        try:
            es_client.indices.forcemerge(index=cls.INDEX_NAME, max_num_segments=1, wait_for_completion=False)
        except Exception as e:
            logger.warning("forcemerge_failed", error=str(e))

        # Step 4: Capture memory stats to expose the problem to the student.
        try:
            node_stats = es_client.nodes.stats(metric="jvm,os")
            first_node = next(iter(node_stats["nodes"].values()), {})
            total_ram_bytes = first_node.get("os", {}).get("mem", {}).get("total_in_bytes", 0)
            heap_max_bytes = first_node.get("jvm", {}).get("mem", {}).get("heap_max_in_bytes", 0)
            total_ram_gb = total_ram_bytes / (1024 ** 3)
            heap_gb = heap_max_bytes / (1024 ** 3)
            heap_pct = (heap_max_bytes / total_ram_bytes * 100) if total_ram_bytes else 0
            logger.info(
                "memory_stats",
                total_ram_gb=round(total_ram_gb, 1),
                heap_gb=round(heap_gb, 1),
                heap_pct=round(heap_pct, 1),
            )
        except Exception as e:
            logger.error("failed_to_get_memory_stats", error=str(e))
            total_ram_gb = 0.0
            heap_gb = 0.0
            heap_pct = 0.0

        stats = generator.get_index_stats(cls.INDEX_NAME)

        logger.info(
            "exercise_04_setup_complete",
            indexed=indexed,
            total_ram_gb=total_ram_gb,
            heap_pct=heap_pct,
            stats=stats,
        )

        return {
            "status": "ready",
            "indexed_docs": indexed,
            "index_name": cls.INDEX_NAME,
            "total_ram_gb": round(total_ram_gb, 1),
            "heap_pct": round(heap_pct, 1),
            "stats": stats,
        }

    @classmethod
    async def validate(cls, es_client: Elasticsearch) -> ValidationResult:
        """
        Validate the fix.

        Checks:
        1. Each node has >= 8 GB total RAM (prerequisite for the 50/50 split)
        2. JVM heap is <= 50% of total node RAM (leaves room for page cache)
        3. Field data circuit breaker is enabled (protects against runaway aggregations)
        4. Cluster health is green
        """
        logger.info("validating_exercise_04")

        validator = ExerciseValidator(es_client)

        checks = [
            await validator.check_node_memory(min_gb=8),
            await validator.check_heap_configuration(),
            await validator.check_circuit_breakers_enabled(),
            await validator.check_cluster_health(expected_status="green"),
        ]

        result = validator.create_validation_result(checks)

        logger.info(
            "exercise_04_validation_complete",
            passed=result.passed,
            checks_passed=result.passed_count,
            checks_total=result.total_count,
        )

        return result

    @classmethod
    def get_hints(cls, attempt: int) -> str:
        hints = [
            # Attempt 1
            "Start by looking at how memory is allocated across your nodes:\n"
            "GET /_nodes/stats/jvm,os?filter_path=nodes.*.name,nodes.*.os.mem,nodes.*.jvm.mem",
            # Attempt 2
            "Calculate the page cache budget: Total RAM - JVM heap - OS overhead (~512 MB) "
            "= page cache available. For a 768-dim HNSW index with 200K vectors, the HNSW "
            "graph alone is roughly 200_000 × 768 × 4 bytes × 1.3 overhead ≈ 800 MB per shard. "
            "With 3 primary shards that is 2.4 GB of vector graph that must fit in page cache. "
            "How much page cache do your nodes have right now?",
            # Attempt 3
            "The 50/50 rule: JVM heap should be at most 50% of node RAM. Elasticsearch uses "
            "the OS page cache (the other 50%) for all Lucene file I/O — including the HNSW "
            "vector graph. If heap is 75% or more of RAM, the OS has less than 25% for page "
            "cache and will constantly evict hot HNSW segments, forcing disk reads on every "
            "kNN query. Check what fraction of RAM is heap:\n"
            "GET /_nodes/stats/jvm,os?filter_path=nodes.*.jvm.mem.heap_max_in_bytes,nodes.*.os.mem.total_in_bytes",
            # Attempt 4
            "To fix the heap ratio on Elastic Cloud, edit the node JVM settings via the "
            "deployment edit page and set -Xms / -Xmx to 50% of node RAM "
            "(e.g., 4 GB heap on an 8 GB node). Alternatively resize the deployment to a "
            "larger instance type — more total RAM gives proportionally more page cache "
            "even with the same heap ratio. After resizing, verify:\n"
            "GET /_nodes/stats/jvm,os?filter_path=nodes.*.jvm.mem.heap_max_in_bytes,nodes.*.os.mem.total_in_bytes",
            # Attempt 5+
            "Solution:\n"
            "1. Check current heap vs RAM:\n"
            "   GET /_nodes/stats/jvm,os\n"
            "2. For each node, JVM heap should be <= 50% of total RAM:\n"
            "   8 GB node → 4 GB heap maximum\n"
            "3. On Elastic Cloud: Deployment → Edit → Elasticsearch → JVM settings\n"
            "   Set -Xms4g -Xmx4g for an 8 GB node\n"
            "4. Alternatively scale nodes up: 8 GB → 16 GB gives 8 GB heap + 8 GB page cache\n"
            "5. Verify heap ratio after change:\n"
            "   heap_pct = heap_max_in_bytes / total_in_bytes × 100  →  must be <= 50%\n"
            "6. Confirm circuit breakers are active:\n"
            "   GET /_nodes/stats/breaker",
        ]
        idx = min(attempt - 1, len(hints) - 1)
        return hints[idx]

    @classmethod
    def get_instructions(cls) -> str:
        """Get exercise instructions in Markdown format."""
        return """
# Exercise 4: The Memory Mystery

## Scenario

Your team has built a product recommendation engine powered by vector similarity search.
The application encodes product descriptions into 768-dimensional embeddings using a
sentence-transformer model and stores them in Elasticsearch with HNSW indexing. Searches
look like:

```
POST /product-vectors/_search
{
  "knn": {
    "field": "embedding",
    "query_vector": [...768 floats...],
    "k": 10,
    "num_candidates": 100
  }
}
```

During development and in staging (a single 32 GB node) the kNN queries return in
20–50 ms. In production the cluster has three 8 GB nodes. After deploying to production
the queries suddenly take 2–8 seconds or return a 408 timeout.

The cluster is green. Disk utilisation is fine. There are no errors in the logs. JVM
heap looks normal at around 65% used. But every kNN query is slow.

Your job is to diagnose why kNN search is 100× slower in production than in staging
and fix the root cause.

---

## Background: Vector Search and Page Cache

### How HNSW works

Elasticsearch stores vector indices using the **Hierarchical Navigable Small World**
(HNSW) algorithm. When you index a document with an `embedding` field, Elasticsearch
builds a graph structure where each vector is connected to its nearest neighbours.
During kNN search, the algorithm traverses this graph starting from entry-point nodes
and greedy-walks towards the query vector.

The HNSW graph is stored as Lucene segment files on disk — specifically `.vec` and
`.vex` files in each shard directory. A 768-dim HNSW index with 200,000 vectors has
roughly:

```
raw storage  = 200_000 vectors × 768 dims × 4 bytes/float = 614 MB per shard
HNSW overhead = ~1.3× for graph connectivity structure
total per shard ≈ 800 MB
```

With 3 primary shards: **2.4 GB of HNSW graph data per node**.

### The page cache dependency

Lucene does not load its segment files into the JVM heap. Instead, it uses
`mmap` — it maps the segment files directly into virtual memory and lets the
**operating system page cache** (also called the filesystem cache or buffer cache)
keep the hot pages in RAM.

For kNN search to be fast, the HNSW graph nodes visited during traversal must
be resident in the page cache. If they are not, each node visit requires a disk
read — which is 10–1000× slower than a cache hit depending on whether the storage
is NVMe or spinning disk.

### The 50/50 rule

Elasticsearch's JVM heap and the OS page cache compete for the same physical RAM.
The critical rule is:

```
JVM heap <= 50% of total node RAM
```

The remaining 50% is available to the OS as page cache. Elasticsearch relies on
this page cache for all Lucene file I/O — including vector graphs, inverted index
postings, stored fields, and doc values.

On a **32 GB staging node** with heap at 16 GB:
- Page cache budget: 16 GB
- HNSW graph (3 shards): 2.4 GB
- 2.4 / 16 = **15% of page cache** → almost always warm → fast queries

On a **8 GB production node** with heap set to its default (~75% or 6 GB):
- Page cache budget: 2 GB (8 GB - 6 GB heap - 0.5 GB OS overhead)
- HNSW graph (3 shards): 2.4 GB
- **The graph does not fit.** The OS must constantly evict hot graph pages to
  make room for other I/O. Every kNN query causes cache misses and disk reads.

### Why heap above 50% is especially harmful for vectors

Text search is somewhat tolerant of page cache pressure because the inverted index
has a tiered access pattern — hot terms are accessed repeatedly and tend to stay warm.
The HNSW traversal pattern is different: during a kNN search, the algorithm visits
nodes spread across the graph in a non-sequential order. Every layer of the graph
can be accessed. The working set is large and unpredictable. There is no "hot term"
equivalent that can compensate for cache evictions.

### The 31 GB heap limit

JVM heap must stay below 32 GB to use **compressed ordinary object pointers** (CompressedOops).
Above 32 GB, each Java object reference grows from 4 bytes to 8 bytes, which roughly
doubles the per-object overhead. In practice this means a 32 GB heap wastes more
memory than a 31 GB heap and may perform worse.

The practical ceiling for Elasticsearch heap is **30–31 GB** regardless of node RAM.
For nodes larger than 64 GB, the surplus RAM above ~62 GB goes entirely to page cache.

---

## Investigation

### Step 1: Check node memory allocation

```
GET /_nodes/stats/jvm,os?filter_path=nodes.*.name,nodes.*.os.mem.total_in_bytes,nodes.*.jvm.mem.heap_max_in_bytes
```

For each node, calculate:
- Total RAM in GB: `os.mem.total_in_bytes / 1073741824`
- Heap max in GB: `jvm.mem.heap_max_in_bytes / 1073741824`
- Heap percentage: `heap_max / total_ram × 100`

If heap percentage is above 50%, the node has insufficient page cache for vector workloads.

### Step 2: Estimate the HNSW graph size

```
GET /_cat/segments/product-vectors?v&h=index,shard,segment,size,size.memory
```

Look for `.vec` and `.vex` segment components. Sum their sizes. This is the minimum
page cache footprint for the vector index. If this exceeds your page cache budget,
queries will be slow.

Also check the full index storage footprint:

```
GET /_cat/indices/product-vectors?v&h=index,pri,rep,docs.count,store.size,pri.store.size
```

### Step 3: Run a kNN query and observe latency

```
POST /product-vectors/_search
{
  "_source": ["product_id", "name", "category"],
  "knn": {
    "field": "embedding",
    "query_vector": [0.1, -0.2, 0.3, 0.05, -0.1, 0.4, -0.3, 0.2, 0.15, -0.05],
    "k": 5,
    "num_candidates": 50
  }
}
```

Note the `took` value. Under healthy page cache conditions with an 8 GB node and
correctly sized heap, kNN queries on 200K vectors should return in 20–100 ms.
If `took` is 2000+ ms, the HNSW graph is being read from disk on every query.

### Step 4: Check OS page cache directly

```
GET /_nodes/stats/os?filter_path=nodes.*.name,nodes.*.os.mem
```

Look at `os.mem.free_in_bytes` and `os.mem.used_in_bytes`. On a memory-starved node
you will see very low free memory and very high usage, with most usage attributed to
the JVM (not page cache). A healthy node should show significant page cache usage
even when heap is "full".

### Step 5: Look for GC pressure as a secondary indicator

```
GET /_nodes/stats/jvm?filter_path=nodes.*.name,nodes.*.jvm.gc.collectors
```

High heap occupancy often leads to frequent GC. Look at `old.collection_count` and
`old.collection_time_in_millis`. If the old-generation GC is running frequently
(more than once every few minutes), the heap is too large relative to what Lucene
actually needs, and the OS is being starved.

### Step 6: Confirm circuit breakers are active

```
GET /_nodes/stats/breaker?filter_path=nodes.*.name,nodes.*.breakers.fielddata
```

The field data circuit breaker should have a non-zero `limit_size_in_bytes`. This
protects against kNN aggregation queries that would load entire field values into heap.

---

## The Fix

Reduce the JVM heap allocation to free up page cache. The target is:

```
heap = min(50% of node RAM, 30 GB)
```

For an 8 GB node: `heap = min(4 GB, 30 GB) = 4 GB`.
This leaves 4 GB for the OS — enough for the 2.4 GB HNSW graph plus OS overhead.

<details>
<summary>Hint: Verify the heap-to-RAM ratio</summary>

```
GET /_nodes/stats/jvm,os?filter_path=nodes.*.name,nodes.*.jvm.mem.heap_max_in_bytes,nodes.*.os.mem.total_in_bytes
```

For each node:
- Divide `heap_max_in_bytes` by `total_in_bytes`
- Result must be <= 0.50 (50%)

If any node shows a ratio above 0.50, the heap is starving page cache.

</details>

<details>
<summary>Hint: Resize on Elastic Cloud</summary>

On Elastic Cloud the JVM heap is automatically set to 50% of the instance RAM.
The way to fix a memory starvation problem is therefore to **scale up the node size**
so that 50% of the larger RAM is still enough heap, while the other 50% provides
more page cache.

For a cluster currently on 8 GB nodes:
- Current: 4 GB heap + 4 GB page cache
- If HNSW graph > 3.5 GB → cache thrashing

Scale to 16 GB nodes:
- New: 8 GB heap + 8 GB page cache
- HNSW graph fits comfortably in 8 GB page cache

To resize on Elastic Cloud:
1. Go to your deployment → Edit
2. Under "Elasticsearch" → "Hot tier", change the node size from 8 GB to 16 GB
3. Save and apply

Elastic Cloud performs a rolling restart, keeping the cluster online during resize.

</details>

<details>
<summary>Hint: Verify after fix</summary>

After resizing, run the kNN query again:

```
POST /product-vectors/_search
{
  "_source": ["product_id", "name"],
  "knn": {
    "field": "embedding",
    "query_vector": [0.1, -0.2, 0.3, 0.05, -0.1, 0.4, -0.3, 0.2, 0.15, -0.05],
    "k": 5,
    "num_candidates": 50
  }
}
```

The `took` value should drop from seconds to milliseconds once the HNSW graph
is resident in page cache.

Also verify heap ratio:

```
GET /_nodes/stats/jvm,os?filter_path=nodes.*.jvm.mem.heap_max_in_bytes,nodes.*.os.mem.total_in_bytes
```

</details>

<details>
<summary>Full solution</summary>

1. Diagnose the problem — check heap vs RAM ratio:

```
GET /_nodes/stats/jvm,os?filter_path=nodes.*.name,nodes.*.os.mem.total_in_bytes,nodes.*.jvm.mem.heap_max_in_bytes
```

Calculate `heap_max / total_ram` for each node. Target: <= 50%.

2. Scale up nodes on Elastic Cloud:
   - 8 GB nodes → 16 GB nodes (or larger)
   - Elastic Cloud automatically sets heap to 50% of instance RAM

3. After scaling, verify the new heap ratio:

```
GET /_nodes/stats/jvm,os?filter_path=nodes.*.jvm.mem.heap_max_in_bytes,nodes.*.os.mem.total_in_bytes
```

4. Run a kNN search to confirm latency has improved:

```
POST /product-vectors/_search
{
  "knn": { "field": "embedding", "query_vector": [0.0, 0.1, ...], "k": 5, "num_candidates": 50 }
}
```

5. Confirm circuit breakers are active:

```
GET /_nodes/stats/breaker
```

6. Confirm cluster health:

```
GET /_cluster/health
```

</details>

---

## Success Criteria

✅ All nodes have >= 8 GB total RAM
✅ JVM heap on every node is <= 50% of total node RAM
✅ Field data circuit breaker is enabled (non-zero limit)
✅ Cluster health is GREEN

## Key Takeaways

- **Elasticsearch does not keep Lucene files in heap** — it uses OS page cache via mmap;
  heap and page cache compete for the same physical RAM
- **The 50/50 rule** — JVM heap should be at most 50% of node RAM; the rest is page cache
- **Vector HNSW graphs are large** — 200K vectors at 768 dims = ~800 MB per shard in page
  cache; three shards needs ~2.4 GB of available page cache for fast traversal
- **The 31 GB heap ceiling** — above 32 GB the JVM disables CompressedOops; for nodes
  larger than 64 GB, surplus RAM above ~62 GB goes entirely to page cache
- **Scale up, not out for vectors** — adding more smaller nodes does not increase per-node
  page cache; for HNSW workloads, larger nodes with more RAM per instance are more
  effective than many small nodes

---

**Estimated Time**: 60 minutes | **Difficulty**: Advanced
"""
