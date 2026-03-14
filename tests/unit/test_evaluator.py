"""Unit tests for the plan evaluator."""

from datetime import date

import pytest

from src.api.models import (
    ConfidenceLevel,
    CostSummary,
    DayOfWeek,
    DayPlan,
    DietType,
    EnrichedRecipe,
    IngredientNormalized,
    Macros,
    MealPlan,
    MealSlot,
    MealType,
    NutritionGoals,
    NutritionSummary,
    RecipeCost,
    RecipeNormalized,
    RecipeNutrition,
    UserConstraints,
    UserPreferences,
    UserProfile,
    ViolationType,
)
from src.tools.evaluator import PlanEvaluator


@pytest.fixture
def sample_profile():
    """Create a sample user profile."""
    return UserProfile(
        profile_id="test_user",
        name="Test User",
        diet=[DietType.OMNIVORE],
        allergens=["peanut"],
        dislikes=["mushrooms"],
        goals=NutritionGoals(
            calories_per_day=2000,
            protein_g_per_day=100,
        ),
        preferences=UserPreferences(
            variety_min_unique_dinners=5,
        ),
        constraints=UserConstraints(
            budget_per_week_usd=100,
            max_cook_time_min=30,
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
    days = []
    for day in [DayOfWeek.MON, DayOfWeek.TUE, DayOfWeek.WED]:
        days.append(
            DayPlan(
                day=day,
                meals={
                    MealType.DINNER: MealSlot(
                        recipe_id=sample_recipe.recipe_id,
                        recipe_name=sample_recipe.name,
                        servings=1.0,
                    )
                },
            )
        )

    return MealPlan(
        plan_id="test_plan",
        profile_id="test_user",
        week_start=date(2024, 1, 1),
        days=days,
        recipes={sample_recipe.recipe_id: sample_recipe},
        nutrition_summary=NutritionSummary(
            avg_daily_kcal=2000,
            avg_daily_protein_g=100,
        ),
        cost_summary=CostSummary(
            weekly_total_usd=80,
        ),
    )


class TestPlanEvaluator:
    """Tests for the plan evaluator."""

    def test_evaluate_valid_plan(self, sample_plan, sample_profile, sample_recipe):
        """Test evaluating a valid plan."""
        evaluator = PlanEvaluator()
        report = evaluator.evaluate(
            sample_plan, sample_profile, {sample_recipe.recipe_id: sample_recipe}
        )

        assert report.is_valid is True
        assert len(report.hard_violations) == 0

    def test_detect_allergen_violation(self, sample_plan, sample_profile):
        """Test that allergens are detected."""
        # Create a recipe with peanuts
        allergen_recipe = EnrichedRecipe(
            recipe_id="test:peanut",
            name="Peanut Dish",
            normalized=RecipeNormalized(
                recipe_id="test:peanut",
                name="Peanut Dish",
                source="test",
                servings=4,
                cook_time_min=20,
                ingredients=[
                    IngredientNormalized(
                        canonical_id="ing:peanuts",
                        display_name="Peanuts",
                        original_name="peanuts",
                        original_measure="1 cup",
                        grams=150,
                        allergen_flags=["peanut"],
                    )
                ],
                suitable_meals=[MealType.DINNER],
            ),
            nutrition=RecipeNutrition(per_serving=Macros(kcal=300)),
            cost=RecipeCost(usd_per_serving=2.00),
        )

        # Update plan with allergen recipe
        sample_plan.days[0].meals[MealType.DINNER] = MealSlot(
            recipe_id=allergen_recipe.recipe_id,
            recipe_name=allergen_recipe.name,
            servings=1.0,
        )
        sample_plan.recipes[allergen_recipe.recipe_id] = allergen_recipe

        evaluator = PlanEvaluator()
        report = evaluator.evaluate(
            sample_plan, sample_profile, sample_plan.recipes
        )

        assert report.is_valid is False
        allergen_violations = [
            v for v in report.hard_violations
            if v.violation_type == ViolationType.ALLERGEN
        ]
        assert len(allergen_violations) > 0

    def test_detect_budget_violation(self, sample_plan, sample_profile, sample_recipe):
        """Test that budget violations are detected."""
        # Set budget very low
        sample_profile.constraints.budget_per_week_usd = 10
        # Set plan cost high
        sample_plan.cost_summary.weekly_total_usd = 150

        evaluator = PlanEvaluator()
        report = evaluator.evaluate(
            sample_plan, sample_profile, {sample_recipe.recipe_id: sample_recipe}
        )

        budget_violations = [
            v for v in report.soft_violations
            if v.violation_type == ViolationType.BUDGET
        ]
        assert len(budget_violations) > 0
        assert report.budget_delta_usd > 0

    def test_calculate_scores(self, sample_plan, sample_profile, sample_recipe):
        """Test that scores are calculated."""
        evaluator = PlanEvaluator()
        report = evaluator.evaluate(
            sample_plan, sample_profile, {sample_recipe.recipe_id: sample_recipe}
        )

        assert report.scores.nutrition_score >= 0
        assert report.scores.budget_score >= 0
        assert report.scores.overall_score >= 0
        assert report.scores.overall_score <= 100

