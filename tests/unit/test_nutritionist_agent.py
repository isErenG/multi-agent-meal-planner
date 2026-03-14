"""Unit tests for Nutritionist Agent."""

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
        name="Test Recipe",
        normalized=RecipeNormalized(
            recipe_id="test:recipe1",
            name="Test Recipe",
            source="test",
            servings=4,
            cook_time_min=25,
            ingredients=[
                IngredientNormalized(
                    canonical_id="ing:chicken_breast",
                    display_name="Chicken Breast",
                    original_name="chicken breast",
                    original_measure="1 lb",
                    grams=453,
                    allergen_flags=[],
                )
            ],
            suitable_meals=[MealType.DINNER],
        ),
        nutrition=RecipeNutrition(
            per_serving=Macros(kcal=400, protein_g=35, carbs_g=20, fat_g=15),
        ),
        cost=RecipeCost(usd_per_serving=3.50, usd_total=14.00),
    )


@pytest.fixture
def sample_plan(sample_recipe):
    """Create a sample meal plan."""
    return [
        DayPlan(
            day=DayOfWeek.MON,
            meals={
                MealType.DINNER: MealSlot(
                    recipe_id=sample_recipe.recipe_id,
                    recipe_name=sample_recipe.name,
                    servings=1.0,
                )
            },
        ),
        DayPlan(
            day=DayOfWeek.TUE,
            meals={
                MealType.DINNER: MealSlot(
                    recipe_id=sample_recipe.recipe_id,
                    recipe_name=sample_recipe.name,
                    servings=1.0,
                )
            },
        ),
    ]


class TestNutritionistAgent:
    """Tests for NutritionistAgent."""

    @pytest.mark.asyncio
    async def test_agent_initialization_with_temperature_zero(self):
        """Test that agent initializes with temperature=0."""
        with patch("src.agents.nutritionist.nutritionist.get_llm") as mock_get_llm:
            mock_llm = MagicMock()
            mock_get_llm.return_value = mock_llm
            mock_llm.bind_tools.return_value = mock_llm
            mock_llm.with_structured_output.return_value = mock_llm

            agent = NutritionistAgent(temperature=0.0)
            
            # Verify temperature was passed correctly
            mock_get_llm.assert_called_once()
            call_kwargs = mock_get_llm.call_args[1]
            assert call_kwargs["temperature"] == 0.0

    @pytest.mark.asyncio
    async def test_analyze_plan_calculates_totals(self, sample_plan, sample_profile, sample_recipe):
        """Test that analyze_plan correctly calculates nutrition totals."""
        agent = NutritionistAgent(temperature=0.0)
        
        # Mock the LLM calls
        mock_analysis = NutritionAnalysis(
            avg_daily_calories=400.0,
            avg_daily_protein_g=35.0,
            avg_daily_carbs_g=20.0,
            avg_daily_fat_g=15.0,
            calorie_delta_percent=0.0,
            protein_delta_percent=0.0,
            analysis="Test analysis",
            concerns=[],
        )

        with patch.object(agent, "invoke_tool_loop", new_callable=AsyncMock) as mock_tool_loop:
            with patch.object(agent, "invoke_with_structured_output", new_callable=AsyncMock) as mock_structured:
                mock_tool_loop.return_value = "Analysis text"
                mock_structured.return_value = mock_analysis

                result = await agent.analyze_plan(
                    sample_plan,
                    sample_profile,
                    {sample_recipe.recipe_id: sample_recipe},
                )

                # Verify calculations were done
                assert result.avg_daily_calories == 400.0  # 400 kcal per day for 2 days
                assert result.avg_daily_protein_g == 35.0  # 35g protein per day
                assert isinstance(result, NutritionAnalysis)

    @pytest.mark.asyncio
    async def test_analyze_plan_handles_missing_recipes(self, sample_plan, sample_profile):
        """Test that analyze_plan handles missing recipes gracefully."""
        agent = NutritionistAgent(temperature=0.0)
        
        mock_analysis = NutritionAnalysis(
            avg_daily_calories=0.0,
            avg_daily_protein_g=0.0,
            avg_daily_carbs_g=0.0,
            avg_daily_fat_g=0.0,
            calorie_delta_percent=0.0,
            protein_delta_percent=0.0,
            analysis="No recipes found",
            concerns=[],
        )

        with patch.object(agent, "invoke_tool_loop", new_callable=AsyncMock) as mock_tool_loop:
            with patch.object(agent, "invoke_with_structured_output", new_callable=AsyncMock) as mock_structured:
                mock_tool_loop.return_value = "No recipes"
                mock_structured.return_value = mock_analysis

                result = await agent.analyze_plan(
                    sample_plan,
                    sample_profile,
                    {},  # Empty recipes dict
                )

                # Should still return an analysis
                assert isinstance(result, NutritionAnalysis)
                assert result.avg_daily_calories == 0.0

