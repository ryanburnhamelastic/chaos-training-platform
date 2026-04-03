# Elastic Chaos Engineering Training Platform

Hands-on chaos engineering exercises for Elastic customer architects. Diagnose and fix real Elasticsearch operational issues on live Elastic Cloud clusters — no mocked data, no sandboxes, just real broken clusters.

## TL;DR

```bash
git clone <repo-url> && cd chaos-training-platform
make setup
make run
```

The browser opens automatically at http://localhost:3000. Enter your Elastic Cloud API key when prompted.

## How It Works

Each exercise follows a two-phase flow:

1. **Start Exercise** — provisions a real Elastic Cloud cluster (~5-10 min). Cluster credentials appear immediately.
2. **💥 Break It** — injects the chaos scenario: creates problematic indices, floods the cluster with millions of documents using parallel bulk workers, and starts a continuous background write load (simulating a Rally track) so the problem is visible in real time.
3. **Diagnose & Fix** — use Kibana Dev Tools or the ES API to investigate and fix the misconfiguration.
4. **Validate Solution** — automated checks confirm your fix is correct.
5. **Cleanup** — cluster deleted automatically or on demand.

The background write load continues throughout the exercise so you can observe improvements as you apply fixes — just like a real production environment under load.

## Prerequisites

- **Python 3.10+** and **Node.js 18+**
- **Elastic Cloud account** with API key ([cloud.elastic.co](https://cloud.elastic.co))
- **$5-15 budget** per exercise (clusters auto-delete after 4 hours)
- Basic Elasticsearch knowledge

## Quick Start

### 1. Setup

```bash
git clone <repo-url>
cd chaos-training-platform
make setup
```

### 2. Run

```bash
make run
```

This starts the backend (port 8000) and frontend (port 3000) and opens your browser.

### 3. Configure API Key (first time)

1. Visit http://localhost:3000 → click **Get Started**
2. Get your API key from: https://cloud.elastic.co/deployment-features/keys
3. Paste it in and click **Save Configuration**

Your key is stored in `~/.chaos-platform/state.db` and never leaves your machine.

### 4. Run an Exercise

1. Browse the exercise catalog
2. Pick an exercise (start with **The Overloaded Log Node** — beginner)
3. Click **Start Exercise** — cluster provisions in the background (~5-10 min)
4. When ready, click **💥 Break It** — chaos injection starts (5M docs + continuous load)
5. Use the Kibana URL shown to connect to Dev Tools
6. Diagnose the issue, apply your fix
7. Click **Validate Solution** — get instant feedback
8. Use progressive hints if stuck

### 5. Stop

```bash
# Ctrl+C in the terminal, or:
make stop
```

## Available Exercises

### 1. The Overloaded Log Node ✅ — Beginner (30 min)

A high-volume logging cluster ingesting from 15 microservices. One node is pinned at 100% CPU with a backed-up write queue. The other two nodes sit idle. The cluster is green. Something about the index configuration is causing all write traffic to funnel through a single node.

**What you'll learn:** Shard strategy for write-heavy workloads, the `num_shards = hot_nodes / 2` formula, `total_shards_per_node` constraint, `_reindex` as the migration path.

---

### 2. The Index Explosion ✅ — Intermediate (45 min)

An ILM-managed logging cluster is creating a new index every hour instead of rolling over on size or document count. After 48 hours you have 500+ indices. Cluster state is ballooning, master node overhead is climbing, and operations across the cluster are slowing down.

**What you'll learn:** ILM policy design (max_size + max_docs conditions), rollover trigger mechanics, how cluster state size affects master node performance.

---

### 3. The Master Under Siege ✅ — Advanced (60 min)

A cluster under heavy write load is also experiencing a storm of index creates and deletes. Pending cluster tasks are queuing faster than the master can process them. Bulk operations are rejecting, searches are timing out, and `_cat/pending_tasks` is growing unbounded.

**What you'll learn:** Master node contention, cluster state write serialization, index churn pathology, how to detect and stop metadata storms.

---

### 4. The Vector Search Meltdown ✅ — Advanced (60 min)

A vector search application was performing well at 10k documents. Now at 1M+ dense-vector embeddings the kNN queries are timing out, field data circuit breakers are tripping, and heap pressure is climbing. Nodes are near OOM.

**What you'll learn:** Dense vector memory requirements, HNSW graph sizing, circuit breaker configuration, heap vs off-heap memory for vector search.

---

### 5. The Noisy Neighbor ✅ — Advanced (75 min)

A multi-tenant logging cluster hosts three tenants — A, B, and C. Tenant A is a firehose. Tenants B and C are getting inconsistent indexing and search performance despite being on the same hardware. The problem disappears when Tenant A is idle.

**What you'll learn:** Index-level resource isolation, `routing.allocation.total_shards_per_node`, index priority, shard allocation filtering for multi-tenant clusters.

---

## Architecture

```
┌─────────────────────┐
│  React Frontend     │  Port 3000
│  (Vite + Tailwind)  │
└──────────┬──────────┘
           │ HTTP/REST
┌──────────▼──────────┐
│  Python Backend     │  Port 8000
│  (FastAPI)          │
│                     │
│  ┌───────────────┐  │
│  │ Background    │  │  ← Continuous write load
│  │ Log Writers   │  │    (per-cluster, async workers)
│  └───────────────┘  │
└──────────┬──────────┘
           │
    ┌──────┴──────┐
    │             │
    ▼             ▼
┌─────────┐  ┌─────────┐
│ Elastic │  │ SQLite  │
│ Cloud   │  │ State   │
└─────────┘  └─────────┘
```

**Backend** (`backend/`): FastAPI + Python 3.10+
- `core/cluster_manager.py` — Elastic Cloud v1 API (create/delete/status)
- `core/exercise_engine.py` — Two-phase exercise orchestration
- `core/data_generator.py` — Faker + bulk indexing (logs, user events, vectors)
- `core/continuous_writer.py` — Sustained background write load per cluster
- `core/validator.py` — Automated solution validation checks
- `exercises/ex0[1-5]_*.py` — One file per exercise
- `utils/state.py` — SQLite persistence (clusters, progress, attempts)

**Frontend** (`frontend/`): React 19 + TypeScript + Tailwind CSS
- Exercise catalog, two-phase control panel, live cluster status
- ReactMarkdown for exercise instructions (with `<details>` hint blocks)
- Progress polling during cluster provisioning and chaos injection

## Project Structure

```
chaos-training-platform/
├── backend/
│   ├── chaos_platform/
│   │   ├── api/
│   │   │   ├── main.py           # FastAPI app, CORS, lifespan
│   │   │   ├── exercises.py      # Exercise endpoints (start, setup, validate, status)
│   │   │   └── clusters.py       # Cluster endpoints
│   │   ├── core/
│   │   │   ├── cluster_manager.py    # EC API client
│   │   │   ├── exercise_engine.py    # Orchestration
│   │   │   ├── data_generator.py     # Bulk data generation
│   │   │   ├── continuous_writer.py  # Background write load
│   │   │   └── validator.py          # Solution validation
│   │   ├── exercises/
│   │   │   ├── ex01_shard_hotspot.py
│   │   │   ├── ex02_ilm_explosion.py
│   │   │   ├── ex03_master_contention.py
│   │   │   ├── ex04_page_cache_starvation.py
│   │   │   └── ex05_noisy_neighbor.py
│   │   ├── models/
│   │   └── utils/
│   │       └── state.py              # SQLite state manager
│   └── pyproject.toml
│
├── frontend/
│   └── src/
│       ├── pages/
│       │   ├── ExerciseView.tsx      # Two-phase control panel
│       │   ├── ExerciseList.tsx
│       │   ├── Home.tsx
│       │   └── Setup.tsx
│       ├── components/
│       ├── api/client.ts
│       └── types/index.ts
│
├── docs/
│   └── exercises/                    # Per-exercise reference docs
│
├── Makefile
└── README.md
```

## Cost Control

- **Pre-creation cost estimate** shown before cluster starts
- **3-node clusters, 8 GB/node** — optimized for cost ($2-4/hr per exercise)
- **4-hour auto-timeout** — clusters self-destruct
- **Manual cleanup** — "Delete Cluster" button in UI
- **Emergency cleanup** — `scripts/cleanup-orphaned-clusters.py`

All clusters are tagged `chaos-training` and use the `aws-us-east-2` region by default.

## Development

```bash
# Backend only
cd backend && source venv/bin/activate && uvicorn chaos_platform.api.main:app --reload

# Frontend only
cd frontend && npm run dev

# Lint / format / type-check
cd backend && make lint && make format && make type-check
```

## Troubleshooting

**Backend won't start**
```bash
cd backend && source venv/bin/activate && pip install -e .
```

**Frontend won't start**
```bash
cd frontend && rm -rf node_modules && npm install
```

**Cluster creation fails**
- Verify API key is valid at https://cloud.elastic.co
- Check your org has quota for 3-node deployments in `aws-us-east-2`
- Check Elastic Cloud status: https://status.elastic.co

**Need to change API key**
- Visit http://localhost:3000/setup
- Or: `curl -X DELETE http://localhost:8000/api/settings/reset`

## Contributing

Internal Elastic tool. Issues and PRs welcome from the team.

## License

Apache 2.0
