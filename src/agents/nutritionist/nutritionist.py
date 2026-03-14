from __future__ import annotations

import json
import logging
from typing import Optional, Any

from pydantic import BaseModel, Field, field_validator

from src.agents.base import BaseAgent
from src.agents.tools import get_nutritionist_tools
from src.agents.nutritionist.models import (
    NutritionAnalysis,
    PortionAdjustment,
    NutritionRecommendations,
    IngredientSubstitution,
    RecipeModification,
)
from src.api.models import (
    DayPlan,
    MealSlot,
    MealType,
    UserProfile,
    EnrichedRecipe,
)
from src.orchestration.state import PlanState
from src.tools.recipes.modification import modify_recipe_with_substitutions

logger = logging.getLogger(__name__)


# =============================================================================
# OUTPUT SCHEMAS (imported from models.py)
# =============================================================================
# Models are now imported from src.agents.nutritionist.models


# =============================================================================
# NUTRITIONIST AGENT
# =============================================================================


class NutritionistAgent(BaseAgent):
    """
    LLM-powered Nutritionist Agent.

    Uses BaseAgent.invoke_tool_loop() to execute tool calls in a version-tolerant way
    (no dependency on LangChain AgentExecutor APIs).
    """

    name = "nutritionist"

    system_prompt = """You are an expert nutritionist AI assistant. Your job is to analyze meal plans
and ensure they meet the user's nutritional goals.

You have access to tools to look up nutritional information for foods and recipes.

When analyzing a meal plan, consider:
1. Daily calorie targets - are they being met?
2. Protein goals - especially important for fitness-focused users
3. Macronutrient balance - appropriate ratios of carbs, protein, fat
4. Micronutrients - fiber, vitamins, minerals
5. Diet-specific needs (keto needs low carbs, vegetarian needs alternate protein sources)

When recommending adjustments (in priority order):
1. PORTION ADJUSTMENTS - Scale serving sizes to meet targets (preferred when close)
2. INGREDIENT SUBSTITUTIONS - Swap ingredients within recipes to improve nutrition (e.g., add protein-rich ingredients, remove low-nutrient fillers)
3. RECIPE SWAPS - Replace entire recipes with better alternatives (use when substitutions won't work)
4. ADDITIONS - Suggest adding side dishes or snacks

For ingredient substitutions:
- Only suggest substitutions that make culinary sense (e.g., chicken → tofu in stir-fry, but NOT chicken → tofu in chicken soup)
- Consider dietary restrictions (vegetarian, vegan, allergens)
- Prefer substitutions that significantly improve nutrition (e.g., increase protein by 50%+)
- Maintain recipe integrity - don't suggest substitutions that would ruin the dish

Always base your recommendations on actual nutritional data from the tools.
"""

    def __init__(self, model_name: Optional[str] = None, temperature: float = 0.3):
        super().__init__(
            tools=get_nutritionist_tools(),
            model_name=model_name,
            temperature=temperature,
        )

    async def analyze_plan(
            self,
            plan: list[DayPlan],
            profile: UserProfile,
            recipes: dict,
    ) -> NutritionAnalysis:
        """Analyze the nutritional content of a meal plan."""

        # ========================================================================
        # CALCULATE NUTRITION TOTALS PROGRAMMATICALLY (FIX)
        # ========================================================================
        total_kcal = 0.0
        total_protein = 0.0
        total_carbs = 0.0
        total_fat = 0.0
        num_days = len(plan) if plan else 7

        plan_summary: list[str] = []
        daily_breakdown: dict[str, dict] = {}  # Track per-day totals

        for day in plan:
            day_kcal = 0.0
            day_protein = 0.0
            day_carbs = 0.0
            day_fat = 0.0
            day_meals: list[str] = []

            for meal_type, slot in day.meals.items():
                recipe = recipes.get(slot.recipe_id)
                if not recipe:
                    continue

                # Calculate actual nutrition for this meal (servings × per_serving)
                servings = slot.servings
                meal_kcal = recipe.nutrition.per_serving.kcal * servings
                meal_protein = recipe.nutrition.per_serving.protein_g * servings
                meal_carbs = recipe.nutrition.per_serving.carbs_g * servings
                meal_fat = recipe.nutrition.per_serving.fat_g * servings

                # Accumulate daily totals
                day_kcal += meal_kcal
                day_protein += meal_protein
                day_carbs += meal_carbs
                day_fat += meal_fat

                # Build summary text (now includes calculated totals)
                day_meals.append(
                    f"  {meal_type.value}: {slot.recipe_name} ({servings:.1f} servings)"
                )
                day_meals.append(
                    f"    - {recipe.nutrition.per_serving.kcal:.0f} kcal/serving × {servings:.1f} = {meal_kcal:.0f} kcal total"
                )
                day_meals.append(
                    f"    - {recipe.nutrition.per_serving.protein_g:.0f}g protein/serving × {servings:.1f} = {meal_protein:.0f}g total"
                )

            # Store daily breakdown
            daily_breakdown[day.day.value] = {
                "kcal": day_kcal,
                "protein_g": day_protein,
                "carbs_g": day_carbs,
                "fat_g": day_fat,
            }

            # Accumulate weekly totals
            total_kcal += day_kcal
            total_protein += day_protein
            total_carbs += day_carbs
            total_fat += day_fat

            # Add daily summary to plan text
            day_meals.append(
                f"\n  → Daily Total: {day_kcal:.0f} kcal, {day_protein:.0f}g protein"
            )
            plan_summary.append(f"{day.day.value.upper()}:\n" + "\n".join(day_meals))

        # Calculate averages
        avg_daily_kcal = total_kcal / num_days
        avg_daily_protein = total_protein / num_days
        avg_daily_carbs = total_carbs / num_days
        avg_daily_fat = total_fat / num_days

        # Calculate deltas
        target_cal = profile.goals.calories_per_day
        target_protein = profile.goals.protein_g_per_day
        calorie_delta_percent = ((avg_daily_kcal - target_cal) / target_cal * 100) if target_cal > 0 else 0
        protein_delta_percent = (
                (avg_daily_protein - target_protein) / target_protein * 100) if target_protein > 0 else 0

        plan_text = "\n\n".join(plan_summary)

        # ========================================================================
        # NOW PASS CALCULATED VALUES TO LLM FOR ANALYSIS (NOT CALCULATION)
        # ========================================================================
        prompt = f"""Analyze this meal plan's nutrition:

    **User's Nutrition Goals:**
    - Daily calories: {profile.goals.calories_per_day} kcal
    - Daily protein: {profile.goals.protein_g_per_day}g
    - Diet type: {', '.join(d.value for d in profile.diet)}

    **Current Meal Plan:**
    {plan_text}

    **CALCULATED NUTRITION TOTALS (already computed):**
    - Average daily calories: {avg_daily_kcal:.0f} kcal (target: {target_cal} kcal)
    - Average daily protein: {avg_daily_protein:.0f}g (target: {target_protein}g)
    - Average daily carbs: {avg_daily_carbs:.0f}g
    - Average daily fat: {avg_daily_fat:.0f}g
    - Calorie delta: {calorie_delta_percent:+.1f}%
    - Protein delta: {protein_delta_percent:+.1f}%

    **Your task:**
    Analyze the nutritional profile and provide insights:
    1. Is the calorie deficit/surplus appropriate for the user's goals?
    2. Is protein adequate for their needs?
    3. What are the main nutritional concerns?
    4. Are there any macro imbalances?
    5. What micronutrient gaps might exist?

    Focus on analysis and recommendations, not calculation (totals are already computed above)."""

        output_text = await self.invoke_tool_loop(prompt, max_iterations=10)

        # Parse the LLM's analysis into structured format
        parse_prompt = f"""Extract structured nutrition analysis from this LLM response:

    {output_text}

    **Use these EXACT calculated values (do not recalculate):**
    - Average daily calories: {avg_daily_kcal:.0f} kcal
    - Average daily protein: {avg_daily_protein:.0f}g
    - Average daily carbs: {avg_daily_carbs:.0f}g
    - Average daily fat: {avg_daily_fat:.0f}g
    - Calorie delta: {calorie_delta_percent:+.1f}%
    - Protein delta: {protein_delta_percent:+.1f}%

    Target calories: {profile.goals.calories_per_day}
    Target protein: {profile.goals.protein_g_per_day}g

    Extract the analysis text and concerns from the response, but use the calculated values above for the numeric fields."""

        analysis = await self.invoke_with_structured_output(parse_prompt, NutritionAnalysis)

        # Override with our calculated values to ensure accuracy
        analysis.avg_daily_calories = avg_daily_kcal
        analysis.avg_daily_protein_g = avg_daily_protein
        analysis.avg_daily_carbs_g = avg_daily_carbs
        analysis.avg_daily_fat_g = avg_daily_fat
        analysis.calorie_delta_percent = calorie_delta_percent
        analysis.protein_delta_percent = protein_delta_percent

        return analysis

    async def suggest_ingredient_substitutions(
        self,
        recipe: EnrichedRecipe,
        goal: str,  # e.g., "increase_protein", "increase_calories", "remove_allergen"
        profile: UserProfile,
    ) -> Optional[RecipeModification]:
        """
        Suggest ingredient substitutions for a recipe to meet nutritional goals.
        
        Uses LLM to determine if substitutions make sense and suggest compatible alternatives.
        """
        # Get recipe details
        ingredients_list = []
        for ing in recipe.normalized.ingredients:
            # Get protein from ingredient breakdown
            ing_macros = recipe.nutrition.ingredient_breakdown.get(ing.canonical_id)
            protein_g = ing_macros.protein_g if ing_macros else 0.0
            
            ingredients_list.append({
                "canonical_id": ing.canonical_id,
                "display_name": ing.display_name,
                "original_measure": ing.original_measure,
                "grams": ing.grams,
                "protein_g": protein_g,
            })
        
        current_protein = recipe.nutrition.per_serving.protein_g
        current_calories = recipe.nutrition.per_serving.kcal
        
        prompt = f"""Analyze this recipe and suggest ingredient substitutions to {goal}:

**Recipe:** {recipe.name}
**Cuisine:** {recipe.normalized.cuisine or 'Unknown'}
**Current Nutrition (per serving):**
- Calories: {current_calories:.0f} kcal
- Protein: {current_protein:.1f}g

**Ingredients:**
{json.dumps(ingredients_list, indent=2)}

**User Profile:**
- Diet: {', '.join(d.value for d in profile.diet)}
- Allergens to AVOID: {', '.join(profile.allergens) if profile.allergens else 'None'}
- Goal: {goal}

**Your Task:**
1. Identify which ingredients could be substituted to {goal}
2. Suggest specific substitutions that:
   - Make culinary sense (e.g., chicken → tofu in Asian dishes, but NOT in chicken soup)
   - Respect dietary restrictions (no allergens, match diet type)
   - Significantly improve nutrition (e.g., +50% protein if goal is increase_protein)
   - Maintain recipe integrity (don't ruin the dish)
3. For each substitution, determine:
   - Does it make sense? (be strict - only yes if it would work well)
   - What quantity adjustment is needed? (e.g., 1.0 = same amount, 1.5 = 50% more)
   - Expected nutrition change

**CRITICAL**: Only suggest substitutions that genuinely make culinary sense. If the recipe doesn't make sense with substitutions, return makes_sense=false.

**Example good substitutions:**
- Vegetable soup: Add beans/lentils for protein (makes sense)
- Pasta dish: Add chicken/tofu for protein (makes sense)
- Salad: Add nuts/seeds for protein (makes sense)

**Example bad substitutions (don't suggest):**
- Chicken soup: Replace chicken with tofu (doesn't make sense - it's chicken soup!)
- Scrambled eggs: Replace eggs with tofu (doesn't make sense - it's an egg dish)
- Beef stew: Replace beef with vegetables (doesn't make sense - it's a meat dish)

Provide specific, actionable substitutions with ingredient names and quantities."""

        output_text = await self.invoke_tool_loop(prompt, max_iterations=10)
        
        parse_prompt = f"""Extract recipe modification suggestions from this response:

{output_text}

Original recipe: {recipe.name} ({recipe.recipe_id})
Goal: {goal}

Extract into the RecipeModification format. If no substitutions make sense, set makes_sense=false."""

        try:
            modification = await self.invoke_with_structured_output(
                parse_prompt,
                RecipeModification,
            )
            
            # Set original recipe ID
            modification.original_recipe_id = recipe.recipe_id
            
            # Generate new recipe ID
            modification.modified_recipe_id = f"{recipe.recipe_id}_modified_{goal.replace(' ', '_')}"
            
            # Only return if substitutions make sense
            if modification.makes_sense and modification.substitutions:
                return modification
            else:
                logger.info(f"Substitutions for {recipe.name} don't make sense, skipping")
                return None
                
        except Exception as e:
            logger.warning(f"Error parsing substitution suggestions: {e}")
            return None

    async def get_recommendations(
            self,
            plan: list[DayPlan],
            profile: UserProfile,
            recipes: dict,
            analysis: NutritionAnalysis,
    ) -> NutritionRecommendations:
        """Get recommendations to improve the plan's nutrition."""
        plan_details: list[dict[str, Any]] = []

        for day in plan:
            for meal_type, slot in day.meals.items():
                recipe = recipes.get(slot.recipe_id)
                if not recipe:
                    continue

                # Get ingredient list for substitution suggestions
                ingredients = [
                    {
                        "canonical_id": ing.canonical_id,
                        "display_name": ing.display_name,
                        "grams": ing.grams,
                    }
                    for ing in recipe.normalized.ingredients[:10]  # Limit to first 10
                ]

                plan_details.append(
                    {
                        "day": day.day.value,
                        "meal_type": meal_type.value,
                        "recipe_name": slot.recipe_name,
                        "recipe_id": slot.recipe_id,
                        "servings": slot.servings,
                        "kcal_per_serving": recipe.nutrition.per_serving.kcal,
                        "protein_per_serving": recipe.nutrition.per_serving.protein_g,
                        "cuisine": recipe.normalized.cuisine or "Unknown",
                        "ingredients": ingredients,
                    }
                )

        # Calculate exact adjustments needed
        cal_deficit = profile.goals.calories_per_day - analysis.avg_daily_calories
        protein_deficit = profile.goals.protein_g_per_day - analysis.avg_daily_protein_g
        cal_ratio_needed = profile.goals.calories_per_day / max(analysis.avg_daily_calories, 1)
        protein_ratio_needed = profile.goals.protein_g_per_day / max(analysis.avg_daily_protein_g, 1)
        
        # Find high-calorie, high-protein recipes for recommendations
        high_cal_recipes = sorted(
            [(r_id, r) for r_id, r in recipes.items()],
            key=lambda x: x[1].nutrition.per_serving.kcal,
            reverse=True
        )[:10]
        
        high_protein_recipes = sorted(
            [(r_id, r) for r_id, r in recipes.items()],
            key=lambda x: x[1].nutrition.per_serving.protein_g,
            reverse=True
        )[:10]

        prompt = f"""Based on this nutrition analysis, provide AGGRESSIVE recommendations to meet targets:

        **Current Analysis (VERIFIED CALCULATIONS):**
        - Average daily calories: {analysis.avg_daily_calories:.0f} (target: {profile.goals.calories_per_day})
        - Average daily protein: {analysis.avg_daily_protein_g:.0f}g (target: {profile.goals.protein_g_per_day}g)
        - Calorie delta: {analysis.calorie_delta_percent:+.1f}% ({cal_deficit:+.0f} kcal deficit)
        - Protein delta: {analysis.protein_delta_percent:+.1f}% ({protein_deficit:+.0f}g deficit)
        - Concerns: {', '.join(analysis.concerns) if analysis.concerns else 'None'}

        **Current Meals:**
        {json.dumps(plan_details, indent=2)}

        **User Goals (MUST MEET):**
        - Diet: {', '.join(d.value for d in profile.diet)}
        - Calories: {profile.goals.calories_per_day} kcal/day (CRITICAL)
        - Protein: {profile.goals.protein_g_per_day}g/day (CRITICAL)

        **EXACT CALCULATIONS:**
        - Current daily total: {analysis.avg_daily_calories:.0f} kcal
        - Target daily total: {profile.goals.calories_per_day} kcal
        - Calorie deficit: {cal_deficit:+.0f} kcal (need to add this much)
        - Protein deficit: {protein_deficit:+.0f}g (need to add this much)
        - Overall calorie multiplier needed: {cal_ratio_needed:.2f}x (multiply all servings by this)
        - Overall protein multiplier needed: {protein_ratio_needed:.2f}x (multiply all servings by this)

        **High-Calorie Recipes Available (for swaps if needed):**
        {json.dumps([{'recipe_id': r_id, 'name': r.name, 'kcal_per_serving': r.nutrition.per_serving.kcal, 'protein_per_serving': r.nutrition.per_serving.protein_g} for r_id, r in high_cal_recipes], indent=2)}

        **High-Protein Recipes Available (for swaps if needed):**
        {json.dumps([{'recipe_id': r_id, 'name': r.name, 'kcal_per_serving': r.nutrition.per_serving.kcal, 'protein_per_serving': r.nutrition.per_serving.protein_g} for r_id, r in high_protein_recipes], indent=2)}

        **AGGRESSIVE Action Required:**
        The plan is {abs(analysis.calorie_delta_percent):.1f}% off on calories and {abs(analysis.protein_delta_percent):.1f}% off on protein.
        You MUST provide specific, actionable recommendations (in priority order):

        1. PORTION ADJUSTMENTS (calculate exact new servings):
           - For each meal, calculate: new_servings = current_servings × {max(cal_ratio_needed, protein_ratio_needed):.2f}
           - Prioritize increasing servings of high-calorie, high-protein meals
           - Be aggressive - if we're 60% under, increase servings by 2.5x, not 1.1x

        2. INGREDIENT SUBSTITUTIONS (prefer over full recipe swaps when possible):
           - Identify recipes that are close but need more protein/calories
           - Suggest specific ingredient substitutions (e.g., "add chicken to vegetable soup", "replace rice with quinoa")
           - Only suggest substitutions that make culinary sense
           - For each substitution, specify:
             * Original ingredient (by name or canonical_id)
             * Substitute ingredient (with canonical_id like 'ing:chicken_breast', 'ing:tofu', etc.)
             * Reason (e.g., 'increase_protein', 'increase_calories')
             * Quantity adjustment (1.0 = same amount, 1.5 = 50% more)
             * Whether it makes sense (be strict - only true if it would work well)

        3. RECIPE SWAPS (if portions and substitutions won't work):
           - Identify meals that are too low-calorie or low-protein
           - Suggest swapping to recipes from the high-calorie or high-protein lists above
           - Prefer swaps that add both calories AND protein

        4. ADDITIONS (if still needed):
           - Suggest specific high-calorie, high-protein foods to add
           - Consider adding protein-rich snacks or sides

        **CRITICAL**: The goal is to get within 10% of targets. Be aggressive with adjustments.
        If current plan is 1000 kcal and target is 2600 kcal, you need to roughly DOUBLE serving sizes across the board.

        **For ingredient substitutions**: 
        - Use canonical ingredient IDs like: 'ing:chicken_breast', 'ing:tofu', 'ing:black_beans', 'ing:quinoa', 'ing:greek_yogurt', 'ing:chickpeas', 'ing:lentils', 'ing:eggs', 'ing:salmon', 'ing:ground_beef'
        - Common high-protein substitutions:
          * Add to soups/stews: 'ing:chicken_breast', 'ing:black_beans', 'ing:lentils', 'ing:chickpeas', 'ing:tofu'
          * Replace in stir-fries: 'ing:chicken_breast' ↔ 'ing:tofu', 'ing:beef_sirloin' ↔ 'ing:tofu'
          * Add to salads: 'ing:chicken_breast', 'ing:eggs', 'ing:chickpeas', 'ing:greek_yogurt'
          * Replace grains: 'ing:rice_white' → 'ing:quinoa' (higher protein)
        - Only suggest if the substitution makes culinary sense (e.g., adding protein to soup = good, replacing chicken in chicken soup = bad)
        - For each recipe modification, provide ALL substitutions needed for that recipe

        Provide specific recommendations with exact serving sizes and ingredient substitutions calculated."""

        output_text = await self.invoke_tool_loop(prompt, max_iterations=10)

        return await self.invoke_with_structured_output(
            f"Extract recommendations from:\n{output_text}",
            NutritionRecommendations,
        )


# =============================================================================
# STATE-BASED FUNCTIONS (for graph integration)
# =============================================================================


async def adjust_for_nutrition(state: PlanState) -> list[DayPlan]:
    """
    Adjust the meal plan to better meet nutritional targets.

    Uses LLM Nutritionist agent to analyze and recommend changes.
    """
    profile = state.profile
    report = state.evaluation_report
    recipes = state.enriched_recipes
    current_plan = state.draft_plan.copy()

    if not profile or not report or not recipes:
        return current_plan

    agent = NutritionistAgent()

    try:
        analysis = await agent.analyze_plan(current_plan, profile, recipes)

        logger.info(
            f"Nutrition analysis: {analysis.avg_daily_calories:.0f} kcal "
            f"({analysis.calorie_delta_percent:+.1f}%), "
            f"{analysis.avg_daily_protein_g:.0f}g protein "
            f"({analysis.protein_delta_percent:+.1f}%)"
        )

        recommendations = await agent.get_recommendations(
            current_plan, profile, recipes, analysis
        )

        if recommendations.is_meeting_targets:
            logger.info("Plan already meets nutrition targets")
            return current_plan

        # Apply recipe modifications first (create modified recipes)
        modified_recipes = {}  # Maps original_recipe_id -> modified_recipe_id
        for mod in recommendations.recipe_modifications:
            if not mod.makes_sense or not mod.substitutions:
                logger.info(f"Skipping modification for {mod.original_recipe_id}: doesn't make sense or no substitutions")
                continue
            
            original_recipe = recipes.get(mod.original_recipe_id)
            if not original_recipe:
                logger.warning(f"Original recipe {mod.original_recipe_id} not found for modification")
                continue
            
            try:
                # Create modified recipe
                modified_recipe = await modify_recipe_with_substitutions(
                    original_recipe,
                    mod.substitutions,
                    new_recipe_id=mod.modified_recipe_id,
                    new_recipe_name=mod.recipe_name,
                )
                
                # Add to recipes dict and track
                recipes[mod.modified_recipe_id] = modified_recipe
                modified_recipes[mod.original_recipe_id] = mod.modified_recipe_id
                
                # Also update state's enriched_recipes (mutate directly to ensure persistence)
                state.enriched_recipes[mod.modified_recipe_id] = modified_recipe
                
                # Validate the modified recipe has nutrition data
                if not modified_recipe.nutrition or not modified_recipe.nutrition.per_serving:
                    logger.error(
                        f"Modified recipe {mod.modified_recipe_id} has no nutrition data! "
                        f"This will cause 0 nutrition in calculations."
                    )
                elif modified_recipe.nutrition.per_serving.kcal == 0:
                    logger.warning(
                        f"Modified recipe {mod.modified_recipe_id} has 0 calories. "
                        f"Nutrition recalculation may have failed."
                    )
                
                logger.info(
                    f"Created modified recipe: {mod.recipe_name} ({mod.modified_recipe_id}) "
                    f"from {original_recipe.name} with {len(mod.substitutions)} substitutions. "
                    f"Nutrition: {modified_recipe.nutrition.per_serving.kcal:.0f} kcal, "
                    f"{modified_recipe.nutrition.per_serving.protein_g:.1f}g protein per serving"
                )
            except Exception as e:
                logger.error(f"Error modifying recipe {mod.original_recipe_id}: {e}", exc_info=True)
                continue

        # Calculate global adjustment factor if no specific adjustments provided
        # This ensures we make progress even if LLM doesn't provide specific adjustments
        cal_ratio = profile.goals.calories_per_day / max(analysis.avg_daily_calories, 1)
        protein_ratio = profile.goals.protein_g_per_day / max(analysis.avg_daily_protein_g, 1)
        # Use the larger ratio to ensure we meet both targets
        global_multiplier = max(cal_ratio, protein_ratio)
        # Cap multiplier to reasonable range (0.5x to 3x)
        global_multiplier = max(0.5, min(3.0, global_multiplier))

        new_plan: list[DayPlan] = []

        for day in current_plan:
            new_meals: dict[MealType, MealSlot] = {}

            for meal_type, slot in day.meals.items():
                # Check if this recipe has a modification
                modified_recipe_id = modified_recipes.get(slot.recipe_id)
                
                adjustment: Optional[PortionAdjustment] = None

                # Try to find specific adjustment from recommendations
                for adj in recommendations.portion_adjustments:
                    if (
                            adj.day.lower() == day.day.value.lower()
                            and adj.meal_type.lower() == meal_type.value.lower()
                            and adj.recipe_name.lower() == slot.recipe_name.lower()
                    ):
                        adjustment = adj
                        break

                # Determine which recipe to use (modified or original)
                recipe_id_to_use = modified_recipe_id if modified_recipe_id else slot.recipe_id
                recipe_name_to_use = recipes[recipe_id_to_use].name if recipe_id_to_use in recipes else slot.recipe_name

                if adjustment:
                    # Use specific adjustment from LLM
                    new_servings = max(0.5, float(adjustment.recommended_servings))
                    new_meals[meal_type] = MealSlot(
                        recipe_id=recipe_id_to_use,
                        recipe_name=recipe_name_to_use,
                        servings=new_servings,
                        is_leftover=slot.is_leftover,
                        prep_day=slot.prep_day,
                    )
                    if modified_recipe_id:
                        logger.info(
                            f"Applied modified recipe {recipe_name_to_use} on {day.day.value}: "
                            f"{slot.servings:.2f} -> {new_servings:.2f} servings"
                        )
                    else:
                        logger.info(
                            f"Adjusted {slot.recipe_name} on {day.day.value}: "
                            f"{slot.servings:.2f} -> {new_servings:.2f} servings"
                        )
                else:
                    # Apply global multiplier if no specific adjustment
                    # This ensures we make progress toward targets
                    if abs(analysis.calorie_delta_percent) > 10 or abs(analysis.protein_delta_percent) > 10:
                        new_servings = max(0.5, slot.servings * global_multiplier)
                        new_meals[meal_type] = MealSlot(
                            recipe_id=recipe_id_to_use,
                            recipe_name=recipe_name_to_use,
                            servings=new_servings,
                            is_leftover=slot.is_leftover,
                            prep_day=slot.prep_day,
                        )
                        if modified_recipe_id:
                            logger.info(
                                f"Applied modified recipe {recipe_name_to_use} on {day.day.value}: "
                                f"{slot.servings:.2f} -> {new_servings:.2f} servings (multiplier: {global_multiplier:.2f}x)"
                            )
                        else:
                            logger.info(
                                f"Auto-adjusted {slot.recipe_name} on {day.day.value}: "
                                f"{slot.servings:.2f} -> {new_servings:.2f} servings (multiplier: {global_multiplier:.2f}x)"
                            )
                    else:
                        # Close enough, keep as is (but use modified recipe if available)
                        new_meals[meal_type] = MealSlot(
                            recipe_id=recipe_id_to_use,
                            recipe_name=recipe_name_to_use,
                            servings=slot.servings,
                            is_leftover=slot.is_leftover,
                            prep_day=slot.prep_day,
                        )

            new_plan.append(DayPlan(day=day.day, meals=new_meals))

        # Update state with modified recipes (already added to recipes dict above)
        # The modified recipes are already in the recipes dict used in this function

        return new_plan

    except Exception as e:
        logger.error(f"Nutritionist agent error: {e}", exc_info=True)
        return current_plan


def analyze_micronutrients(state: PlanState) -> dict:
    """
    Analyze micronutrient content of the current plan.
    Legacy function - consider using NutritionistAgent.analyze_plan() instead.
    """
    profile = state.profile
    recipes = state.enriched_recipes
    plan = state.draft_plan

    if not profile or not recipes:
        return {"error": "Missing data"}

    totals = {
        "fiber_g": 0.0,
        "sodium_mg": 0.0,
    }

    for day in plan:
        for _, slot in day.meals.items():
            recipe = recipes.get(slot.recipe_id)
            if recipe:
                micros = recipe.nutrition.per_serving_micros
                servings = slot.servings
                totals["fiber_g"] += micros.fiber_g * servings
                totals["sodium_mg"] += micros.sodium_mg * servings

    num_days = len(plan) or 7
    daily_avg = {k: v / num_days for k, v in totals.items()}

    return {
        "daily_averages": daily_avg,
        "recommendations": [],
    }


def suggest_additions(state: PlanState) -> list[str]:
    """
    Suggest foods to add to improve nutrition.
    Legacy function - consider using NutritionistAgent.get_recommendations() instead.
    """
    return [
        "Consider using the NutritionistAgent for detailed recommendations",
    ]
