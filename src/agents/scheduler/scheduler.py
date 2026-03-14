from __future__ import annotations

import json
import logging
from collections import defaultdict
from typing import Optional

from src.agents.base import BaseAgent
from src.agents.scheduler.models import (
    ScheduleAnalysis,
    ScheduleChange,
    ScheduleRecommendations,
)
from src.api.models import (
    DayOfWeek,
    DayPlan,
    EnrichedRecipe,
    MealSlot,
    MealType,
    UserProfile,
)
from src.orchestration.state import PlanState

logger = logging.getLogger(__name__)

DAYS_ORDER = [
    DayOfWeek.MON,
    DayOfWeek.TUE,
    DayOfWeek.WED,
    DayOfWeek.THU,
    DayOfWeek.FRI,
    DayOfWeek.SAT,
    DayOfWeek.SUN,
]


class SchedulerAgent(BaseAgent):
    """
    LLM-powered Scheduler Agent.

    Optimizes meal prep timing, batch cooking, and variety
    based on user's availability and preferences.
    """

    name = "scheduler"

    system_prompt = """You are an expert meal prep scheduler. Your job is to optimize when meals
are prepared and eaten throughout the week.

Consider:
1. User's designated cook days - batch cook on these days
2. Variety - don't repeat the same meal too often
3. Leftover management - some meals are better as leftovers than others
4. Prep time distribution - don't overload any single day
5. Practical considerations - cook proteins early in week, they don't last as long

Strategies for variety:
- Mix cuisines throughout the week
- Alternate protein sources (chicken, beef, fish, vegetarian)
- If a recipe repeats, try to space it out (not consecutive days)

Batch cooking tips:
- Grains and beans batch well
- Roasted vegetables can be prepped ahead
- Some proteins (chicken, beef) can be cooked in bulk

Be practical and consider real-world constraints like food freshness.
"""

    def __init__(self, model_name: Optional[str] = None, temperature: float = 0.5):
        super().__init__(
            tools=[],  # Scheduler uses reasoning only
            model_name=model_name,
            temperature=temperature,
        )

    async def analyze_schedule(
            self,
            plan: list[DayPlan],
            profile: UserProfile,
            recipes: dict,
    ) -> ScheduleAnalysis:
        """Analyze the current schedule for variety and optimization opportunities."""
        schedule_data: list[dict] = []
        recipe_counts: dict[str, int] = defaultdict(int)
        total_prep_time = 0
        prep_by_day: dict[str, int] = defaultdict(int)

        for day in plan:
            day_meals: list[dict] = []
            day_prep_time = 0

            for meal_type, slot in day.meals.items():
                recipe = recipes.get(slot.recipe_id)
                recipe_counts[slot.recipe_name] += 1

                if recipe:
                    cook_time = (recipe.normalized.cook_time_min or 0) + (recipe.normalized.prep_time_min or 0)
                    day_prep_time += cook_time
                    day_meals.append(
                        {
                            "meal": meal_type.value,
                            "recipe": slot.recipe_name,
                            "cuisine": recipe.normalized.cuisine,
                            "cook_time_min": recipe.normalized.cook_time_min,
                            "is_leftover": slot.is_leftover,
                            "prep_day": slot.prep_day.value if slot.prep_day else None,
                        }
                    )

            total_prep_time += day_prep_time
            prep_by_day[day.day.value] = day_prep_time
            schedule_data.append(
                {"day": day.day.value, "meals": day_meals, "total_prep_time_minutes": day_prep_time}
            )

        max_rep = getattr(profile.preferences, "max_repetition_per_week", 2) or 2
        repeated = [name for name, count in recipe_counts.items() if count > max_rep]

        unique_dinners = len(
            {
                slot.recipe_name
                for day in plan
                for mt, slot in day.meals.items()
                if mt == MealType.DINNER
            }
        )

        busiest_day = max(prep_by_day, key=prep_by_day.get) if prep_by_day else "N/A"

        prompt = f"""Analyze this meal schedule:

**User's Cook Days:** {', '.join(d.value for d in profile.schedule.cook_days) if profile.schedule.cook_days else 'Not specified'}
**Batch Cooking Preferred:** {profile.schedule.batch_cooking_preferred}
**Minimum Unique Dinners:** {profile.preferences.variety_min_unique_dinners}
**Max Repetition Per Week:** {max_rep}

**Weekly Schedule:**
{json.dumps(schedule_data, indent=2)}

**Recipe Repetition:**
{json.dumps(dict(recipe_counts), indent=2)}

Analyze:
1. Is variety adequate? (Score 1-10)
2. Which recipes are repeated too often?
3. What are the batch cooking opportunities?
4. Is prep time well distributed across days?
5. Any scheduling concerns?"""

        response = await self.llm.ainvoke(self.get_messages(prompt))

        parse_prompt = f"""Extract schedule analysis into the required schema from:

{response.content}

Facts:
- unique_dinners={unique_dinners}
- total_prep_time_minutes={total_prep_time}
- repeated_recipes={repeated}
- busiest_day={busiest_day}"""

        return await self.invoke_with_structured_output(parse_prompt, ScheduleAnalysis)

    async def get_schedule_recommendations(
            self,
            plan: list[DayPlan],
            profile: UserProfile,
            recipes: dict,
            analysis: ScheduleAnalysis,
    ) -> ScheduleRecommendations:
        """Get recommendations to optimize the schedule."""
        schedule_details: list[dict] = []
        for day in plan:
            for meal_type, slot in day.meals.items():
                recipe = recipes.get(slot.recipe_id)
                schedule_details.append(
                    {
                        "day": day.day.value,
                        "meal_type": meal_type.value,
                        "recipe_id": slot.recipe_id,
                        "recipe_name": slot.recipe_name,
                        "servings": slot.servings,
                        "is_leftover": slot.is_leftover,
                        "prep_day": slot.prep_day.value if slot.prep_day else None,
                        "cuisine": recipe.normalized.cuisine if recipe else None,
                        "cook_time_min": recipe.normalized.cook_time_min if recipe else 0,
                    }
                )

        swap_pool = []
        for rid, r in list(recipes.items())[:25]:
            swap_pool.append(
                {
                    "id": getattr(r, "recipe_id", rid),
                    "name": r.name,
                    "cuisine": r.normalized.cuisine,
                    "cook_time_min": r.normalized.cook_time_min,
                }
            )

        prompt = f"""Optimize this meal schedule based on the analysis:

**Analysis Results:**
- Variety score: {analysis.variety_score}/10
- Unique dinners: {analysis.unique_dinners} (target: {profile.preferences.variety_min_unique_dinners})
- Over-repeated recipes: {', '.join(analysis.repeated_recipes) if analysis.repeated_recipes else 'None'}
- Busiest day: {analysis.busiest_day}

**User's Schedule Preferences:**
- Cook days: {', '.join(d.value for d in profile.schedule.cook_days) if profile.schedule.cook_days else 'Any'}
- Batch cooking: {profile.schedule.batch_cooking_preferred}
- Available time windows: {', '.join(profile.schedule.time_windows) if profile.schedule.time_windows else 'Not specified'}

**Current Schedule:**
{json.dumps(schedule_details, indent=2)}

**Available Recipes for Swaps:**
{json.dumps(swap_pool, indent=2)}

Provide specific recommendations:
1. Which meals should be swapped for better variety?
2. Which recipes should be batch cooked and on which days?
3. Which meals should be marked as leftovers?
4. How to better distribute prep time?"""

        response = await self.llm.ainvoke(self.get_messages(prompt))

        return await self.invoke_with_structured_output(
            f"Extract schedule recommendations into the schema from:\n{response.content}",
            ScheduleRecommendations,
        )


# =============================================================================
# STATE-BASED FUNCTIONS (for graph integration)
# =============================================================================


def _parse_day_of_week(value: Optional[str]) -> Optional[DayOfWeek]:
    if not value:
        return None
    v = value.strip().lower()
    try:
        return DayOfWeek(v)
    except Exception:
        # Some LLMs return MON/TUE...
        v2 = v[:3]
        try:
            return DayOfWeek(v2)
        except Exception:
            return None


def _find_recipe(recipes: dict, token: str):
    """Find recipe by id key / recipe_id / name."""
    if not token:
        return None

    tok = token.strip()
    tok_l = tok.lower()

    # By dict key
    if tok in recipes:
        return recipes[tok]

    # By recipe_id field (if present)
    for rid, r in recipes.items():
        if getattr(r, "recipe_id", rid) == tok:
            return r

    # By name
    for r in recipes.values():
        if getattr(r, "name", "").lower() == tok_l:
            return r

    return None


async def optimize_schedule(state: PlanState) -> list[DayPlan]:
    """Optimize the meal plan schedule using the LLM Scheduler agent."""
    profile = state.profile
    recipes = state.enriched_recipes
    current_plan = state.draft_plan.copy()

    if not profile or not recipes:
        return current_plan

    agent = SchedulerAgent()

    try:
        analysis = await agent.analyze_schedule(current_plan, profile, recipes)

        logger.info(
            "Schedule analysis: variety=%s/10, unique_dinners=%s, repeated=%s",
            analysis.variety_score,
            analysis.unique_dinners,
            len(analysis.repeated_recipes),
        )

        needs_optimization = (
                analysis.variety_score < 7
                or analysis.unique_dinners < profile.preferences.variety_min_unique_dinners
                or len(analysis.repeated_recipes) > 0
        )

        if not needs_optimization and not profile.schedule.batch_cooking_preferred:
            logger.info("Schedule is already optimized")
            return current_plan

        recommendations = await agent.get_schedule_recommendations(
            current_plan, profile, recipes, analysis
        )

        # Index changes for fast lookup
        change_map: dict[tuple[str, str], ScheduleChange] = {}
        for c in recommendations.changes:
            change_map[(c.day.lower(), c.meal_type.lower())] = c

        new_plan: list[DayPlan] = []
        for day in current_plan:
            new_meals: dict[MealType, MealSlot] = {}

            for meal_type, slot in day.meals.items():
                change = change_map.get((day.day.value.lower(), meal_type.value.lower()))
                if not change:
                    new_meals[meal_type] = slot
                    continue

                # Swap
                if change.change_type == "swap" and change.new_recipe:
                    new_recipe = _find_recipe(recipes, change.new_recipe)
                    if new_recipe:
                        new_meals[meal_type] = MealSlot(
                            recipe_id=getattr(new_recipe, "recipe_id", slot.recipe_id),
                            recipe_name=new_recipe.name,
                            servings=slot.servings,
                            is_leftover=change.is_leftover,
                            prep_day=_parse_day_of_week(change.prep_day) or slot.prep_day,
                        )
                        logger.info("Schedule swap: %s -> %s", slot.recipe_name, new_recipe.name)
                        continue  # done

                # Mark leftovers / reassign prep
                if change.change_type in {"mark_leftover", "reassign_prep"}:
                    new_meals[meal_type] = MealSlot(
                        recipe_id=slot.recipe_id,
                        recipe_name=slot.recipe_name,
                        servings=slot.servings,
                        is_leftover=change.is_leftover,
                        prep_day=_parse_day_of_week(change.prep_day) or slot.prep_day,
                    )
                    continue

                # Unknown change or failed swap
                new_meals[meal_type] = slot

            new_plan.append(DayPlan(day=day.day, meals=new_meals))

        return new_plan

    except Exception as e:
        logger.error(f"Scheduler agent error: {e}", exc_info=True)
        return current_plan


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================


def calculate_weekly_prep_time(
        plan: list[DayPlan],
        recipes: dict[str, EnrichedRecipe],
) -> dict:
    """Calculate total prep time and breakdown by day."""
    by_day: dict[str, int] = defaultdict(int)
    total = 0
    prep_days_seen: dict[str, bool] = {}

    for day in plan:
        for _, slot in day.meals.items():
            recipe = recipes.get(slot.recipe_id)
            if not recipe:
                continue

            prep_day = slot.prep_day or day.day
            recipe_key = f"{slot.recipe_id}:{prep_day.value}"

            if recipe_key not in prep_days_seen:
                prep_days_seen[recipe_key] = True
                cook_time = (recipe.normalized.cook_time_min or 0) + (recipe.normalized.prep_time_min or 0)
                by_day[prep_day.value] += cook_time
                total += cook_time

    return {
        "total_minutes": total,
        "by_day": dict(by_day),
        "average_per_cook_day": total / max(len(by_day), 1),
    }
