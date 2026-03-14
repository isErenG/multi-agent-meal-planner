import json
import logging
from typing import Optional, Any

from src.agents.base import BaseAgent
from src.agents.curator.models import (
    DayMealPlan,
    MealSelection,
    RecipeSwapResult,
    WeeklyMealPlan,
)
from src.agents.tools import get_curator_tools
from src.api.models import (
    DayOfWeek,
    DayPlan,
    MealSlot,
    MealType,
    UserProfile,
)
from src.orchestration.state import PlanState

logger = logging.getLogger(__name__)

DAYS_OF_WEEK = [
    DayOfWeek.MON,
    DayOfWeek.TUE,
    DayOfWeek.WED,
    DayOfWeek.THU,
    DayOfWeek.FRI,
    DayOfWeek.SAT,
    DayOfWeek.SUN,
]


# =============================================================================
# CURATOR AGENT
# =============================================================================


class CuratorAgent(BaseAgent):
    """
    LLM-powered Recipe Curator Agent.

    Uses tools to search recipes and creates meal plans based on
    user preferences, dietary restrictions, and constraints.
    """

    name = "curator"

    system_prompt = """You are an expert meal planning curator. Your job is to select recipes
that create a balanced, varied, and enjoyable weekly meal plan.

You have access to tools to search for recipes, get recipe details, and check for allergens.

When selecting recipes, consider:
1. User's dietary preferences and restrictions (diet type, allergens, dislikes)
2. Nutritional goals (calories, protein targets)
3. Budget constraints (weekly budget limit)
4. Time constraints (max cooking time)
5. Cuisine preferences
6. Variety - aim for different cuisines and protein sources throughout the week
7. Practicality - some meals can be batch-cooked and used as leftovers

Always verify recipes don't contain user allergens before including them.
Aim for at least 5 unique dinner recipes per week for variety.

When asked to fix allergen violations, find alternative recipes that:
- Are similar in cuisine or meal type
- Don't contain the problematic allergen
- Fit within budget and time constraints
"""

    def __init__(self, model_name: Optional[str] = None, temperature: float = 0.7):
        super().__init__(
            tools=get_curator_tools(),
            model_name=model_name,
            temperature=temperature,
        )

    async def create_meal_plan(self, profile: UserProfile) -> WeeklyMealPlan:
        """
        Create a weekly meal plan using tools to search for recipes.

        Note: Prefer create_meal_plan_from_recipes when recipes are pre-fetched.
        """
        prompt = f"""Create a weekly meal plan for this user:

**User Profile:**
- Name: {profile.name}
- Diet: {', '.join(d.value for d in profile.diet)}
- Allergens to AVOID: {', '.join(profile.allergens) if profile.allergens else 'None'}
- Dislikes: {', '.join(profile.dislikes) if profile.dislikes else 'None'}
- Preferred cuisines: {', '.join(profile.preferences.cuisines) if profile.preferences.cuisines else 'Any'}

**Nutrition Goals (daily):**
- Calories: {profile.goals.calories_per_day} kcal
- Protein: {profile.goals.protein_g_per_day}g

**Constraints:**
- Weekly budget: ${profile.constraints.budget_per_week_usd}
- Max cooking time: {profile.constraints.max_cook_time_min} minutes

**Instructions:**
1. Use the search_recipes and get_recipes_by_cuisine tools to find suitable recipes
2. For each recipe you consider, use check_recipe_allergens to verify it's safe
3. Use get_recipe_details to get nutrition and cost information
4. Select 7 days of meals (breakfast, lunch, dinner, snack)
5. Ensure variety - at least 5 unique dinner recipes
6. Stay within the weekly budget

Create the meal plan now. Use the tools to find and verify recipes."""

        output_text = await self.invoke_tool_loop(prompt, max_iterations=15)

        parse_prompt = f"""Based on the following meal plan description, extract the structured weekly meal plan.
If recipe IDs are mentioned, use them. If not, use placeholder IDs like "selected:recipe_name".

Meal Plan Description:
{output_text}

Extract into the required JSON format with days, recipes, costs, and variety score."""

        plan = await self.invoke_with_structured_output(parse_prompt, WeeklyMealPlan)
        return plan

    async def create_meal_plan_from_recipes(
        self,
        profile: UserProfile,
        enriched_recipes: dict,
    ) -> WeeklyMealPlan:
        """
        Create a weekly meal plan from pre-fetched enriched recipes.
        """
        allergens = profile.allergens or []
        dislikes = profile.dislikes or []

        recipe_summaries = []
        for recipe_id, recipe in enriched_recipes.items():
            allergen_safe = True
            recipe_allergens = []

            for ing in recipe.normalized.ingredients:
                for allergen in ing.allergen_flags:
                    if allergen.lower() in [a.lower() for a in allergens]:
                        allergen_safe = False
                        recipe_allergens.append(allergen)

            has_dislike = False
            for ing in recipe.normalized.ingredients:
                if any(d.lower() in ing.display_name.lower() for d in dislikes):
                    has_dislike = True
                    break

            recipe_summaries.append(
                {
                    "recipe_id": recipe_id,
                    "name": recipe.name,
                    "cuisine": recipe.normalized.cuisine,
                    "category": recipe.normalized.tags[:2] if recipe.normalized.tags else [],
                    "suitable_for": [m.value for m in recipe.normalized.suitable_meals],
                    "cook_time_min": recipe.normalized.cook_time_min,
                    "cost_per_serving": recipe.cost.usd_per_serving,
                    "nutrition_per_serving": {
                        "calories": round(recipe.nutrition.per_serving.kcal),
                        "protein_g": round(recipe.nutrition.per_serving.protein_g),
                    },
                    "allergen_safe": allergen_safe,
                    "allergens_present": recipe_allergens,
                    "has_disliked_ingredient": has_dislike,
                }
            )

        safe_recipes = [r for r in recipe_summaries if r["allergen_safe"] and not r["has_disliked_ingredient"]]

        # Calculate target nutrition per meal to help with selection
        target_daily_cal = profile.goals.calories_per_day
        target_daily_protein = profile.goals.protein_g_per_day
        target_breakfast_cal = target_daily_cal * 0.25  # ~25% for breakfast
        target_lunch_cal = target_daily_cal * 0.35  # ~35% for lunch
        target_dinner_cal = target_daily_cal * 0.35  # ~35% for dinner
        target_snack_cal = target_daily_cal * 0.05  # ~5% for snack
        
        target_breakfast_protein = target_daily_protein * 0.20
        target_lunch_protein = target_daily_protein * 0.35
        target_dinner_protein = target_daily_protein * 0.40
        target_snack_protein = target_daily_protein * 0.05

        prompt = f"""Select recipes from this list to create a weekly meal plan:

**User Profile:**
- Name: {profile.name}
- Diet: {', '.join(d.value for d in profile.diet)}
- Allergens: {', '.join(allergens) if allergens else 'None'}
- Dislikes: {', '.join(dislikes) if dislikes else 'None'}
- Preferred cuisines: {', '.join(profile.preferences.cuisines) if profile.preferences.cuisines else 'Any'}

**CRITICAL Nutrition Goals (daily totals - MUST MEET THESE):**
- Total Calories: {profile.goals.calories_per_day} kcal/day (aim for {target_breakfast_cal:.0f} breakfast, {target_lunch_cal:.0f} lunch, {target_dinner_cal:.0f} dinner, {target_snack_cal:.0f} snack)
- Total Protein: {profile.goals.protein_g_per_day}g/day (aim for {target_breakfast_protein:.0f}g breakfast, {target_lunch_protein:.0f}g lunch, {target_dinner_protein:.0f}g dinner, {target_snack_protein:.0f}g snack)

**Constraints:**
- Weekly budget: ${profile.constraints.budget_per_week_usd}
- Max cooking time: {profile.constraints.max_cook_time_min} minutes
- Minimum unique dinners: {profile.preferences.variety_min_unique_dinners}
- Maximum repetition per recipe: {profile.preferences.max_repetition_per_week}

**Available Safe Recipes ({len(safe_recipes)} total):**
{json.dumps(safe_recipes[:50], indent=2)}

**CRITICAL Instructions (priority order):**
1. **MANDATORY: You MUST assign at least breakfast, lunch, and dinner for EVERY day (Mon-Sun). Snack is optional but recommended.**
   - Each day MUST have breakfast, lunch, and dinner meals assigned
   - Do NOT leave any meal slots empty or null
   - Each meal MUST have a recipe_id, recipe_name, servings, and reasoning
2. NUTRITION FIRST: Select recipes and adjust servings to meet daily calorie and protein targets
   - Calculate: daily total should be ~{target_daily_cal:.0f} kcal and ~{target_daily_protein:.0f}g protein
   - Use serving sizes strategically (e.g., 1.5, 2.0 servings) to hit targets
   - **IMPORTANT: Serving sizes must be between 0.5 and 5.0 (maximum 5 servings per meal)**
   - If you need more calories/protein, use multiple different recipes rather than exceeding 5 servings
   - Prefer higher-calorie, higher-protein recipes when nutrition is low
3. VARIETY: Ensure at least {profile.preferences.variety_min_unique_dinners} unique dinner recipes
   - NO recipe should appear more than {profile.preferences.max_repetition_per_week} times per week
   - Vary cuisines and protein sources across the week
4. Use the recipe_id EXACTLY as shown for each selection
5. Budget: Try to stay within ${profile.constraints.budget_per_week_usd}/week total
6. Match preferred cuisines when possible

**Example calculation for one day:**
- Breakfast: Select recipe with ~{target_breakfast_cal:.0f} kcal, ~{target_breakfast_protein:.0f}g protein
- Lunch: Select recipe with ~{target_lunch_cal:.0f} kcal, ~{target_lunch_protein:.0f}g protein  
- Dinner: Select recipe with ~{target_dinner_cal:.0f} kcal, ~{target_dinner_protein:.0f}g protein
- Snack: Select recipe with ~{target_snack_cal:.0f} kcal, ~{target_snack_protein:.0f}g protein
- Daily total should sum to ~{target_daily_cal:.0f} kcal and ~{target_daily_protein:.0f}g protein

**REQUIRED OUTPUT FORMAT:**
You must return a WeeklyMealPlan with exactly 7 days (mon, tue, wed, thu, fri, sat, sun).
Each DayMealPlan MUST have:
- breakfast: MealSelection (REQUIRED - cannot be null)
- lunch: MealSelection (REQUIRED - cannot be null)  
- dinner: MealSelection (REQUIRED - cannot be null)
- snack: MealSelection (OPTIONAL - can be null)

Create a complete 7-day meal plan using ONLY recipes from the list above.
Use the exact recipe_id values provided. Adjust serving sizes to meet nutrition targets."""

        response = await self.llm.ainvoke(self.get_messages(prompt))
        output_text = response.content

        parse_prompt = f"""Extract the structured weekly meal plan from this response.
Use the EXACT recipe_ids that were selected.

**CRITICAL: You MUST extract a complete meal plan with:**
- Exactly 7 days (mon, tue, wed, thu, fri, sat, sun)
- Each day MUST have breakfast, lunch, and dinner (snack is optional)
- Each meal MUST have: recipe_id, recipe_name, servings (at least 0.5), and reasoning
- Do NOT leave any required meals as null or empty

Response:
{output_text}

Available recipe IDs: {[r['recipe_id'] for r in safe_recipes[:30]]}

Extract into the required format. Ensure all required meals are populated."""

        plan = await self.invoke_with_structured_output(parse_prompt, WeeklyMealPlan)
        return plan

    async def swap_recipe(
        self,
        recipe_id: str,
        reason: str,
        profile: UserProfile,
        meal_type: MealType,
    ) -> RecipeSwapResult:
        """
        Find a replacement for a problematic recipe.
        """
        prompt = f"""Find a replacement recipe for this situation:

**Recipe to Replace:** {recipe_id}
**Reason:** {reason}
**Meal Type:** {meal_type.value}

**User Constraints:**
- Diet: {', '.join(d.value for d in profile.diet)}
- Allergens to AVOID: {', '.join(profile.allergens) if profile.allergens else 'None'}
- Budget per week: ${profile.constraints.budget_per_week_usd}
- Max cook time: {profile.constraints.max_cook_time_min} min
- Preferred cuisines: {', '.join(profile.preferences.cuisines) if profile.preferences.cuisines else 'Any'}

Use the tools to:
1. Search for alternative recipes suitable for {meal_type.value}
2. Verify they don't contain allergens
3. Check they fit the budget and time constraints

Find a suitable replacement recipe."""

        output_text = await self.invoke_tool_loop(prompt, max_iterations=10)

        parse_prompt = f"""Based on this replacement search result, extract the swap information:

{output_text}

Original recipe ID: {recipe_id}"""

        swap_result = await self.invoke_with_structured_output(parse_prompt, RecipeSwapResult)
        return swap_result


# =============================================================================
# STATE-BASED FUNCTIONS (for graph integration)
# =============================================================================


async def create_initial_plan(state: PlanState) -> list[DayPlan]:
    """
    Create an initial meal plan using the LLM Curator agent.

    Uses pre-fetched enriched recipes from state for efficiency,
    letting the LLM make intelligent selections based on user profile.
    """
    profile = state.profile
    recipes = state.enriched_recipes

    if not profile:
        logger.warning("Missing profile for initial plan")
        return []

    if not recipes:
        logger.warning("No enriched recipes available for planning")
        return []

    agent = CuratorAgent()

    try:
        weekly_plan = await agent.create_meal_plan_from_recipes(profile, recipes)

        days: list[DayPlan] = []
        total_meals = 0
        days_with_missing_meals = []
        
        for day_plan in weekly_plan.days:
            meals: dict[MealType, MealSlot] = {}
            day_meals_count = 0

            if day_plan.breakfast:
                meals[MealType.BREAKFAST] = MealSlot(
                    recipe_id=day_plan.breakfast.recipe_id,
                    recipe_name=day_plan.breakfast.recipe_name,
                    servings=max(0.5, min(5.0, float(day_plan.breakfast.servings))),
                )
                day_meals_count += 1
            else:
                logger.warning(f"Missing breakfast for {day_plan.day}")

            if day_plan.lunch:
                meals[MealType.LUNCH] = MealSlot(
                    recipe_id=day_plan.lunch.recipe_id,
                    recipe_name=day_plan.lunch.recipe_name,
                    servings=max(0.5, min(5.0, float(day_plan.lunch.servings))),
                )
                day_meals_count += 1
            else:
                logger.warning(f"Missing lunch for {day_plan.day}")

            if day_plan.dinner:
                meals[MealType.DINNER] = MealSlot(
                    recipe_id=day_plan.dinner.recipe_id,
                    recipe_name=day_plan.dinner.recipe_name,
                    servings=max(0.5, min(5.0, float(day_plan.dinner.servings))),
                )
                day_meals_count += 1
            else:
                logger.warning(f"Missing dinner for {day_plan.day}")

            if day_plan.snack:
                meals[MealType.SNACK] = MealSlot(
                    recipe_id=day_plan.snack.recipe_id,
                    recipe_name=day_plan.snack.recipe_name,
                    servings=max(0.5, min(5.0, float(day_plan.snack.servings))),
                )
                day_meals_count += 1

            if day_meals_count < 3:
                days_with_missing_meals.append(day_plan.day)
            
            total_meals += day_meals_count

            day_enum = DayOfWeek(day_plan.day.lower())
            days.append(DayPlan(day=day_enum, meals=meals))

        if days_with_missing_meals:
            logger.error(
                f"LLM Curator created plan with missing meals! "
                f"Days with <3 meals: {days_with_missing_meals}. "
                f"Total meals assigned: {total_meals} across {len(days)} days"
            )
            raise ValueError(
                f"Meal plan incomplete: {len(days_with_missing_meals)} days missing required meals. "
                f"Each day must have at least breakfast, lunch, and dinner."
            )

        logger.info(f"LLM Curator created plan with {len(days)} days, {total_meals} total meals")
        return days

    except Exception as e:
        logger.error(f"Curator agent error: {e}")
        raise


async def repair_plan(state: PlanState, agent_type: str) -> list[DayPlan]:
    """
    Repair a plan by having the LLM find replacement recipes.
    """
    report = state.evaluation_report
    profile = state.profile
    current_plan = state.draft_plan.copy()

    if not report or not profile:
        return current_plan

    problematic_recipes = set()
    violation_reasons = {}

    for v in report.hard_violations:
        for item in v.affected_items:
            if ":" in item:
                problematic_recipes.add(item)
                violation_reasons[item] = v.message

    if not problematic_recipes:
        logger.info("No recipes to replace")
        return current_plan

    agent = CuratorAgent()

    new_plan: list[DayPlan] = []
    for day in current_plan:
        new_meals: dict[MealType, MealSlot] = {}

        for meal_type, slot in day.meals.items():
            if slot.recipe_id in problematic_recipes:
                reason = violation_reasons.get(slot.recipe_id, "Constraint violation")

                try:
                    swap_result = await agent.swap_recipe(
                        recipe_id=slot.recipe_id,
                        reason=reason,
                        profile=profile,
                        meal_type=meal_type,
                    )

                    if swap_result.swapped and swap_result.new_recipe_id:
                        new_meals[meal_type] = MealSlot(
                            recipe_id=swap_result.new_recipe_id,
                            recipe_name=swap_result.new_recipe_name or "Unknown",
                            servings=max(0.5, float(slot.servings)),
                        )
                        logger.info(f"Swapped {slot.recipe_name} -> {swap_result.new_recipe_name}")
                    else:
                        new_meals[meal_type] = slot
                        logger.warning(f"Could not swap {slot.recipe_name}: {swap_result.reason}")

                except Exception as e:
                    logger.error(f"Error swapping recipe: {e}")
                    new_meals[meal_type] = slot
            else:
                new_meals[meal_type] = slot

        new_plan.append(DayPlan(day=day.day, meals=new_meals))

    return new_plan
