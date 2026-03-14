import logging
from typing import Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.models import PlanResponse, MealPlan
from src.storage.models import PlanModel

logger = logging.getLogger(__name__)


class PlanRepository:
    """Repository for managing plans in the database."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, plan_response: PlanResponse) -> PlanModel:
        """Create a new plan record."""
        plan_data = None
        plan_id = None
        profile_id = None
        week_start = None

        if plan_response.plan:
            plan_id = plan_response.plan.plan_id
            profile_id = plan_response.plan.profile_id
            week_start = plan_response.plan.week_start.isoformat()
            plan_data = plan_response.plan.model_dump(mode="json")

        plan_model = PlanModel(
            task_id=plan_response.task_id,
            plan_id=plan_id,
            status=plan_response.status,
            profile_id=profile_id,
            week_start=week_start,
            iterations_used=plan_response.iterations_used,
            processing_time_ms=plan_response.processing_time_ms,
            error=plan_response.error,
            plan_data=plan_data,
        )

        self.session.add(plan_model)
        await self.session.flush()
        logger.debug(f"Created plan record: {plan_response.task_id}")
        return plan_model

    async def get_by_task_id(self, task_id: str) -> Optional[PlanModel]:
        """Get plan by task_id."""
        result = await self.session.execute(
            select(PlanModel).where(PlanModel.task_id == task_id)
        )
        return result.scalar_one_or_none()

    async def get_by_plan_id(self, plan_id: str) -> Optional[PlanModel]:
        """Get plan by plan_id (the ID within the MealPlan object)."""
        result = await self.session.execute(
            select(PlanModel).where(PlanModel.plan_id == plan_id)
        )
        return result.scalar_one_or_none()

    async def update(self, plan_response: PlanResponse) -> Optional[PlanModel]:
        """Update an existing plan record."""
        plan_model = await self.get_by_task_id(plan_response.task_id)

        if not plan_model:
            logger.warning(f"Plan not found for update: {plan_response.task_id}")
            return None

        # Update fields
        plan_model.status = plan_response.status
        plan_model.iterations_used = plan_response.iterations_used
        plan_model.processing_time_ms = plan_response.processing_time_ms
        plan_model.error = plan_response.error

        # Update plan data if present
        if plan_response.plan:
            plan_model.plan_id = plan_response.plan.plan_id
            plan_model.profile_id = plan_response.plan.profile_id
            plan_model.week_start = plan_response.plan.week_start.isoformat()
            plan_model.plan_data = plan_response.plan.model_dump(mode="json")

        await self.session.flush()
        logger.debug(f"Updated plan record: {plan_response.task_id}")
        return plan_model

    async def list_all(
        self, limit: int = 50, offset: int = 0, status: Optional[str] = None
    ) -> list[PlanModel]:
        """List all plans with optional filtering."""
        query = select(PlanModel)

        if status:
            query = query.where(PlanModel.status == status)

        query = query.order_by(PlanModel.created_at.desc()).limit(limit).offset(offset)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def count(self, status: Optional[str] = None) -> int:
        """Count plans, optionally filtered by status."""
        query = select(func.count(PlanModel.task_id))

        if status:
            query = query.where(PlanModel.status == status)

        result = await self.session.execute(query)
        return result.scalar() or 0

    def model_to_response(self, plan_model: PlanModel) -> PlanResponse:
        """Convert PlanModel to PlanResponse."""
        plan = None
        if plan_model.plan_data:
            try:
                plan = MealPlan.model_validate(plan_model.plan_data)
            except Exception as e:
                logger.warning(f"Failed to deserialize plan data for {plan_model.task_id}: {e}")

        return PlanResponse(
            task_id=plan_model.task_id,
            status=plan_model.status,
            plan=plan,
            error=plan_model.error,
            iterations_used=plan_model.iterations_used,
            processing_time_ms=plan_model.processing_time_ms,
        )
