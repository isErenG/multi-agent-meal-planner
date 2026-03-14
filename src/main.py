from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

from src.api.routers import (
    health_router,
    plans_router,
    profiles_router,
    recipes_router,
)
from src.monitoring.logging import setup_logging, get_logger
from src.storage.database import close_database, init_database
from src.storage.redis import close_redis_client, get_redis_client

# Setup logging
setup_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler."""
    logger.info("Starting Meal Planner API")
    # Initialize database
    await init_database()
    # Initialize Redis (creates global singleton)
    get_redis_client()
    yield
    # Close database connections
    await close_database()
    # Close Redis connection
    close_redis_client()
    logger.info("Shutting down Meal Planner API")


# Create FastAPI app
app = FastAPI(
    title="Multi-Agent Meal Planner API",
    description="Generate personalized weekly meal plans using a multi-agent system",
    version="1.0.0",
    lifespan=lifespan,
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

instrumentator = Instrumentator(
    should_group_status_codes=False,
    should_ignore_untemplated=True,
    should_instrument_requests_inprogress=True,
    excluded_handlers=["/metrics", "/health", "/ready"],  # Don't track metrics endpoint itself
    inprogress_name="meal_planner_http_requests_inprogress",
    inprogress_labels=True,
)
instrumentator.instrument(app).expose(app)

# Include routers
app.include_router(health_router)
app.include_router(plans_router)
app.include_router(profiles_router)
app.include_router(recipes_router)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "src.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
    )

