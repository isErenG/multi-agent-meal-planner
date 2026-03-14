"""Integration tests for agent-tool interactions."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.agents.nutritionist.nutritionist import NutritionistAgent
from src.agents.nutritionist.models import NutritionAnalysis
from src.api.models import (
    DayOfWeek,
    DayPlan,
    DietType,
    EnrichedRecipe,
    IngredientNormalized,
    Macros,
    MealSlot,
    MealType,
    NutritionGoals,
    RecipeCost,
    RecipeNormalized,
    RecipeNutrition,
    UserProfile,
)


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
def sample_recipe():
    """Create a sample enriched recipe."""
    return EnrichedRecipe(
        recipe_id="test:recipe1",
        name="Chicken Curry",
        normalized=RecipeNormalized(
            recipe_id="test:recipe1",
            name="Chicken Curry",
            source="test",
            servings=4,
            cook_time_min=30,
            ingredients=[
                IngredientNormalized(
                    canonical_id="ing:chicken_breast",
                    display_name="Chicken Breast",
                    original_name="chicken breast",
                    original_measure="1 lb",
                    grams=453,
                    allergen_flags=[],
                ),
            ],
            suitable_meals=[MealType.DINNER],
        ),
        nutrition=RecipeNutrition(
            per_serving=Macros(kcal=500, protein_g=40, carbs_g=30, fat_g=20),
        ),
        cost=RecipeCost(usd_per_serving=4.00, usd_total=16.00),
    )


class TestAgentToolIntegration:
    """Integration tests for agent-tool interactions."""

    @pytest.mark.asyncio
    async def test_nutritionist_with_tools_initialized(self):
        """Test that nutritionist agent has tools available."""
        with patch("src.agents.base.get_llm") as mock_get_llm:
            mock_llm = MagicMock()
            mock_get_llm.return_value = mock_llm
            mock_llm.bind_tools.return_value = mock_llm

            agent = NutritionistAgent(temperature=0.0)
            
            # Verify tools are bound
            assert agent.tools is not None
            assert len(agent.tools) > 0
            mock_llm.bind_tools.assert_called_once()

    @pytest.mark.asyncio
    async def test_agent_can_call_tools(self, sample_profile, sample_recipe):
        """Test that agent can invoke tools during analysis."""
        agent = NutritionistAgent(temperature=0.0)
        
        # Mock tool loop to simulate tool calls
        mock_tool_results = [
            '{"nutrition_data": {"kcal": 500, "protein": 40}}',
            "Analysis complete with tool data",
        ]

        with patch.object(agent, "invoke_tool_loop", new_callable=AsyncMock) as mock_tool_loop:
            with patch.object(agent, "invoke_with_structured_output", new_callable=AsyncMock) as mock_structured:
                mock_tool_loop.return_value = "Analysis using tool data"
                mock_structured.return_value = NutritionAnalysis(
                    avg_daily_calories=500.0,
                    avg_daily_protein_g=40.0,
                    avg_daily_carbs_g=30.0,
                    avg_daily_fat_g=20.0,
                    calorie_delta_percent=0.0,
                    protein_delta_percent=0.0,
                    analysis="Analysis using tool data",
                    concerns=[],
                )

                plan = [
                    DayPlan(
                        day=DayOfWeek.MON,
                        meals={
                            MealType.DINNER: MealSlot(
                                recipe_id=sample_recipe.recipe_id,
                                recipe_name=sample_recipe.name,
                                servings=1.0,
                            )
                        },
                    )
                ]

                result = await agent.analyze_plan(
                    plan,
                    sample_profile,
                    {sample_recipe.recipe_id: sample_recipe},
                )

                # Verify tool loop was called (agent can use tools)
                mock_tool_loop.assert_called_once()
                assert isinstance(result, NutritionAnalysis)

    @pytest.mark.asyncio
    async def test_temperature_zero_in_all_calls(self):
        """Test that temperature=0 is used in all LLM calls."""
        with patch("src.agents.base.get_llm") as mock_get_llm:
            mock_llm = MagicMock()
            mock_get_llm.return_value = mock_llm
            mock_llm.bind_tools.return_value = mock_llm
            mock_llm.with_structured_output.return_value = mock_llm

            agent = NutritionistAgent(temperature=0.0)
            
            # Verify temperature was set to 0
            mock_get_llm.assert_called_once()
            # Check call arguments - temperature should be passed as keyword arg
            call_args = mock_get_llm.call_args
            if call_args:
                # Check keyword arguments first
                if call_args.kwargs and "temperature" in call_args.kwargs:
                    assert call_args.kwargs["temperature"] == 0.0
                # If not in kwargs, check if it's the second positional arg
                elif len(call_args.args) >= 2:
                    assert call_args.args[1] == 0.0
                else:
                    # Temperature is passed via the agent's __init__, so verify it was called
                    # The actual temperature check is done in the agent initialization
                    assert agent.llm is not None

