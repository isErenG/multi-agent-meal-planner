import logging
import time
import uuid
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.models import (
    DietType,
    HealthResponse,
    MealType,
    NutritionGoals,
    PlanRequest,
    PlanResponse,
    RepairRequest,
    UserConstraints,
    UserProfile,
    UserPreferences,
    UserSchedule,
)
from src.monitoring.logging import get_logger
from src.orchestration.graph import get_compiled_graph
from src.orchestration.state import PlanState
from src.storage.database import get_db_session, get_session_factory
from src.storage.repository import PlanRepository
from src.utils.config import get_settings
from src.tools.recipes.local_store import search_local_recipes
from src.tools.recipes.themealdb import search_recipes as search_mealdb

logger = get_logger(__name__)

# In-memory cache for plans (for quick access, backed by database)
_plans_cache: dict[str, PlanResponse] = {}
_start_time = time.time()

health_router = APIRouter(prefix="", tags=["Health"])
plans_router = APIRouter(prefix="/v1", tags=["Plans"])
profiles_router = APIRouter(prefix="/v1", tags=["Profiles"])
recipes_router = APIRouter(prefix="/v1", tags=["Recipes"])


def _to_plan_state(result) -> PlanState:
    """
    LangGraph commonly returns a dict state from ainvoke().
    Convert it back into PlanState so we can safely access fields.
    """
    if isinstance(result, PlanState):
        return result

    if isinstance(result, dict):
        # Pydantic v2
        if hasattr(PlanState, "model_validate"):
            return PlanState.model_validate(result)
        # Pydantic v1 fallback
        return PlanState.parse_obj(result)

    # Last resort: if something weird is returned, try to coerce
    try:
        data = dict(result)
        if hasattr(PlanState, "model_validate"):
            return PlanState.model_validate(data)
        return PlanState.parse_obj(data)
    except Exception:
        raise TypeError(f"Unsupported graph result type: {type(result)}")


# Health Endpoints

@health_router.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""
    return HealthResponse(
        status="healthy",
        version="1.0.0",
        uptime_seconds=time.time() - _start_time,
    )


@health_router.get("/ready")
async def readiness_check():
    """Readiness check for Kubernetes."""
    return {"status": "ready"}


# Plan Endpoints

@plans_router.get("/plans")
async def list_plans(
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
        db: AsyncSession = Depends(get_db_session),
):
    """
    List all available plans (for debugging).
    
    Returns a summary of all plans stored in the database.
    """
    repo = PlanRepository(db)

    plan_models = await repo.list_all(limit=limit, offset=offset, status=status)
    total_count = await repo.count(status=status)

    plans_summary = []
    for plan_model in plan_models:
        plan_info = {
            "task_id": plan_model.task_id,
            "plan_id": plan_model.plan_id,
            "status": plan_model.status,
            "profile_id": plan_model.profile_id,
            "week_start": plan_model.week_start,
            "iterations_used": plan_model.iterations_used,
            "processing_time_ms": plan_model.processing_time_ms,
            "created_at": plan_model.created_at.isoformat() if plan_model.created_at else None,
            "updated_at": plan_model.updated_at.isoformat() if plan_model.updated_at else None,
        }
        if plan_model.error:
            plan_info["error"] = plan_model.error
        plans_summary.append(plan_info)

    return {
        "total_plans": total_count,
        "plans": plans_summary,
        "limit": limit,
        "offset": offset,
        "status_filter": status,
    }


@plans_router.post("/plan", response_model=PlanResponse)
async def create_plan(
        request: PlanRequest,
        background_tasks: BackgroundTasks,
        db: AsyncSession = Depends(get_db_session),
):
    """
    Generate a new weekly meal plan.

    The plan is generated asynchronously. Poll GET /v1/plan/{task_id}
    to check status and retrieve the result.
    """
    task_id = str(uuid.uuid4())

    # Initialize response
    response = PlanResponse(
        task_id=task_id,
        status="pending",
        iterations_used=0,
    )

    # Save to database
    repo = PlanRepository(db)
    await repo.create(response)
    await db.commit()

    # Cache in memory
    _plans_cache[task_id] = response

    # Start generation in background
    background_tasks.add_task(
        generate_plan_task,
        task_id,
        request,
    )

    logger.info(f"Started plan generation task {task_id} for profile {request.profile.profile_id}")

    return response


@plans_router.get("/plan/{task_id}", response_model=PlanResponse)
async def get_plan(task_id: str, db: AsyncSession = Depends(get_db_session)):
    """
    Get the status and result of a plan generation task.
    
    Can search by task_id (the ID returned when creating the plan) or plan_id
    (the ID within the MealPlan object).
    """
    # First, try cache
    if task_id in _plans_cache:
        return _plans_cache[task_id]

    # Query database
    repo = PlanRepository(db)

    # Try by task_id first
    plan_model = await repo.get_by_task_id(task_id)

    # If not found, try by plan_id
    if not plan_model:
        plan_model = await repo.get_by_plan_id(task_id)

    if not plan_model:
        # Count available plans for error message
        total_count = await repo.count()
        logger.warning(f"Plan not found: {task_id}. Total plans in database: {total_count}")
        raise HTTPException(
            status_code=404,
            detail=f"Plan not found. Total plans in database: {total_count}."
        )

    # Convert to response and cache
    response = repo.model_to_response(plan_model)
    _plans_cache[task_id] = response

    return response


@plans_router.post("/plan/sync", response_model=PlanResponse)
async def create_plan_sync(
        request: PlanRequest,
        db: AsyncSession = Depends(get_db_session),
):
    """
    Generate a meal plan synchronously (blocking).

    Use this for testing or when you need immediate results.
    May timeout for complex plans.
    """
    task_id = str(uuid.uuid4())
    start_time = time.time()
    repo = PlanRepository(db)

    try:
        # Initialize state - cap max_iterations to requested value and config max
        config_max_iterations = get_settings().max_iterations
        max_iter = min(request.max_iterations, config_max_iterations)
        state = PlanState(
            trace_id=task_id,
            plan_id=task_id,
            profile=request.profile,
            week_start=request.week_start.isoformat() if request.week_start else None,
            max_iterations=max_iter,
        )

        # Run graph
        graph = get_compiled_graph()
        result = await graph.ainvoke(state)

        if isinstance(result, dict):
            logger.info(f"Graph returned dict state with keys: {list(result.keys())}")
        else:
            logger.info(f"Graph returned {type(result)}")

        # Build response
        processing_time = int((time.time() - start_time) * 1000)

        final_state = _to_plan_state(result)

        if final_state.has_error:
            response = PlanResponse(
                task_id=task_id,
                status="failed",
                error=final_state.error_message or "Unknown error",
                iterations_used=final_state.iterations_used,
                processing_time_ms=processing_time,
            )
        elif final_state.final_plan is None:
            response = PlanResponse(
                task_id=task_id,
                status="failed",
                error="Graph finished but did not produce final_plan",
                iterations_used=final_state.iterations_used,
                processing_time_ms=processing_time,
            )
        else:
            response = PlanResponse(
                task_id=task_id,
                status="completed",
                plan=final_state.final_plan,
                iterations_used=final_state.iterations_used,
                processing_time_ms=processing_time,
            )

        # Save to database
        await repo.create(response)
        await db.commit()

        # Cache in memory
        _plans_cache[task_id] = response

        return response

    except Exception as e:
        logger.exception(f"Error generating plan: {e}")
        response = PlanResponse(
            task_id=task_id,
            status="failed",
            error=str(e),
            processing_time_ms=int((time.time() - start_time) * 1000),
        )

        # Save error to database
        try:
            await repo.create(response)
            await db.commit()
            _plans_cache[task_id] = response
        except Exception as db_error:
            logger.exception(f"Failed to save error to database: {db_error}")

        return response


@plans_router.post("/plan/repair", response_model=PlanResponse)
async def repair_plan(
        request: RepairRequest,
        db: AsyncSession = Depends(get_db_session),
):
    """
    Repair/adjust an existing plan with additional constraints.
    """
    repo = PlanRepository(db)

    # Try to find by plan_id first, then task_id
    plan_model = await repo.get_by_plan_id(request.plan_id)
    if not plan_model:
        plan_model = await repo.get_by_task_id(request.plan_id)

    if not plan_model:
        raise HTTPException(status_code=404, detail="Original plan not found")

    original = repo.model_to_response(plan_model)
    if not original.plan:
        raise HTTPException(status_code=400, detail="Original plan has no result")

    # TODO: Implement repair logic
    # This would re-run the graph with the new constraints
    raise HTTPException(status_code=501, detail="Repair not yet implemented")


@recipes_router.get("/recipes/search")
async def search_recipes(query: str, limit: int = 10):
    """Search for recipes."""
    results = []

    # Search local first
    local_results = search_local_recipes(query)
    for r in local_results[:limit // 2]:
        results.append({
            "id": f"{r.source}:{r.source_id}",
            "name": r.name,
            "source": r.source,
            "category": r.category,
            "cuisine": r.area,
        })

    # Search MealDB
    try:
        mealdb_results = await search_mealdb(query, max_results=limit // 2)
        for r in mealdb_results:
            results.append({
                "id": f"{r.source}:{r.source_id}",
                "name": r.name,
                "source": r.source,
                "category": r.category,
                "cuisine": r.area,
            })
    except Exception as e:
        logger.warning(f"MealDB search failed: {e}")

    return {"results": results[:limit]}


async def generate_plan_task(task_id: str, request: PlanRequest):
    """Background task to generate a meal plan."""
    start_time = time.time()
    session_factory = await get_session_factory()

    async with session_factory() as db:
        repo = PlanRepository(db)

        try:
            # Update status to running
            plan_model = await repo.get_by_task_id(task_id)
            if plan_model:
                plan_model.status = "running"
                await db.commit()
                _plans_cache[task_id] = repo.model_to_response(plan_model)

            # Initialize state - cap max_iterations to requested value and config max
            # Ensure it never exceeds what was requested or the configured MAX_ITERATIONS
            config_max_iterations = get_settings().max_iterations
            max_iter = min(request.max_iterations, config_max_iterations)
            state = PlanState(
                trace_id=task_id,
                plan_id=task_id,
                profile=request.profile,
                week_start=request.week_start.isoformat() if request.week_start else None,
                max_iterations=max_iter,
            )

            # Run graph
            graph = get_compiled_graph()
            result = await graph.ainvoke(state)

            if isinstance(result, dict):
                logger.info(f"Graph returned dict state with keys: {list(result.keys())}")
            else:
                logger.info(f"Graph returned {type(result)}")

            # Update response
            processing_time = int((time.time() - start_time) * 1000)

            final_state = _to_plan_state(result)

            if final_state.has_error:
                response = PlanResponse(
                    task_id=task_id,
                    status="failed",
                    error=final_state.error_message or "Unknown error",
                    iterations_used=final_state.iterations_used,
                    processing_time_ms=processing_time,
                )
            elif final_state.final_plan is None:
                response = PlanResponse(
                    task_id=task_id,
                    status="failed",
                    error="Graph finished but did not produce final_plan",
                    iterations_used=final_state.iterations_used,
                    processing_time_ms=processing_time,
                )
            else:
                response = PlanResponse(
                    task_id=task_id,
                    status="completed",
                    plan=final_state.final_plan,
                    iterations_used=final_state.iterations_used,
                    processing_time_ms=processing_time,
                )

            # Save to database
            await repo.update(response)
            await db.commit()

            # Update cache
            _plans_cache[task_id] = response

        except Exception as e:
            logger.exception(f"Error in plan generation task {task_id}: {e}")
            response = PlanResponse(
                task_id=task_id,
                status="failed",
                error=str(e),
                processing_time_ms=int((time.time() - start_time) * 1000),
            )

            # Save error to database
            try:
                await repo.update(response)
                await db.commit()
                _plans_cache[task_id] = response
            except Exception as db_error:
                logger.exception(f"Failed to save error to database: {db_error}")
