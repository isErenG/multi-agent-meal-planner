"""
Deterministic Plan Evaluator.

Evaluates meal plans against user constraints and goals,
producing violations and scores for the repair loop.
"""

import logging
from typing import Optional

from src.api.models import (
    ConfidenceLevel,
    DayOfWeek,
    DayPlan,
    EnrichedRecipe,
    EvaluationReport,
    EvaluationScores,
    MealPlan,
    MealType,
    UserProfile,
    Violation,
    ViolationType,
)

logger = logging.getLogger(__name__)


class PlanEvaluator:
    """
    Deterministic evaluator for meal plans.

    Checks hard constraints (allergens, diet) and soft constraints
    (macros, budget, time, variety) to produce an evaluation report.
    """

    def __init__(self):
        self.macro_tolerance = 0.15  # 15% tolerance for macro targets
        self.micro_tolerance = 0.25  # 25% tolerance for micro targets

    def evaluate(
        self,
        plan: MealPlan,
        profile: UserProfile,
        recipes: dict[str, EnrichedRecipe],
    ) -> EvaluationReport:
        """
        Evaluate a meal plan against user constraints.

        Returns an EvaluationReport with violations and scores.
        """
        hard_violations = []
        soft_violations = []
        recommendations = []

        # Check hard constraints
        hard_violations.extend(self._check_allergens(plan, profile, recipes))
        hard_violations.extend(self._check_diet_restrictions(plan, profile, recipes))

        # Check soft constraints
        macro_violations, macro_deltas = self._check_macros(plan, profile)
        soft_violations.extend(macro_violations)

        budget_violations, budget_delta = self._check_budget(plan, profile)
        soft_violations.extend(budget_violations)

        time_violations = self._check_cook_time(plan, profile, recipes)
        soft_violations.extend(time_violations)

        variety_violations = self._check_variety(plan, profile)
        soft_violations.extend(variety_violations)

        # Calculate scores
        scores = self._calculate_scores(
            plan, profile, recipes, hard_violations, soft_violations
        )

        # Generate recommendations
        recommendations = self._generate_recommendations(
            hard_violations, soft_violations, macro_deltas, budget_delta
        )

        is_valid = len(hard_violations) == 0

        return EvaluationReport(
            is_valid=is_valid,
            hard_violations=hard_violations,
            soft_violations=soft_violations,
            scores=scores,
            nutrition_deltas=macro_deltas,
            budget_delta_usd=budget_delta,
            recommendations=recommendations,
        )

    def _check_allergens(
        self,
        plan: MealPlan,
        profile: UserProfile,
        recipes: dict[str, EnrichedRecipe],
    ) -> list[Violation]:
        """Check for allergen violations."""
        violations = []
        user_allergens = set(a.lower() for a in profile.allergens)

        if not user_allergens:
            return violations

        for day in plan.days:
            for meal_type, slot in day.meals.items():
                recipe = recipes.get(slot.recipe_id)
                if not recipe:
                    continue

                for ing in recipe.normalized.ingredients:
                    ing_allergens = set(a.lower() for a in ing.allergen_flags)
                    found_allergens = user_allergens.intersection(ing_allergens)

                    if found_allergens:
                        violations.append(
                            Violation(
                                violation_type=ViolationType.ALLERGEN,
                                severity="error",
                                message=f"Allergen '{', '.join(found_allergens)}' found in {recipe.name} ({ing.display_name})",
                                affected_items=[slot.recipe_id, ing.canonical_id],
                                suggested_fix=f"Replace {recipe.name} with an allergen-free alternative",
                            )
                        )

        return violations

    def _check_diet_restrictions(
        self,
        plan: MealPlan,
        profile: UserProfile,
        recipes: dict[str, EnrichedRecipe],
    ) -> list[Violation]:
        """Check for diet restriction violations."""
        violations = []
        diets = [d.value for d in profile.diet]

        # Define restricted ingredients per diet
        restrictions = {
            "vegetarian": ["chicken", "beef", "pork", "fish", "meat", "bacon", "ham"],
            "vegan": [
                "chicken",
                "beef",
                "pork",
                "fish",
                "meat",
                "egg",
                "milk",
                "cheese",
                "butter",
                "cream",
                "yogurt",
            ],
            "pescatarian": ["chicken", "beef", "pork", "meat", "bacon", "ham"],
            "keto": [],  # Would check carb content instead
            "paleo": ["bread", "pasta", "rice", "grain", "dairy", "beans", "legumes"],
        }

        for diet in diets:
            if diet not in restrictions:
                continue

            restricted = restrictions[diet]
            for day in plan.days:
                for meal_type, slot in day.meals.items():
                    recipe = recipes.get(slot.recipe_id)
                    if not recipe:
                        continue

                    for ing in recipe.normalized.ingredients:
                        ing_name = ing.display_name.lower()
                        canonical = ing.canonical_id.lower()

                        for restricted_item in restricted:
                            if (
                                restricted_item in ing_name
                                or restricted_item in canonical
                            ):
                                violations.append(
                                    Violation(
                                        violation_type=ViolationType.DIET,
                                        severity="error",
                                        message=f"Diet violation ({diet}): {ing.display_name} in {recipe.name}",
                                        affected_items=[slot.recipe_id, ing.canonical_id],
                                        suggested_fix=f"Replace {recipe.name} with a {diet}-friendly recipe",
                                    )
                                )
                                break

        return violations

    def _check_macros(
        self,
        plan: MealPlan,
        profile: UserProfile,
    ) -> tuple[list[Violation], dict[str, float]]:
        """Check macro nutrient targets."""
        violations = []
        deltas = {}

        summary = plan.nutrition_summary
        goals = profile.goals

        # Check calories
        if goals.calories_per_day > 0:
            actual_cal = summary.avg_daily_kcal
            target_cal = goals.calories_per_day
            delta_pct = (actual_cal - target_cal) / target_cal if target_cal > 0 else 0
            deltas["calories"] = delta_pct

            if abs(delta_pct) > self.macro_tolerance:
                violations.append(
                    Violation(
                        violation_type=ViolationType.MACRO,
                        severity="warning",
                        message=f"Daily calories {actual_cal:.0f} vs target {target_cal} ({delta_pct*100:+.1f}%)",
                        affected_items=["calories"],
                        suggested_fix="Adjust portion sizes or swap recipes to meet calorie target",
                    )
                )

        # Check protein
        if goals.protein_g_per_day > 0:
            actual = summary.avg_daily_protein_g
            target = goals.protein_g_per_day
            delta_pct = (actual - target) / target if target > 0 else 0
            deltas["protein"] = delta_pct

            if abs(delta_pct) > self.macro_tolerance:
                violations.append(
                    Violation(
                        violation_type=ViolationType.MACRO,
                        severity="warning",
                        message=f"Daily protein {actual:.0f}g vs target {target}g ({delta_pct*100:+.1f}%)",
                        affected_items=["protein"],
                        suggested_fix="Add high-protein foods or adjust portions",
                    )
                )

        # Check carbs if specified
        if goals.carbs_g_per_day and goals.carbs_g_per_day > 0:
            actual = summary.avg_daily_carbs_g
            target = goals.carbs_g_per_day
            delta_pct = (actual - target) / target if target > 0 else 0
            deltas["carbs"] = delta_pct

            if abs(delta_pct) > self.macro_tolerance:
                violations.append(
                    Violation(
                        violation_type=ViolationType.MACRO,
                        severity="warning",
                        message=f"Daily carbs {actual:.0f}g vs target {target}g ({delta_pct*100:+.1f}%)",
                        affected_items=["carbs"],
                    )
                )

        # Check fat if specified
        if goals.fat_g_per_day and goals.fat_g_per_day > 0:
            actual = summary.avg_daily_fat_g
            target = goals.fat_g_per_day
            delta_pct = (actual - target) / target if target > 0 else 0
            deltas["fat"] = delta_pct

            if abs(delta_pct) > self.macro_tolerance:
                violations.append(
                    Violation(
                        violation_type=ViolationType.MACRO,
                        severity="warning",
                        message=f"Daily fat {actual:.0f}g vs target {target}g ({delta_pct*100:+.1f}%)",
                        affected_items=["fat"],
                    )
                )

        return violations, deltas

    def _check_budget(
        self,
        plan: MealPlan,
        profile: UserProfile,
    ) -> tuple[list[Violation], float]:
        """Check budget constraints."""
        violations = []

        target = profile.constraints.budget_per_week_usd
        actual = plan.cost_summary.weekly_total_usd
        delta = actual - target

        if delta > 0:
            violations.append(
                Violation(
                    violation_type=ViolationType.BUDGET,
                    severity="warning",
                    message=f"Weekly cost ${actual:.2f} exceeds budget ${target:.2f} by ${delta:.2f}",
                    affected_items=["budget"],
                    suggested_fix="Replace expensive recipes with budget-friendly alternatives",
                )
            )

        return violations, delta

    def _check_cook_time(
        self,
        plan: MealPlan,
        profile: UserProfile,
        recipes: dict[str, EnrichedRecipe],
    ) -> list[Violation]:
        """Check cook time constraints."""
        violations = []
        max_time = profile.constraints.max_cook_time_min

        for day in plan.days:
            for meal_type, slot in day.meals.items():
                recipe = recipes.get(slot.recipe_id)
                if not recipe:
                    continue

                cook_time = recipe.normalized.cook_time_min
                if cook_time > max_time:
                    violations.append(
                        Violation(
                            violation_type=ViolationType.TIME,
                            severity="warning",
                            message=f"{recipe.name} takes {cook_time}min (max {max_time}min)",
                            affected_items=[slot.recipe_id],
                            suggested_fix=f"Replace with a quicker recipe (<{max_time}min)",
                        )
                    )

        return violations

    def _check_variety(
        self,
        plan: MealPlan,
        profile: UserProfile,
    ) -> list[Violation]:
        """Check variety constraints."""
        violations = []

        # Count unique recipes per meal type
        dinner_recipes = set()
        all_recipes = {}

        for day in plan.days:
            for meal_type, slot in day.meals.items():
                if meal_type == MealType.DINNER:
                    dinner_recipes.add(slot.recipe_id)

                if slot.recipe_id not in all_recipes:
                    all_recipes[slot.recipe_id] = 0
                all_recipes[slot.recipe_id] += 1

        # Check unique dinners
        min_unique = profile.preferences.variety_min_unique_dinners
        if len(dinner_recipes) < min_unique:
            violations.append(
                Violation(
                    violation_type=ViolationType.VARIETY,
                    severity="warning",
                    message=f"Only {len(dinner_recipes)} unique dinners (minimum {min_unique})",
                    affected_items=list(dinner_recipes),
                    suggested_fix="Add more variety to dinner recipes",
                )
            )

        # Check repetition
        max_repeat = profile.preferences.max_repetition_per_week
        for recipe_id, count in all_recipes.items():
            if count > max_repeat:
                violations.append(
                    Violation(
                        violation_type=ViolationType.VARIETY,
                        severity="warning",
                        message=f"Recipe {recipe_id} repeated {count} times (max {max_repeat})",
                        affected_items=[recipe_id],
                        suggested_fix="Reduce repetition of this recipe",
                    )
                )

        return violations

    def _calculate_scores(
        self,
        plan: MealPlan,
        profile: UserProfile,
        recipes: dict[str, EnrichedRecipe],
        hard_violations: list[Violation],
        soft_violations: list[Violation],
    ) -> EvaluationScores:
        """Calculate objective scores for the plan."""

        # Nutrition score (based on how close to targets)
        nutrition_score = 100.0
        summary = plan.nutrition_summary
        goals = profile.goals

        if goals.calories_per_day > 0:
            cal_diff = abs(summary.avg_daily_kcal - goals.calories_per_day)
            cal_penalty = min(30, (cal_diff / goals.calories_per_day) * 100)
            nutrition_score -= cal_penalty

        if goals.protein_g_per_day > 0:
            prot_diff = abs(summary.avg_daily_protein_g - goals.protein_g_per_day)
            prot_penalty = min(30, (prot_diff / goals.protein_g_per_day) * 100)
            nutrition_score -= prot_penalty

        nutrition_score = max(0, nutrition_score)

        # Budget score
        budget_score = 100.0
        target_budget = profile.constraints.budget_per_week_usd
        actual_cost = plan.cost_summary.weekly_total_usd

        if actual_cost > target_budget:
            over_pct = ((actual_cost - target_budget) / target_budget) * 100
            budget_score = max(0, 100 - over_pct * 2)
        else:
            # Under budget is good
            under_pct = ((target_budget - actual_cost) / target_budget) * 100
            budget_score = min(100, 100 + under_pct * 0.5)

        # Time score
        time_score = 100.0
        max_time = profile.constraints.max_cook_time_min
        time_violations_count = sum(
            1 for v in soft_violations if v.violation_type == ViolationType.TIME
        )
        time_score = max(0, 100 - time_violations_count * 15)

        # Variety score
        variety_score = 100.0
        variety_violations_count = sum(
            1 for v in soft_violations if v.violation_type == ViolationType.VARIETY
        )
        variety_score = max(0, 100 - variety_violations_count * 20)

        # Overlap score (ingredient reuse efficiency)
        overlap_score = 50.0  # Base score
        savings = plan.cost_summary.ingredient_overlap_savings_usd
        if savings > 5:
            overlap_score = min(100, 50 + savings * 5)

        # Overall score (weighted average)
        # Hard violations tank the score
        hard_penalty = len(hard_violations) * 30

        overall = (
            nutrition_score * 0.30
            + budget_score * 0.25
            + time_score * 0.15
            + variety_score * 0.15
            + overlap_score * 0.15
            - hard_penalty
        )
        overall = max(0, min(100, overall))

        return EvaluationScores(
            nutrition_score=round(nutrition_score, 1),
            budget_score=round(budget_score, 1),
            time_score=round(time_score, 1),
            variety_score=round(variety_score, 1),
            overlap_score=round(overlap_score, 1),
            overall_score=round(overall, 1),
        )

    def _generate_recommendations(
        self,
        hard_violations: list[Violation],
        soft_violations: list[Violation],
        macro_deltas: dict[str, float],
        budget_delta: float,
    ) -> list[str]:
        """Generate actionable recommendations."""
        recommendations = []

        # Hard violations first
        for v in hard_violations:
            if v.suggested_fix:
                recommendations.append(v.suggested_fix)

        # Budget recommendations
        if budget_delta > 10:
            recommendations.append(
                "Consider cheaper protein sources like eggs, beans, or tofu"
            )
            recommendations.append(
                "Look for recipes with ingredient overlap to reduce waste"
            )

        # Macro recommendations
        if macro_deltas.get("protein", 0) < -0.15:
            recommendations.append(
                "Add more protein-rich foods: chicken, fish, eggs, legumes"
            )
        elif macro_deltas.get("protein", 0) > 0.20:
            recommendations.append(
                "Consider reducing protein portions or swapping for plant-based options"
            )

        if macro_deltas.get("calories", 0) < -0.15:
            recommendations.append("Add calorie-dense foods or increase portion sizes")
        elif macro_deltas.get("calories", 0) > 0.15:
            recommendations.append("Consider lighter recipes or smaller portions")

        return recommendations


# Convenience function
def evaluate_plan(
    plan: MealPlan,
    profile: UserProfile,
    recipes: dict[str, EnrichedRecipe],
) -> EvaluationReport:
    """Evaluate a meal plan."""
    evaluator = PlanEvaluator()
    return evaluator.evaluate(plan, profile, recipes)

