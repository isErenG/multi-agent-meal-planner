"""Unit tests for output builder utilities."""

import pytest
from datetime import date

from src.api.models import (
    DayOfWeek,
    DayPlan,
    EnrichedRecipe,
    IngredientNormalized,
    Macros,
    MealPlan,
    MealSlot,
    MealType,
    RecipeCost,
    RecipeNormalized,
    RecipeNutrition,
    UserSchedule,
)
from src.tools.output_builder import ShoppingListBuilder, PrepScheduleBuilder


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
            prep_time_min=10,
            ingredients=[
                IngredientNormalized(
                    canonical_id="ing:chicken_breast",
                    display_name="Chicken Breast",
                    original_name="chicken breast",
                    original_measure="1 lb",
                    grams=453,
                    allergen_flags=[],
                ),
                IngredientNormalized(
                    canonical_id="ing:rice_white",
                    display_name="White Rice",
                    original_name="rice",
                    original_measure="2 cups",
                    grams=400,
                    allergen_flags=[],
                ),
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
    days = [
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
                    servings=1.5,
                )
            },
        ),
    ]

    return MealPlan(
        plan_id="test_plan",
        profile_id="test_user",
        week_start=date(2024, 1, 1),
        days=days,
        recipes={sample_recipe.recipe_id: sample_recipe},
    )


class TestShoppingListBuilder:
    """Tests for ShoppingListBuilder."""

    def test_build_shopping_list(self, sample_plan, sample_recipe):
        """Test building a shopping list from a meal plan."""
        builder = ShoppingListBuilder()
        shopping_list = builder.build(sample_plan, {sample_recipe.recipe_id: sample_recipe})

        assert len(shopping_list.items) > 0
        assert shopping_list.total_estimated_cost_usd >= 0
        assert "ing:chicken_breast" in [item.canonical_id for item in shopping_list.items]
        assert "ing:rice_white" in [item.canonical_id for item in shopping_list.items]

    def test_aggregates_ingredients(self, sample_plan, sample_recipe):
        """Test that ingredients are aggregated across meals."""
        builder = ShoppingListBuilder()
        shopping_list = builder.build(sample_plan, {sample_recipe.recipe_id: sample_recipe})

        # Find chicken breast item
        chicken_item = next(
            (item for item in shopping_list.items if item.canonical_id == "ing:chicken_breast"),
            None,
        )
        assert chicken_item is not None
        # Should have total grams from both meals (1.0 + 1.5 servings)
        assert chicken_item.total_grams > 0

    def test_categories_exist(self, sample_plan, sample_recipe):
        """Test that shopping list has categories."""
        builder = ShoppingListBuilder()
        shopping_list = builder.build(sample_plan, {sample_recipe.recipe_id: sample_recipe})

        assert len(shopping_list.categories) > 0
        # Check that items are grouped by category
        for item in shopping_list.items:
            assert item.category in shopping_list.categories


class TestPrepScheduleBuilder:
    """Tests for PrepScheduleBuilder."""

    def test_build_prep_schedule(self, sample_plan, sample_recipe):
        """Test building a prep schedule."""
        schedule = UserSchedule(
            cook_days=[DayOfWeek.SUN, DayOfWeek.WED],
            time_windows=["evening"],
        )
        builder = PrepScheduleBuilder()
        prep_schedule = builder.build(sample_plan, {sample_recipe.recipe_id: sample_recipe}, schedule)

        assert len(prep_schedule.tasks) > 0
        assert prep_schedule.total_cook_time_min >= 0
        assert len(prep_schedule.by_day) > 0

    def test_default_cook_days(self, sample_plan, sample_recipe):
        """Test that default cook days are used when none specified."""
        schedule = UserSchedule(cook_days=[], time_windows=[])
        builder = PrepScheduleBuilder()
        prep_schedule = builder.build(sample_plan, {sample_recipe.recipe_id: sample_recipe}, schedule)

        # Should default to Sunday and Wednesday
        assert len(prep_schedule.tasks) > 0
        # Tasks should be assigned to valid days
        for task in prep_schedule.tasks:
            assert task.day in [DayOfWeek.SUN, DayOfWeek.WED]

    def test_tasks_grouped_by_day(self, sample_plan, sample_recipe):
        """Test that tasks are grouped by day."""
        schedule = UserSchedule(cook_days=[DayOfWeek.SUN], time_windows=[])
        builder = PrepScheduleBuilder()
        prep_schedule = builder.build(sample_plan, {sample_recipe.recipe_id: sample_recipe}, schedule)

        assert DayOfWeek.SUN in prep_schedule.by_day
        assert len(prep_schedule.by_day[DayOfWeek.SUN]) > 0

