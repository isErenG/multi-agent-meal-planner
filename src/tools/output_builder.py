import logging
from collections import defaultdict

from src.api.models import (
    DayOfWeek,
    DayPlan,
    EnrichedRecipe,
    MealPlan,
    MealType,
    PrepSchedule,
    PrepTask,
    ShoppingItem,
    ShoppingList,
    UserProfile,
    UserSchedule,
)
from src.tools.normalization.ingredient_map import get_ingredient_mapper
from src.tools.pricing.local_prices import get_unit_price

logger = logging.getLogger(__name__)


class ShoppingListBuilder:
    """Builds aggregated shopping lists from meal plans."""

    # Category display order
    CATEGORY_ORDER = [
        "protein",
        "dairy",
        "vegetable",
        "fruit",
        "grains",
        "oil",
        "seasoning",
        "nuts",
        "other",
        "unknown",
    ]

    def build(
            self,
            plan: MealPlan,
            recipes: dict[str, EnrichedRecipe],
    ) -> ShoppingList:
        """
        Build a shopping list from a meal plan.

        Aggregates ingredients across all recipes and groups by category.
        """
        # Aggregate ingredients
        ingredient_totals: dict[str, dict] = {}

        for day in plan.days:
            for meal_type, slot in day.meals.items():
                recipe = recipes.get(slot.recipe_id)
                if not recipe:
                    continue

                servings_multiplier = slot.servings
                base_servings = recipe.normalized.servings or 4

                for ing in recipe.normalized.ingredients:
                    canonical_id = ing.canonical_id

                    if canonical_id not in ingredient_totals:
                        ingredient_totals[canonical_id] = {
                            "canonical_id": canonical_id,
                            "display_name": ing.display_name,
                            "total_grams": 0,
                            "category": self._get_category(canonical_id),
                            "estimated_cost_usd": 0,
                            "used_in_recipes": set(),
                        }

                    # Add scaled amount
                    grams_per_serving = ing.grams / base_servings
                    ingredient_totals[canonical_id][
                        "total_grams"
                    ] += grams_per_serving * servings_multiplier
                    ingredient_totals[canonical_id]["used_in_recipes"].add(
                        recipe.name
                    )

        # Calculate costs and build items
        items = []
        total_cost = 0.0

        for data in ingredient_totals.values():
            # Estimate cost from recipe cost data
            cost = self._estimate_ingredient_cost(
                data["canonical_id"], data["total_grams"], recipes
            )
            data["estimated_cost_usd"] = cost
            total_cost += cost

            items.append(
                ShoppingItem(
                    canonical_id=data["canonical_id"],
                    display_name=data["display_name"],
                    total_grams=round(data["total_grams"], 1),
                    display_quantity=self._format_quantity(data["total_grams"]),
                    category=data["category"],
                    estimated_cost_usd=round(cost, 2),
                    used_in_recipes=list(data["used_in_recipes"]),
                )
            )

        # Sort by category then name
        items.sort(
            key=lambda x: (
                self.CATEGORY_ORDER.index(x.category)
                if x.category in self.CATEGORY_ORDER
                else 100,
                x.display_name,
            )
        )

        # Group by category
        categories: dict[str, list[ShoppingItem]] = defaultdict(list)
        for item in items:
            categories[item.category].append(item)

        return ShoppingList(
            items=items,
            total_estimated_cost_usd=round(total_cost, 2),
            categories=dict(categories),
        )

    def _get_category(self, canonical_id: str) -> str:
        """Get category for an ingredient."""
        mapper = get_ingredient_mapper()
        return mapper.get_category(canonical_id)

    def _estimate_ingredient_cost(
            self,
            canonical_id: str,
            grams: float,
            recipes: dict[str, EnrichedRecipe],
    ) -> float:
        """Estimate cost for an ingredient amount."""
        estimate = get_unit_price(canonical_id, grams)
        return estimate.usd_total

    def _format_quantity(self, grams: float) -> str:
        """Format grams into a readable quantity."""
        if grams < 50:
            return f"{grams:.0f}g"
        elif grams < 1000:
            return f"{grams:.0f}g"
        else:
            return f"{grams / 1000:.1f}kg"


class PrepScheduleBuilder:
    """Builds prep schedules optimized for batching."""

    def build(
            self,
            plan: MealPlan,
            recipes: dict[str, EnrichedRecipe],
            schedule: UserSchedule,
    ) -> PrepSchedule:
        """
        Build a prep schedule for a meal plan.

        Optimizes for batch cooking on designated cook days.
        """
        tasks = []
        cook_days = [d for d in schedule.cook_days]

        if not cook_days:
            # Default to Sunday and Wednesday
            cook_days = [DayOfWeek.SUN, DayOfWeek.WED]

        # Group recipes by when they're needed
        recipe_usage: dict[str, list[tuple[DayOfWeek, MealType]]] = defaultdict(list)

        for day in plan.days:
            for meal_type, slot in day.meals.items():
                recipe_usage[slot.recipe_id].append((day.day, meal_type))

        # Assign prep tasks to cook days
        task_id = 0

        for recipe_id, usage in recipe_usage.items():
            recipe = recipes.get(recipe_id)
            if not recipe:
                continue

            # Find the best cook day (before first use)
            first_use_day = usage[0][0]
            prep_day = self._find_prep_day(first_use_day, cook_days)

            # Calculate total servings needed
            total_servings = len(usage)

            task_id += 1
            tasks.append(
                PrepTask(
                    task_id=f"task_{task_id}",
                    recipe_id=recipe_id,
                    recipe_name=recipe.name,
                    description=f"Prepare {recipe.name} ({total_servings} servings)",
                    duration_min=recipe.normalized.cook_time_min
                                 + recipe.normalized.prep_time_min,
                    day=prep_day,
                    time_slot=schedule.time_windows[0] if schedule.time_windows else None,
                    batch_servings=total_servings,
                )
            )

        # Sort by day
        day_order = list(DayOfWeek)
        tasks.sort(key=lambda t: day_order.index(t.day))

        # Calculate total time
        total_time = sum(t.duration_min for t in tasks)

        # Group by day
        by_day: dict[DayOfWeek, list[PrepTask]] = defaultdict(list)
        for task in tasks:
            by_day[task.day].append(task)

        return PrepSchedule(
            tasks=tasks,
            total_cook_time_min=total_time,
            by_day=dict(by_day),
        )

    def _find_prep_day(
            self, first_use: DayOfWeek, cook_days: list[DayOfWeek]
    ) -> DayOfWeek:
        """Find the best prep day for a recipe."""
        day_order = list(DayOfWeek)
        first_use_idx = day_order.index(first_use)

        # Find cook day before or on first use
        best_day = cook_days[0]
        best_diff = 7

        for cook_day in cook_days:
            cook_idx = day_order.index(cook_day)
            diff = (first_use_idx - cook_idx) % 7

            if 0 <= diff < best_diff:
                best_day = cook_day
                best_diff = diff

        return best_day


# Convenience functions
def build_shopping_list(
        plan: MealPlan,
        recipes: dict[str, EnrichedRecipe],
) -> ShoppingList:
    """Build a shopping list from a meal plan."""
    builder = ShoppingListBuilder()
    return builder.build(plan, recipes)


def build_prep_schedule(
        plan: MealPlan,
        recipes: dict[str, EnrichedRecipe],
        schedule: UserSchedule,
) -> PrepSchedule:
    """Build a prep schedule from a meal plan."""
    builder = PrepScheduleBuilder()
    return builder.build(plan, recipes, schedule)
