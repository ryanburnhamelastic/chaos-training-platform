# Chaos Training Platform - Backend

Python FastAPI backend for the Elastic Chaos Engineering Training Platform.

## Implementation Status

### ✅ Phase 1: Foundation (COMPLETE)
- FastAPI server with CORS middleware
- Pydantic models for exercises, clusters, validation
- REST API structure with routers for exercises and clusters
- Basic health check endpoint

### ✅ Phase 2: Exercise 1 Infrastructure (COMPLETE)
- **StateManager** (`utils/state.py`) - SQLite persistence for clusters, exercises, validation attempts
- **ElasticCloudManager** (`core/cluster_manager.py`) - Elastic Cloud API integration
- **ChaosDataGenerator** (`core/data_generator.py`) - Faker-based data generation with bulk indexing
- **ExerciseValidator** (`core/validator.py`) - Reusable validation checks
- **Exercise01ShardHotspot** (`exercises/ex01_shard_hotspot.py`) - Complete single-shard exercise
- **ExerciseEngine** (`core/exercise_engine.py`) - Orchestrates exercise lifecycle
- **API Endpoints** - All endpoints wired to real implementations:
  - `POST /api/exercises/{id}/start` - Create cluster and setup exercise
  - `GET /api/exercises/{id}/status` - Get exercise status
  - `POST /api/exercises/{id}/validate` - Validate student solution
  - `GET /api/exercises/{id}/hints` - Get progressive hints
  - `GET /api/exercises/{id}/instructions` - Get exercise instructions
  - `DELETE /api/exercises/{id}` - Stop exercise and cleanup
  - `GET /api/clusters` - List active clusters
  - `GET /api/clusters/{id}` - Get cluster details
  - `DELETE /api/clusters/{id}` - Delete cluster
  - `GET /api/clusters/cost/summary` - Cost tracking

### 🚧 Phase 3: Testing & Polish (IN PROGRESS)
- End-to-end testing with real Elastic Cloud clusters
- Cost control and automatic cleanup
- Error handling improvements
- Frontend integration testing

### 📋 Phase 4: Additional Exercises (TODO)
- Exercise 2: ILM Explosion
- Exercise 3: Master Node Contention

## Configuration

Create a `.env` file in the project root (not in backend/) with:

```bash
# Elastic Cloud API Key (required)
EC_API_KEY=your_api_key_here

# Elastic Cloud Base URL (optional, defaults to https://api.elastic-cloud.com)
EC_BASE_URL=https://api.elastic-cloud.com
```

Get your API key from: https://cloud.elastic.co/deployment-features/keys

## Development

```bash
# Install dependencies
make install-dev

# Start development server
make start-dev

# Run tests
make test

# Code quality
make format
make lint
make type-check
```

## API Documentation

Once running, visit:
- API Docs: http://localhost:8000/docs
- Health Check: http://localhost:8000/api/health
