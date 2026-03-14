"""
Constraint evaluators for meal plan testing.

These evaluators check that generated plans meet user constraints.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from src.api.models import EnrichedRecipe, MealPlan, UserProfile


@dataclass
class EvalResult:
    """Result of an evaluation check."""

    name: str
    passed: bool
    message: str
    severity: str = "medium"
    details: Optional[dict] = None


class ConstraintEvaluator:
    """Evaluates meal plans against user constraints."""

    def __init__(self):
        self.results: list[EvalResult] = []

    def evaluate(
        self,
        plan: MealPlan,
        profile: UserProfile,
        recipes: dict[str, EnrichedRecipe],
    ) -> list[EvalResult]:
        """Run all constraint evaluations."""
        self.results = []

        self._check_allergens(plan, profile, recipes)
        self._check_diet_compliance(plan, profile, recipes)
        self._check_budget(plan, profile)
        self._check_cook_time(plan, profile, recipes)
        self._check_variety(plan, profile)
        self._check_dislikes(plan, profile, recipes)

        return self.results

    def _check_allergens(
        self,
        plan: MealPlan,
        profile: UserProfile,
        recipes: dict[str, EnrichedRecipe],
    ):
        """Check that no allergens appear in the plan."""
        allergens = set(a.lower() for a in profile.allergens)

        if not allergens:
            self.results.append(
                EvalResult(
                    name="allergen_safety",
                    passed=True,
                    message="No allergens to check",
                    severity="critical",
                )
            )
            return

        found_allergens = []
        for day in plan.days:
            for meal_type, slot in day.meals.items():
                recipe = recipes.get(slot.recipe_id)
                if not recipe:
                    continue

                for ing in recipe.normalized.ingredients:
                    ing_allergens = set(a.lower() for a in ing.allergen_flags)
                    matches = allergens.intersection(ing_allergens)
                    if matches:
                        found_allergens.append({
                            "day": day.day.value,
                            "meal": meal_type.value,
                            "recipe": recipe.name,
                            "ingredient": ing.display_name,
                            "allergens": list(matches),
                        })

        if found_allergens:
            self.results.append(
                EvalResult(
                    name="allergen_safety",
                    passed=False,
                    message=f"Found {len(found_allergens)} allergen violations",
                    severity="critical",
                    details={"violations": found_allergens},
                )
            )
        else:
            self.results.append(
                EvalResult(
                    name="allergen_safety",
                    passed=True,
                    message="No allergens found in plan",
                    severity="critical",
                )
            )

    def _check_diet_compliance(
        self,
        plan: MealPlan,
        profile: UserProfile,
        recipes: dict[str, EnrichedRecipe],
    ):
        """Check that meals comply with diet restrictions."""
        diets = [d.value for d in profile.diet]

        # Define restricted ingredients per diet
        restrictions = {
            "vegetarian": ["chicken", "beef", "pork", "fish", "meat", "bacon"],
            "vegan": ["chicken", "beef", "pork", "fish", "meat", "egg", "milk", "cheese", "butter"],
            "pescatarian": ["chicken", "beef", "pork", "meat", "bacon"],
        }

        violations = []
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
                        for restricted_item in restricted:
                            if restricted_item in ing_name:
                                violations.append({
                                    "day": day.day.value,
                                    "meal": meal_type.value,
                                    "recipe": recipe.name,
                                    "ingredient": ing.display_name,
                                    "diet": diet,
                                    "restricted": restricted_item,
                                })

        if violations:
            self.results.append(
                EvalResult(
                    name="diet_compliance",
                    passed=False,
                    message=f"Found {len(violations)} diet violations",
                    severity="critical",
                    details={"violations": violations},
                )
            )
        else:
            self.results.append(
                EvalResult(
                    name="diet_compliance",
                    passed=True,
                    message="All meals comply with diet restrictions",
                    severity="critical",
                )
            )

    def _check_budget(self, plan: MealPlan, profile: UserProfile):
        """Check that weekly cost is within budget."""
        budget = profile.constraints.budget_per_week_usd
        actual = plan.cost_summary.weekly_total_usd
        delta = actual - budget

        passed = delta <= 0
        self.results.append(
            EvalResult(
                name="budget_compliance",
                passed=passed,
                message=f"Weekly cost ${actual:.2f} vs budget ${budget:.2f}",
                severity="high",
                details={
                    "budget": budget,
                    "actual": actual,
                    "delta": delta,
                    "over_percent": (delta / budget * 100) if budget > 0 else 0,
                },
            )
        )

    def _check_cook_time(
        self,
        plan: MealPlan,
        profile: UserProfile,
        recipes: dict[str, EnrichedRecipe],
    ):
        """Check that all recipes are within max cook time."""
        max_time = profile.constraints.max_cook_time_min
        violations = []

        for day in plan.days:
            for meal_type, slot in day.meals.items():
                recipe = recipes.get(slot.recipe_id)
                if not recipe:
                    continue

                cook_time = recipe.normalized.cook_time_min
                if cook_time > max_time:
                    violations.append({
                        "day": day.day.value,
                        "meal": meal_type.value,
                        "recipe": recipe.name,
                        "cook_time": cook_time,
                        "max_allowed": max_time,
                    })

        if violations:
            self.results.append(
                EvalResult(
                    name="time_constraints",
                    passed=False,
                    message=f"Found {len(violations)} recipes exceeding time limit",
                    severity="medium",
                    details={"violations": violations},
                )
            )
        else:
            self.results.append(
                EvalResult(
                    name="time_constraints",
                    passed=True,
                    message=f"All recipes within {max_time}min limit",
                    severity="medium",
                )
            )

    def _check_variety(self, plan: MealPlan, profile: UserProfile):
        """Check variety requirements."""
        min_unique = profile.preferences.variety_min_unique_dinners

        dinner_recipes = set()
        for day in plan.days:
            dinner = day.meals.get("dinner") or day.meals.get("DINNER")
            if dinner:
                dinner_recipes.add(dinner.recipe_id)

        unique_count = len(dinner_recipes)
        passed = unique_count >= min_unique

        self.results.append(
            EvalResult(
                name="variety_requirements",
                passed=passed,
                message=f"{unique_count} unique dinners (min {min_unique})",
                severity="medium",
                details={
                    "unique_dinners": unique_count,
                    "required": min_unique,
                    "dinner_recipes": list(dinner_recipes),
                },
            )
        )

    def _check_dislikes(
        self,
        plan: MealPlan,
        profile: UserProfile,
        recipes: dict[str, EnrichedRecipe],
    ):
        """Check that disliked ingredients are not present."""
        dislikes = set(d.lower() for d in profile.dislikes)

        if not dislikes:
            return

        found = []
        for day in plan.days:
            for meal_type, slot in day.meals.items():
                recipe = recipes.get(slot.recipe_id)
                if not recipe:
                    continue

                for ing in recipe.normalized.ingredients:
                    ing_name = ing.display_name.lower()
                    for dislike in dislikes:
                        if dislike in ing_name:
                            found.append({
                                "day": day.day.value,
                                "meal": meal_type.value,
                                "recipe": recipe.name,
                                "ingredient": ing.display_name,
                                "dislike": dislike,
                            })

        if found:
            self.results.append(
                EvalResult(
                    name="dislikes_avoided",
                    passed=False,
                    message=f"Found {len(found)} disliked ingredients",
                    severity="low",
                    details={"found": found},
                )
            )


def run_golden_tests(
    plans: dict[str, MealPlan],
    golden_path: Path = Path("evals/datasets/golden_profiles.json"),
) -> dict:
    """
    Run evaluation against golden test profiles.

    Args:
        plans: Dict mapping profile_id to generated MealPlan
        golden_path: Path to golden profiles JSON

    Returns:
        Dict with test results
    """
    with open(golden_path) as f:
        golden = json.load(f)

    evaluator = ConstraintEvaluator()
    results = {"profiles": {}, "summary": {"passed": 0, "failed": 0, "total": 0}}

    for profile_data in golden["profiles"]:
        profile_id = profile_data["profile_id"]

        if profile_id not in plans:
            results["profiles"][profile_id] = {
                "status": "skipped",
                "reason": "No plan generated",
            }
            continue

        plan = plans[profile_id]
        profile = UserProfile(**profile_data)

        eval_results = evaluator.evaluate(plan, profile, plan.recipes)

        profile_passed = all(r.passed for r in eval_results if r.severity == "critical")
        results["profiles"][profile_id] = {
            "status": "passed" if profile_passed else "failed",
            "checks": [
                {
                    "name": r.name,
                    "passed": r.passed,
                    "message": r.message,
                    "severity": r.severity,
                }
                for r in eval_results
            ],
        }

        if profile_passed:
            results["summary"]["passed"] += 1
        else:
            results["summary"]["failed"] += 1
        results["summary"]["total"] += 1

    return results

