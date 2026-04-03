"""Main FastAPI application entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import structlog

logger = structlog.get_logger()

app = FastAPI(
    title="Chaos Training Platform API",
    description="REST API for Elastic chaos engineering training exercises",
    version="0.1.0",
    redirect_slashes=False,
)

# CORS middleware for React frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
        "http://frontend:3000",  # Docker service
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup_event():
    """Initialize services on startup."""
    logger.info("chaos_platform_starting", version="0.1.0")
    from chaos_platform.utils.state import get_state_manager
    get_state_manager()  # Initializes DB schema on first call
    logger.info("database_initialized")


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    logger.info("chaos_platform_shutting_down")


@app.get("/")
async def root():
    """Root endpoint - health check."""
    return {
        "service": "chaos-training-platform",
        "version": "0.1.0",
        "status": "healthy",
    }


@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy"}


# API routers
from chaos_platform.api import exercises, clusters, settings, progress

app.include_router(exercises.router, prefix="/api/exercises", tags=["exercises"])
app.include_router(clusters.router, prefix="/api/clusters", tags=["clusters"])
app.include_router(settings.router, prefix="/api/settings", tags=["settings"])
app.include_router(progress.router, prefix="/api/progress", tags=["progress"])
