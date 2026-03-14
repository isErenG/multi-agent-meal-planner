from __future__ import annotations

import json
import logging
from typing import Optional

from src.agents.base import BaseAgent
from src.agents.budgeter.models import (
    BudgetRecommendations,
    BudgetSwap,
    CostAnalysis,
)
from src.agents.tools import get_budgeter_tools
from src.api.models import (
    DayPlan,
    MealSlot,
    MealType,
    UserProfile,
)
from src.orchestration.state import PlanState

logger = logging.getLogger(__name__)


class BudgeterAgent(BaseAgent):
    """
    LLM-powered Budget Agent.

    Uses BaseAgent.invoke_tool_loop() to execute tool calls in a version-tolerant way
    (no dependency on LangChain AgentExecutor APIs).
    """

    name = "budgeter"

    system_prompt = """You are an expert budget optimization AI for meal planning. Your job is to help
users stick to their food budget while maintaining a nutritious and enjoyable meal plan.

You have access to tools to look up ingredient prices and search for recipes.

When analyzing costs, consider:
1. Total weekly cost vs budget constraint
2. Which meals are most expensive and why
3. Ingredient overlap - using the same ingredients across meals saves money
4. Cost per serving vs nutritional value (protein per dollar, etc.)
5. Seasonal and common ingredients tend to be cheaper

When recommending swaps:
- Find recipes with similar nutritional profiles but lower cost
- Prefer swaps that increase ingredient overlap with other meals
- Consider batch cooking opportunities
- Don't sacrifice too much nutrition for cost savings
- Chicken, beans, eggs, and seasonal vegetables are budget-friendly proteins

Be specific with costs and savings estimates based on actual price data.
"""

    def __init__(self, model_name: Optional[str] = None, temperature: float = 0.3):
        super().__init__(
            tools=get_budgeter_tools(),
            model_name=model_name,
            temperature=temperature,
        )

    async def analyze_costs(
        self,
        plan: list[DayPlan],
        profile: UserProfile,
        recipes: dict,
    ) -> CostAnalysis:
        """
        Analyze the cost of a meal plan.
        """
        cost_details: list[dict] = []
        total_cost = 0.0
        cost_by_type = {"breakfast": 0.0, "lunch": 0.0, "dinner": 0.0, "snack": 0.0}

        for day in plan:
            for meal_type, slot in day.meals.items():
                recipe = recipes.get(slot.recipe_id)
                if not recipe:
                    continue

                meal_cost = float(recipe.cost.usd_per_serving) * float(slot.servings)
                total_cost += meal_cost
                cost_by_type[meal_type.value] += meal_cost
                cost_details.append(
                    {
                        "day": day.day.value,
                        "meal_type": meal_type.value,
                        "recipe": slot.recipe_name,
                        "cost": round(meal_cost, 2),
                    }
                )

        cost_details.sort(key=lambda x: x["cost"], reverse=True)

        prompt = f"""Analyze this meal plan's costs:

**Budget:** ${profile.constraints.budget_per_week_usd}/week
**Current Total:** ${total_cost:.2f}

**Cost by Meal Type:**
{json.dumps(cost_by_type, indent=2)}

**All Meals (sorted by cost):**
{json.dumps(cost_details[:10], indent=2)}

Use the get_ingredient_price tool if you need to understand why certain meals are expensive.

Provide a detailed cost analysis including:
1. Whether the plan is within budget
2. Which meal types cost the most
3. Which specific meals are driving up costs
4. Key expensive ingredients"""

        output_text = await self.invoke_tool_loop(prompt, max_iterations=8)

        parse_prompt = f"""Extract cost analysis from:

{output_text}

Budget: ${profile.constraints.budget_per_week_usd}
Actual total: ${total_cost:.2f}"""

        return await self.invoke_with_structured_output(parse_prompt, CostAnalysis)

    async def get_budget_recommendations(
        self,
        plan: list[DayPlan],
        profile: UserProfile,
        recipes: dict,
        analysis: CostAnalysis,
    ) -> BudgetRecommendations:
        """
        Get recommendations to bring the plan within budget.
        """
        if analysis.over_budget_amount <= 0:
            return BudgetRecommendations(
                can_meet_budget=True,
                total_potential_savings=0.0,
                recommended_swaps=[],
                portion_reductions=[],
                ingredient_overlap_tips=[],
                overall_strategy="Plan is already within budget.",
            )

        meal_details: list[dict] = []
        for day in plan:
            for meal_type, slot in day.meals.items():
                recipe = recipes.get(slot.recipe_id)
                if not recipe:
                    continue

                meal_details.append(
                    {
                        "day": day.day.value,
                        "meal_type": meal_type.value,
                        "recipe_id": slot.recipe_id,
                        "recipe_name": slot.recipe_name,
                        "cost_per_serving": float(recipe.cost.usd_per_serving),
                        "total_cost": float(recipe.cost.usd_per_serving) * float(slot.servings),
                        "servings": float(slot.servings),
                        "protein_g": float(recipe.nutrition.per_serving.protein_g),
                    }
                )

        prompt = f"""The meal plan is ${analysis.over_budget_amount:.2f} over budget.
Find ways to reduce costs.

**Budget:** ${profile.constraints.budget_per_week_usd}/week
**Current Total:** ${analysis.total_weekly_cost:.2f}
**Need to Save:** ${analysis.over_budget_amount:.2f}

**Most Expensive Meals:**
{', '.join(analysis.most_expensive_meals)}

**All Meals:**
{json.dumps(meal_details, indent=2)}

**User Constraints:**
- Diet: {', '.join(d.value for d in profile.diet)}
- Max cook time: {profile.constraints.max_cook_time_min} min

Use the search_recipes tool to find cheaper alternatives for expensive meals.
Use get_recipe_details to verify costs and nutrition of alternatives.

Provide specific swap recommendations with:
1. Which meals to swap
2. What to swap them with (include recipe IDs)
3. How much each swap saves
4. Ensure swaps maintain reasonable nutrition"""

        output_text = await self.invoke_tool_loop(prompt, max_iterations=12)

        return await self.invoke_with_structured_output(
            f"Extract budget recommendations from:\n{output_text}\nNeed to save: ${analysis.over_budget_amount:.2f}",
            BudgetRecommendations,
        )


# =============================================================================
# STATE-BASED FUNCTIONS (for graph integration)
# =============================================================================


async def optimize_for_budget(state: PlanState) -> list[DayPlan]:
    """
    Optimize the meal plan to meet budget constraints.

    Uses LLM Budgeter agent to find cost-effective swaps.
    """
    profile = state.profile
    recipes = state.enriched_recipes
    current_plan = state.draft_plan.copy()

    if not profile or not recipes:
        return current_plan

    agent = BudgeterAgent()

    try:
        analysis = await agent.analyze_costs(current_plan, profile, recipes)

        logger.info(
            f"Cost analysis: ${analysis.total_weekly_cost:.2f} "
            f"(budget: ${analysis.budget:.2f}, "
            f"over by: ${analysis.over_budget_amount:.2f})"
        )

        if analysis.over_budget_amount <= 0:
            logger.info("Plan is within budget")
            return current_plan

        recommendations = await agent.get_budget_recommendations(
            current_plan, profile, recipes, analysis
        )

        if not recommendations.can_meet_budget:
            logger.warning(f"Cannot meet budget: {recommendations.overall_strategy}")

        new_plan: list[DayPlan] = []
        for day in current_plan:
            new_meals: dict[MealType, MealSlot] = {}

            for meal_type, slot in day.meals.items():
                swap: Optional[BudgetSwap] = None
                for s in recommendations.recommended_swaps:
                    if (
                        s.day.lower() == day.day.value.lower()
                        and s.meal_type.lower() == meal_type.value.lower()
                    ):
                        swap = s
                        break

                if swap and swap.suggested_recipe_id:
                    new_meals[meal_type] = MealSlot(
                        recipe_id=swap.suggested_recipe_id,
                        recipe_name=swap.suggested_recipe_name,
                        servings=slot.servings,
                        is_leftover=slot.is_leftover,
                        prep_day=slot.prep_day,
                    )
                    logger.info(
                        f"Budget swap on {day.day.value} {meal_type.value}: "
                        f"{slot.recipe_name} (${swap.current_cost:.2f}) -> "
                        f"{swap.suggested_recipe_name} (${swap.suggested_cost:.2f})"
                    )
                else:
                    new_meals[meal_type] = slot

            new_plan.append(DayPlan(day=day.day, meals=new_meals))

        return new_plan

    except Exception as e:
        logger.error(f"Budgeter agent error: {e}", exc_info=True)
        return current_plan


def calculate_plan_cost(plan: list[DayPlan], recipes: dict) -> float:
    """Calculate total cost of a meal plan."""
    total = 0.0
    for day in plan:
        for _, slot in day.meals.items():
            recipe = recipes.get(slot.recipe_id)
            if recipe:
                total += float(recipe.cost.usd_per_serving) * float(slot.servings)
    return total


def analyze_cost_breakdown(state: PlanState) -> dict:
    """
    Analyze cost breakdown of the current plan.
    Legacy function - consider using BudgeterAgent.analyze_costs() instead.
    """
    recipes = state.enriched_recipes
    plan = state.draft_plan

    return {
        "by_meal_type": {},
        "by_day": {},
        "total": calculate_plan_cost(plan, recipes),
    }


def suggest_budget_swaps(state: PlanState) -> list[dict]:
    """
    Suggest specific recipe swaps to reduce cost.
    Legacy function - consider using BudgeterAgent.get_budget_recommendations() instead.
    """
    return [{"note": "Use BudgeterAgent for LLM-powered budget optimization"}]
