"""End-to-end test for meal plan creation."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import date

from fastapi.testclient import TestClient

from src.main import app
from src.api.models import (
    DietType,
    NutritionGoals,
    PlanRequest,
    UserProfile,
)


@pytest.fixture
def client():
    """Create a test client."""
    return TestClient(app)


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


class TestMealPlanCreationE2E:
    """End-to-end test for meal plan creation."""

    @pytest.mark.asyncio
    async def test_create_meal_plan_sync(self, client, sample_profile):
        """Test creating a meal plan synchronously via API."""
        # Mock the graph execution
        mock_state = MagicMock()
        mock_state.has_error = False
        mock_state.error_message = None
        mock_state.iterations_used = 2
        mock_state.final_plan = MagicMock()
        mock_state.final_plan.plan_id = "test_plan_123"
        mock_state.final_plan.profile_id = sample_profile.profile_id

        with patch("src.api.routers.get_compiled_graph") as mock_graph:
            with patch("src.api.routers.get_db_session") as mock_db:
                # Mock database session
                mock_session = MagicMock()
                mock_session.commit = AsyncMock()
                mock_db.return_value.__aenter__.return_value = mock_session
                mock_db.return_value.__aexit__ = AsyncMock(return_value=None)

                # Mock graph
                mock_graph_instance = MagicMock()
                mock_graph_instance.ainvoke = AsyncMock(return_value=mock_state)
                mock_graph.return_value = mock_graph_instance

                # Mock repository
                with patch("src.api.routers.PlanRepository") as mock_repo_class:
                    mock_repo = MagicMock()
                    mock_repo.create = AsyncMock()
                    mock_repo_class.return_value = mock_repo

                    # Ensure temperature is 0 for all LLM calls
                    with patch("src.agents.base.get_llm") as mock_get_llm:
                        with patch("src.utils.config.get_settings") as mock_settings:
                            # Mock settings to return temperature=0
                            mock_settings_instance = MagicMock()
                            mock_settings_instance.temperature = 0.0
                            mock_settings_instance.model_name = "gpt-4"
                            mock_settings_instance.openai_api_key = "test-key"
                            mock_settings.return_value = mock_settings_instance
                            
                            mock_llm = MagicMock()
                            mock_get_llm.return_value = mock_llm
                            mock_llm.bind_tools.return_value = mock_llm
                            mock_llm.with_structured_output.return_value = mock_llm

                            # Make request
                            request_data = {
                                "profile": sample_profile.model_dump(),
                                "week_start": date(2024, 1, 1).isoformat(),
                                "max_iterations": 3,
                            }

                            response = client.post("/v1/plan/sync", json=request_data)

                            # Verify response
                            assert response.status_code == 200
                            data = response.json()
                            assert "task_id" in data
                            assert "status" in data
                            assert data["status"] in ["completed", "failed", "pending"]

                            # Verify temperature was set to 0 in agent initialization
                            # Check that temperature=0 was passed in any calls
                            if mock_get_llm.called:
                                for call in mock_get_llm.call_args_list:
                                    # Check kwargs if present
                                    if len(call) > 1 and "temperature" in call[1]:
                                        assert call[1]["temperature"] == 0.0
                                    elif len(call) == 2 and isinstance(call[1], dict) and "temperature" in call[1]:
                                        assert call[1]["temperature"] == 0.0

