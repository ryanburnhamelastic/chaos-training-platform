# Elastic Chaos Engineering Training Platform

Hands-on chaos engineering exercises for Elastic customer architects. Learn to diagnose and fix real Elasticsearch operational issues by working with live clusters.

## TL;DR

```bash
# Clone, setup, and run in 3 commands:
git clone <repo-url> && cd chaos-training-platform
make setup
make run
```

The browser opens automatically. Enter your Elastic Cloud API key when prompted.

## Overview

This platform provides interactive exercises that teach you how to:
- Identify and resolve shard allocation bottlenecks
- Fix ILM policy misconfigurations
- Diagnose master node contention
- Optimize cluster performance
- Apply Elasticsearch operational best practices

Each exercise:
1. Creates a real Elastic Cloud cluster
2. Applies a specific misconfiguration
3. Guides you through diagnosis and fixing
4. Validates your solution
5. Auto-cleans up after completion

## Prerequisites

- **Python 3.10+** and **Node.js 18+**
- **Elastic Cloud account** (sign up at [cloud.elastic.co](https://cloud.elastic.co))
- **$10-20 budget** for exercises (clusters auto-delete after 4 hours)
- Basic Elasticsearch knowledge

## Quick Start

### 1. Clone and Setup

```bash
git clone <repo-url>
cd chaos-training-platform
make setup
```

### 2. Run the Platform

```bash
make run
```

That's it! This single command:
- ✅ Starts the backend (port 8000)
- ✅ Starts the frontend (port 3000)
- ✅ Opens your browser automatically
- ✅ Shows you all the URLs

### 3. Configure API Key (First Time)

1. The browser will open automatically to http://localhost:3000
2. Click "Get Started" - you'll see the setup page
3. Get your API key from: https://cloud.elastic.co/deployment-features/keys
4. Paste it into the form and click "Save Configuration"
5. The app verifies and securely stores your key locally

**Note**: Your API key is stored in `~/.chaos-platform/state.db` and never sent to third parties.

### 4. Start First Exercise

1. Browse the exercise catalog
2. Choose "Single-Shard Hotspot" (beginner)
3. Click "Start Exercise"
4. Wait 5-10 minutes for cluster creation ☕
5. Use Kibana Dev Tools to diagnose and fix the issue
6. Click "Validate Solution" to check your work
7. Get progressive hints if you're stuck

### 5. Stop the Platform

```bash
# Press Ctrl+C in the terminal
# Or run:
make stop
```

## Available Exercises

### 1. The Unbalanced Cluster (Beginner) ✅
**Duration**: 30 minutes
**Status**: Ready to play

Your e-commerce cluster is slow despite having multiple nodes. One node is maxed out while others sit idle. Can you figure out why?

### 2. The Growing Cluster State (Intermediate) 🚧
**Duration**: 45 minutes
**Status**: Coming soon

Your logging cluster is creating hundreds of tiny indices. Cluster state is growing rapidly and operations are slowing down.

### 3. The Overworked Coordinator (Advanced) 🚧
**Duration**: 60 minutes
**Status**: Coming soon

Your cluster is experiencing slow operations and high pending task counts. Something is overwhelming a critical component.

### 4. The Memory Mystery (Advanced) 🚧
**Duration**: 60 minutes
**Status**: Coming soon

Your vector search application is experiencing severe performance degradation. Response times are increasing and queries are timing out.

### 5. The Unpredictable Performance (Advanced) 🚧
**Duration**: 75 minutes
**Status**: Coming soon

Your multi-tenant cluster has inconsistent performance. Some tenants experience slowdowns at seemingly random times.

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

## Development

### Backend Only
```bash
cd backend
source venv/bin/activate
make start-dev
```

### Frontend Only
```bash
cd frontend
npm run dev
```

### Run Tests
```bash
make test
```

### Code Quality
```bash
cd backend
make lint        # Check code style
make format      # Auto-format code
make type-check  # Run mypy
```

## Project Structure

```
chaos-training-platform/
├── backend/              # Python FastAPI backend
│   ├── chaos_platform/
│   │   ├── api/         # REST endpoints
│   │   ├── core/        # Business logic
│   │   ├── exercises/   # Exercise implementations
│   │   ├── models/      # Pydantic models
│   │   └── utils/       # Utilities
│   └── tests/
│
├── frontend/            # React TypeScript frontend
│   └── src/
│       ├── pages/       # Page components
│       ├── components/  # Reusable components
│       ├── api/         # Backend API client
│       └── types/       # TypeScript types
│
├── docs/                # Documentation
├── scripts/             # Setup and utility scripts
└── .env                 # Configuration (create from .env.example)
```

## Cost Control & Safety

- **Pre-creation cost estimate** shown before cluster creation
- **4-hour timeout**: Clusters auto-delete after 4 hours
- **Manual cleanup**: Use "Delete Cluster" button in UI
- **Emergency cleanup**: See `scripts/cleanup-orphaned-clusters.py`
- **Cost tracking**: View estimated costs in UI

## Troubleshooting

### Backend won't start
```bash
cd backend
source venv/bin/activate
pip install -e .
```

### Frontend won't start
```bash
cd frontend
rm -rf node_modules
npm install
```

### Can't connect to backend
- Check backend is running: http://localhost:8000/api/health
- Check no other service is using port 8000
- Restart: `make stop && make start`

### Cluster creation fails
- Verify Elastic Cloud API key is valid (test at https://cloud.elastic.co)
- Check Elastic Cloud org has sufficient quota
- Check Elastic Cloud status: https://status.elastic.co
- Try deleting and re-entering your API key via "Setup" page

### Need to change API key
1. Visit http://localhost:3000/setup
2. Or reset via API: `curl -X DELETE http://localhost:8000/api/settings/reset`
3. Enter new API key

## Contributing

This is an internal Elastic tool. For issues or feature requests, contact the Elastic Tools team.

## License

Apache 2.0
