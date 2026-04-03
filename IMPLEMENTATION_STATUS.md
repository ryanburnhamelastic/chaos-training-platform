# Implementation Status

All 5 exercises are complete and production-ready. The platform is fully functional end-to-end.

## Status: ✅ Complete

---

## Core Infrastructure ✅

| Component | Status | Notes |
|-----------|--------|-------|
| FastAPI backend | ✅ | Port 8000, CORS, lifespan |
| React frontend | ✅ | Port 3000, Vite + Tailwind |
| SQLite state | ✅ | Clusters, progress, validation attempts |
| Elastic Cloud API client | ✅ | Create/delete/status via EC REST API v1 |
| Two-phase exercise flow | ✅ | Provision → Inject separately |
| Background write load | ✅ | ContinuousLogWriter, per-cluster registry |
| Bulk data generation | ✅ | Faker, asyncio.to_thread, parallel workers |
| Automated validation | ✅ | Per-exercise checks with severity levels |
| Progressive hints | ✅ | Attempt-gated, 5 levels per exercise |
| Cost estimation | ✅ | Pre-creation estimate shown in UI |
| Cluster auto-cleanup | ✅ | Stop writers + delete EC deployment |

---

## Exercises ✅

### Exercise 1 — The Overloaded Log Node (Beginner)
- **Cluster**: 3 nodes, 8 GB/node, 3 AZs
- **Problem**: Single-shard log index; all writes funnel through one node
- **Data**: 5M ECS log documents, 16 parallel bulk workers
- **Continuous load**: 5,000 docs/sec, 8 workers
- **Validation**: shard count (3–6), shard distribution, node utilization, cluster green

### Exercise 2 — The Index Explosion (Intermediate)
- **Cluster**: 3 nodes, 8 GB/node
- **Problem**: ILM policy with only `max_age: 1h`; rolls over every hour → 500+ indices
- **Data**: 3M log documents across 16 workers
- **Continuous load**: 3,000 docs/sec, 6 workers
- **Validation**: ILM has size condition, ILM has docs condition, index count ≤20, cluster green

### Exercise 3 — The Master Under Siege (Advanced)
- **Cluster**: 3 nodes, 8 GB/node
- **Problem**: Concurrent index churn (create/delete storm) + heavy write load → master contention
- **Data**: 3M log documents + parallel index churn during setup
- **Continuous load**: 4,000 docs/sec, 8 workers
- **Validation**: pending tasks ≤5, shards/node ≤200, cluster green

### Exercise 4 — The Vector Search Meltdown (Advanced)
- **Cluster**: 3 nodes, 8 GB/node
- **Problem**: 1M+ 768-dim dense vector embeddings; HNSW graph blows heap, circuit breakers trip
- **Data**: 1M vector documents (768-dim float embeddings), 8 workers
- **Continuous load**: 500 docs/sec, 4 workers
- **Validation**: heap ≤50%, circuit breakers enabled, cluster green

### Exercise 5 — The Noisy Neighbor (Advanced)
- **Cluster**: 3 nodes, 8 GB/node
- **Problem**: Tenant A monopolizes write throughput; Tenants B/C starved of resources
- **Data**: 3M docs to tenant-a (14 workers), 200K each to tenant-b/c
- **Continuous load**: 5,000 docs/sec to tenant-a, 12 workers
- **Validation**: `total_shards_per_node` on tenant-a, `index.priority` on tenant-b/c

---

## API Endpoints ✅

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/health` | Health check |
| GET | `/api/exercises` | List all exercises |
| GET | `/api/exercises/{id}` | Exercise detail |
| POST | `/api/exercises/{id}/start` | Provision cluster |
| POST | `/api/exercises/{id}/setup` | Inject chaos (background) |
| GET | `/api/exercises/{id}/status` | Exercise + cluster status |
| POST | `/api/exercises/{id}/validate` | Run validation checks |
| GET | `/api/exercises/{id}/hints` | Get hint for attempt N |
| GET | `/api/exercises/{id}/instructions` | Markdown instructions |
| GET | `/api/clusters` | List clusters |
| DELETE | `/api/clusters/{id}` | Delete cluster |
| GET | `/api/cost/summary` | Cost summary |
| GET | `/api/settings` | Read settings |
| POST | `/api/settings` | Save EC API key |
| DELETE | `/api/settings/reset` | Clear settings |

---

## Key Implementation Details

### EC API v1 Schema Difference
The CREATE response returns `resources` as a **list** of `{kind, credentials, ...}` objects.
The GET response returns `resources` as a **dict** keyed by type (`elasticsearch`, `kibana`).
Password is extracted from the CREATE response list — it is **only returned at creation time**.

### Cluster Sizing
`aws-cpu-optimized-faster-warm-arm` template on `aws.es.datahot.c8gd` instances.
Valid discrete sizes: 1024, 2048, 4096, 8192, 15360, 30720, 61440 MB.
All exercises use 8192 MB (8 GB) per node × 3 nodes = 24 GB total.
Dedicated masters disabled via `dedicated_masters_threshold: 6`.

### Two-Phase Flow
`POST /start` provisions the EC deployment (async, ~5-10 min, polled by frontend).
`POST /setup` runs chaos injection in a FastAPI `BackgroundTask` (returns immediately).
Frontend polls `setup_status` field: `pending → setting_up → ready | failed`.

### Background Write Load
`ContinuousLogWriter` spawns N asyncio workers, each firing 1000-doc bulk batches via `asyncio.to_thread`.
Writers are registered in a module-level dict keyed by `cluster_id`.
`cleanup_exercise` stops all writers before deleting the EC deployment.
