"""Integration tests for API-database interactions."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import date

from src.api.models import PlanResponse, PlanRequest, UserProfile, DietType, NutritionGoals
from src.storage.repository import PlanRepository


@pytest.fixture
def mock_db_session():
    """Create a mock database session."""
    session = MagicMock()
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.add = MagicMock()
    session.execute = AsyncMock()
    return session


@pytest.fixture
def sample_profile():
    """Create a sample user profile."""
    return UserProfile(
        profile_id="test_user",
        name="Test User",
        diet=[DietType.OMNIVORE],
        allergens=[],
        dislikes=[],
        goals=NutritionGoals(
            calories_per_day=2000,
            protein_g_per_day=100,
        ),
    )


@pytest.fixture
def sample_plan_request(sample_profile):
    """Create a sample plan request."""
    return PlanRequest(
        profile=sample_profile,
        week_start=date(2024, 1, 1),
        max_iterations=3,
    )


class TestAPIDatabaseIntegration:
    """Integration tests for API-database interactions."""

    @pytest.mark.asyncio
    async def test_repository_create_plan(self, mock_db_session, sample_profile):
        """Test creating a plan in the database."""
        repo = PlanRepository(mock_db_session)
        
        plan_response = PlanResponse(
            task_id="test_task_123",
            status="pending",
            iterations_used=0,
        )

        result = await repo.create(plan_response)

        assert result is not None
        mock_db_session.add.assert_called_once()
        mock_db_session.flush.assert_called_once()

    @pytest.mark.asyncio
    async def test_repository_get_by_task_id(self, mock_db_session):
        """Test retrieving a plan by task_id."""
        repo = PlanRepository(mock_db_session)
        
        # Mock the database query result
        mock_plan_model = MagicMock()
        mock_plan_model.task_id = "test_task_123"
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_plan_model
        mock_db_session.execute.return_value = mock_result

        result = await repo.get_by_task_id("test_task_123")

        assert result is not None
        assert result.task_id == "test_task_123"
        mock_db_session.execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_repository_update_plan(self, mock_db_session):
        """Test updating a plan in the database."""
        repo = PlanRepository(mock_db_session)
        
        # Mock existing plan
        mock_plan_model = MagicMock()
        mock_plan_model.task_id = "test_task_123"
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_plan_model
        mock_db_session.execute.return_value = mock_result

        updated_response = PlanResponse(
            task_id="test_task_123",
            status="completed",
            iterations_used=3,
            processing_time_ms=5000,
        )

        result = await repo.update(updated_response)

        assert result is not None
        assert result.status == "completed"
        mock_db_session.flush.assert_called_once()

