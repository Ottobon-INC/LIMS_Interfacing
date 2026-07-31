"""
FastAPI Application — Lab Analyzer Integration Platform
=========================================================
Entry point for the API service.

This process handles REST API requests ONLY.
The TCP listener service (analyzer_listener_service) runs as a SEPARATE process
sharing the same database — these are intentionally decoupled.

To run both together locally, use docker-compose or run them in separate terminals:
  Terminal 1: python -m analyzer_listener_service.main
  Terminal 2: uvicorn api_service.main:app --reload

The lifespan handler optionally starts the connection manager in-process
when running in single-process mode (for development / simple deployments).
Set ENABLE_INLINE_LISTENER=true to activate this mode.
"""

import logging
import os
from contextlib import asynccontextmanager

import structlog
import yaml
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api_service.db import init_db, close_db
from api_service.routers import analyzers as analyzers_router
from api_service.routers import samples as samples_router
from api_service.routers import raw_messages as raw_messages_router

# ------------------------------------------------------------------
# Structured JSON logging setup
# ------------------------------------------------------------------
structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.stdlib.add_log_level,
        structlog.processors.JSONRenderer(),
    ]
)
logging.basicConfig(level=os.getenv("LISTENER_LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

# ------------------------------------------------------------------
# Lifespan: startup + shutdown
# ------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize DB pool on startup. Optionally start inline listener."""
    logger.info("Lab Analyzer API starting up...")
    db_pool = await init_db()
    app.state.db_pool = db_pool

    # Optional: run the listener inline (single-process dev mode)
    connection_manager = None
    if os.getenv("ENABLE_INLINE_LISTENER", "false").lower() == "true":
        from analyzer_listener_service.connection_manager import (
            AnalyzerConnectionManager,
            AnalyzerConfig,
        )
        connection_manager = AnalyzerConnectionManager(db_pool)

        # Load analyzer configs from config.yaml
        try:
            with open("config.yaml", "r") as f:
                cfg = yaml.safe_load(f)
            analyzer_configs = [
                AnalyzerConfig(**a) for a in cfg.get("analyzers", [])
                if a.get("enabled", True)
            ]
            await connection_manager.start(analyzer_configs)
            logger.info(
                "Inline listener started",
                extra={"analyzer_count": len(analyzer_configs)},
            )
        except FileNotFoundError:
            logger.warning("config.yaml not found — no analyzers connected in inline mode")

    # Inject connection manager into analyzers router for live status
    if connection_manager:
        analyzers_router.set_connection_manager(connection_manager)

    yield   # App is running

    # Shutdown
    if connection_manager:
        await connection_manager.stop()
    await close_db()
    logger.info("Lab Analyzer API shut down cleanly")


# ------------------------------------------------------------------
# App initialization
# ------------------------------------------------------------------

app = FastAPI(
    title="Lab Analyzer Integration Platform",
    description=(
        "Vendor-agnostic middleware platform for connecting hematology/biochemistry/immunoassay "
        "lab analyzers over TCP/IP and exposing normalized results via REST API."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS — allow frontend dev server and deployed frontend origin
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000").split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ------------------------------------------------------------------
# Routers
# ------------------------------------------------------------------

app.include_router(analyzers_router.router)
app.include_router(samples_router.router)
app.include_router(raw_messages_router.router)


# ------------------------------------------------------------------
# Health check
# ------------------------------------------------------------------

@app.get("/health", tags=["health"])
async def health_check():
    """Service health check. Returns 200 if the API is running."""
    return {
        "status": "ok",
        "service": "lab-analyzer-api",
        "version": "1.0.0",
    }


@app.get("/", tags=["health"])
async def root():
    return {
        "message": "Lab Analyzer Integration Platform API",
        "docs": "/docs",
        "health": "/health",
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "api_service.main:app",
        host=os.getenv("API_HOST", "0.0.0.0"),
        port=int(os.getenv("API_PORT", "8000")),
        reload=os.getenv("API_RELOAD", "true").lower() == "true",
    )
