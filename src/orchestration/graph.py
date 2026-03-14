import logging
from datetime import date

from langgraph.graph import END, StateGraph

from src.agents.budgeter.budgeter import optimize_for_budget
from src.agents.curator.curator import create_initial_plan, repair_plan
from src.agents.nutritionist.nutritionist import adjust_for_nutrition
from src.agents.scheduler.scheduler import optimize_schedule
from src.api.models import (
    ConfidenceLevel,
    CostSummary,
    EnrichedRecipe,
    IngredientNormalized,
    Macros,
    MealPlan,
    MealType,
    Micros,
    NutritionSummary,
    RecipeCost,
    RecipeNormalized,
    RecipeNutrition,
)
from src.orchestration.state import PlanState
from src.orchestration.router import (
    BUDGETER,
    CURATOR,
    FINALIZE,
    NUTRITIONIST,
    SCHEDULER,
    route_after_evaluation,
)
from src.tools.evaluator import evaluate_plan
from src.tools.normalization.density import get_density
from src.tools.normalization.ingredient_map import normalize_ingredient
from src.tools.normalization.units import normalize_measure
from src.tools.nutrition.openfoodfacts import lookup_nutrition_with_fallback
from src.tools.output_builder import build_prep_schedule, build_shopping_list
from src.tools.pricing.local_prices import get_unit_price
from src.tools.recipes.local_store import get_local_store
from src.tools.recipes.themealdb import TheMealDBClient

logger = logging.getLogger(__name__)

# Node names
NODE_NORMALIZE_INPUT = "normalize_input"
NODE_FETCH_CANDIDATES = "fetch_candidates"
NODE_NORMALIZE_RECIPES = "normalize_recipes"
NODE_ENRICH_NUTRITION = "enrich_nutrition"
NODE_ENRICH_PRICING = "enrich_pricing"
NODE_DRAFT_PLAN = "draft_plan"
NODE_EVALUATE_PLAN = "evaluate_plan"
NODE_REPAIR_CURATOR = "repair_curator"
NODE_REPAIR_NUTRITIONIST = "repair_nutritionist"
NODE_REPAIR_BUDGETER = "repair_budgeter"
NODE_REPAIR_SCHEDULER = "repair_scheduler"
NODE_FINALIZE = "finalize_outputs"


async def normalize_input_node(state: PlanState) -> dict:
    """Normalize and validate user input."""
    logger.info(f"[{state.trace_id}] Normalizing input")

    updates = {"current_node": NODE_NORMALIZE_INPUT}

    # Validate profile
    if not state.profile:
        return {
            **updates,
            "has_error": True,
            "error_message": "No user profile provided",
        }

    # Set default week start if not provided
    if not state.week_start:
        # Start from next Monday
        today = date.today()
        days_until_monday = (7 - today.weekday()) % 7
        if days_until_monday == 0:
            days_until_monday = 7
        next_monday = today.replace(day=today.day + days_until_monday)
        updates["week_start"] = next_monday.isoformat()

    state.log_decision(
        NODE_NORMALIZE_INPUT,
        "validated_input",
        f"Profile {state.profile.profile_id} validated",
    )

    return updates


async def fetch_candidates_node(state: PlanState) -> dict:
    """Fetch candidate recipes from external sources."""
    logger.info(f"[{state.trace_id}] Fetching candidate recipes")

    updates = {"current_node": NODE_FETCH_CANDIDATES}
    candidates = []
    warnings = []

    # Get preferences
    profile = state.profile
    cuisines = profile.preferences.cuisines if profile else []
    dislikes = profile.dislikes if profile else []

    # Fetch from local store first
    local_store = get_local_store()
    local_recipes = local_store.get_all()
    candidates.extend(local_recipes)
    logger.info(f"Fetched {len(local_recipes)} recipes from local store")

    # Fetch from TheMealDB
    client = TheMealDBClient()
    try:
        # Search by preferred cuisines
        for cuisine in cuisines[:2]:  # Limit to 2 cuisines
            area_results = await client.filter_by_area(cuisine)
            for ref in area_results[:5]:  # 5 per cuisine
                meal_id = ref.get("idMeal")
                if meal_id:
                    recipe = await client.get_by_id(meal_id)
                    if recipe:
                        candidates.append(recipe)

        # Get some diverse categories
        for category in ["Chicken", "Beef", "Vegetarian", "Seafood"][:3]:
            cat_results = await client.filter_by_category(category)
            for ref in cat_results[:3]:
                meal_id = ref.get("idMeal")
                if meal_id:
                    recipe = await client.get_by_id(meal_id)
                    if recipe:
                        candidates.append(recipe)

        # Get a few random recipes for variety
        for _ in range(5):
            random_recipe = await client.get_random()
            if random_recipe:
                candidates.append(random_recipe)

    except Exception as e:
        logger.error(f"Error fetching from TheMealDB: {e}")
        warnings.append(f"TheMealDB fetch error: {str(e)}")

    finally:
        await client.close()

    # Filter out dislikes
    if dislikes:
        dislikes_lower = [d.lower() for d in dislikes]
        filtered = []
        for recipe in candidates:
            has_dislike = False
            for ing in recipe.ingredients:
                if any(d in ing.name.lower() for d in dislikes_lower):
                    has_dislike = True
                    break
            if not has_dislike:
                filtered.append(recipe)
        candidates = filtered

    # Remove duplicates by source_id
    seen = set()
    unique_candidates = []
    for r in candidates:
        key = f"{r.source}:{r.source_id}"
        if key not in seen:
            seen.add(key)
            unique_candidates.append(r)

    logger.info(f"Total unique candidates: {len(unique_candidates)}")

    state.log_decision(
        NODE_FETCH_CANDIDATES,
        "fetched_recipes",
        f"Fetched {len(unique_candidates)} candidate recipes",
    )

    updates["candidate_recipes_raw"] = unique_candidates
    updates["warnings"] = warnings

    return updates


async def normalize_recipes_node(state: PlanState) -> dict:
    """Normalize recipe ingredients and parse measurements."""
    logger.info(f"[{state.trace_id}] Normalizing recipes")

    updates = {"current_node": NODE_NORMALIZE_RECIPES}
    normalized_recipes = []
    warnings = []

    for raw in state.candidate_recipes_raw:
        normalized_ings = []

        for ing in raw.ingredients:
            # Normalize ingredient name
            ing_info = normalize_ingredient(ing.name)

            # Parse and convert measurement
            density = get_density(ing_info["canonical_id"])
            measure_info = normalize_measure(ing.measure, ing.name, density)

            normalized_ings.append(
                IngredientNormalized(
                    canonical_id=ing_info["canonical_id"],
                    display_name=ing_info["display_name"],
                    original_name=ing.name,
                    original_measure=ing.measure,
                    grams=measure_info["grams"],
                    allergen_flags=ing_info["allergen_flags"],
                    confidence=ConfidenceLevel.MEDIUM
                    if ing_info["matched"]
                    else ConfidenceLevel.LOW,
                )
            )

            if not ing_info["matched"]:
                warnings.append(f"Unknown ingredient: {ing.name}")

        # Determine suitable meal types
        suitable_meals = []
        tags_lower = [t.lower() for t in raw.tags]
        category_lower = (raw.category or "").lower()

        if any(t in tags_lower + [category_lower] for t in ["breakfast", "brunch"]):
            suitable_meals.append(MealType.BREAKFAST)
        if any(t in tags_lower + [category_lower] for t in ["lunch", "salad", "light"]):
            suitable_meals.append(MealType.LUNCH)
        if any(t in tags_lower + [category_lower] for t in ["dinner", "main", "beef", "chicken", "seafood"]):
            suitable_meals.append(MealType.DINNER)
        if any(t in tags_lower + [category_lower] for t in ["snack", "appetizer", "dessert"]):
            suitable_meals.append(MealType.SNACK)

        # Default to dinner if no specific type
        if not suitable_meals:
            suitable_meals = [MealType.DINNER, MealType.LUNCH]

        # Estimate cook time (default 30 min if not available)
        cook_time = 30  # default
        if "quick" in tags_lower:
            cook_time = 15
        elif "slow" in tags_lower or "stew" in tags_lower:
            cook_time = 60

        normalized_recipes.append(
            RecipeNormalized(
                recipe_id=f"{raw.source}:{raw.source_id}",
                name=raw.name,
                source=raw.source,
                servings=4,  # default
                cook_time_min=cook_time,
                prep_time_min=15,  # default
                ingredients=normalized_ings,
                steps_compact=raw.instructions.split("\n")[:5] if raw.instructions else [],
                tags=raw.tags,
                suitable_meals=suitable_meals,
                cuisine=raw.area,
            )
        )

    logger.info(f"Normalized {len(normalized_recipes)} recipes")

    state.log_decision(
        NODE_NORMALIZE_RECIPES,
        "normalized_recipes",
        f"Normalized {len(normalized_recipes)} recipes",
    )

    updates["candidate_recipes_normalized"] = normalized_recipes
    updates["warnings"] = warnings

    return updates


async def enrich_nutrition_node(state: PlanState) -> dict:
    """Enrich recipes with nutrition data."""
    logger.info(f"[{state.trace_id}] Enriching nutrition data")

    updates = {"current_node": NODE_ENRICH_NUTRITION}
    enriched = {}
    warnings = []

    for recipe in state.candidate_recipes_normalized:
        total_macros = Macros()
        total_micros = Micros()
        ingredient_breakdown = {}

        for ing in recipe.ingredients:
            # Look up nutrition
            nutrients = await lookup_nutrition_with_fallback(ing.display_name)

            if nutrients:
                # Scale to actual grams used
                scale = ing.grams / 100

                ing_macros = Macros(
                    kcal=nutrients.macros.kcal * scale,
                    protein_g=nutrients.macros.protein_g * scale,
                    carbs_g=nutrients.macros.carbs_g * scale,
                    fat_g=nutrients.macros.fat_g * scale,
                )

                total_macros.kcal += ing_macros.kcal
                total_macros.protein_g += ing_macros.protein_g
                total_macros.carbs_g += ing_macros.carbs_g
                total_macros.fat_g += ing_macros.fat_g

                total_micros.fiber_g += nutrients.micros.fiber_g * scale
                total_micros.sodium_mg += nutrients.micros.sodium_mg * scale

                ingredient_breakdown[ing.canonical_id] = ing_macros
            else:
                warnings.append(f"No nutrition data for: {ing.display_name}")

        # Calculate per serving
        servings = recipe.servings or 4
        per_serving = Macros(
            kcal=total_macros.kcal / servings,
            protein_g=total_macros.protein_g / servings,
            carbs_g=total_macros.carbs_g / servings,
            fat_g=total_macros.fat_g / servings,
        )

        nutrition = RecipeNutrition(
            per_serving=per_serving,
            per_serving_micros=Micros(
                fiber_g=total_micros.fiber_g / servings,
                sodium_mg=total_micros.sodium_mg / servings,
            ),
            total=total_macros,
            total_micros=total_micros,
            ingredient_breakdown=ingredient_breakdown,
        )

        enriched[recipe.recipe_id] = EnrichedRecipe(
            recipe_id=recipe.recipe_id,
            name=recipe.name,
            normalized=recipe,
            nutrition=nutrition,
            cost=RecipeCost(),  # Will be filled in pricing node
            warnings=[],
        )

    logger.info(f"Enriched {len(enriched)} recipes with nutrition")

    state.log_decision(
        NODE_ENRICH_NUTRITION,
        "enriched_nutrition",
        f"Added nutrition data to {len(enriched)} recipes",
    )

    updates["enriched_recipes"] = enriched
    updates["warnings"] = warnings

    return updates


async def enrich_pricing_node(state: PlanState) -> dict:
    """Enrich recipes with pricing data."""
    logger.info(f"[{state.trace_id}] Enriching pricing data")

    updates = {"current_node": NODE_ENRICH_PRICING}
    enriched = state.enriched_recipes.copy()

    for recipe_id, recipe in enriched.items():
        total_cost = 0.0
        ingredient_costs = {}

        for ing in recipe.normalized.ingredients:
            estimate = get_unit_price(ing.canonical_id, ing.grams)
            ingredient_costs[ing.canonical_id] = estimate.usd_total
            total_cost += estimate.usd_total

        servings = recipe.normalized.servings or 4
        recipe.cost = RecipeCost(
            usd_per_serving=round(total_cost / servings, 2),
            usd_total=round(total_cost, 2),
            ingredient_costs=ingredient_costs,
            confidence=ConfidenceLevel.MEDIUM,
        )

    logger.info(f"Added pricing to {len(enriched)} recipes")

    state.log_decision(
        NODE_ENRICH_PRICING,
        "enriched_pricing",
        f"Added pricing data to {len(enriched)} recipes",
    )

    updates["enriched_recipes"] = enriched

    return updates


async def draft_plan_node(state: PlanState) -> dict:
    """Create initial draft meal plan."""
    logger.info(f"[{state.trace_id}] Creating draft plan")

    updates = {"current_node": NODE_DRAFT_PLAN}

    draft = await create_initial_plan(state)

    # Validate that meals were actually assigned
    total_meals = sum(len(day.meals) for day in draft)
    days_with_meals = sum(1 for day in draft if day.meals)
    
    if total_meals == 0:
        error_msg = (
            f"Failed to create meal plan: No meals were assigned to any day. "
            f"Created {len(draft)} days but all have empty meals."
        )
        logger.error(f"[{state.trace_id}] {error_msg}")
        updates["has_error"] = True
        updates["error_message"] = error_msg
        return updates
    
    if days_with_meals < len(draft):
        logger.warning(
            f"[{state.trace_id}] Some days missing meals: {days_with_meals}/{len(draft)} days have meals. "
            f"Total meals assigned: {total_meals}"
        )

    state.log_decision(
        NODE_DRAFT_PLAN,
        "created_draft",
        f"Created draft plan with {len(draft)} days, {total_meals} total meals",
    )

    updates["draft_plan"] = draft
    updates["iterations_used"] = state.iterations_used + 1

    return updates


async def evaluate_plan_node(state: PlanState) -> dict:
    """Evaluate the current plan."""
    logger.info(f"[{state.trace_id}] Evaluating plan")

    updates = {"current_node": NODE_EVALUATE_PLAN}

    # Build nutrition and cost summaries
    total_kcal = 0.0
    total_protein = 0.0
    total_carbs = 0.0
    total_fat = 0.0
    total_cost = 0.0
    daily_breakdown = {}

    for day in state.draft_plan:
        day_kcal = 0.0
        day_protein = 0.0
        day_carbs = 0.0
        day_fat = 0.0

        if not day.meals:
            logger.warning(
                f"[{state.trace_id}] Day {day.day} has no meals assigned! "
                f"This will result in 0 nutrition for this day."
            )
        else:
            for meal_type, slot in day.meals.items():
                recipe = state.enriched_recipes.get(slot.recipe_id)
                if recipe:
                    servings = slot.servings
                    day_kcal += recipe.nutrition.per_serving.kcal * servings
                    day_protein += recipe.nutrition.per_serving.protein_g * servings
                    day_carbs += recipe.nutrition.per_serving.carbs_g * servings
                    day_fat += recipe.nutrition.per_serving.fat_g * servings
                    total_cost += recipe.cost.usd_per_serving * servings
                else:
                    logger.warning(
                        f"[{state.trace_id}] Recipe {slot.recipe_id} not found in enriched_recipes "
                        f"for {day.day} {meal_type.value}"
                    )

        total_kcal += day_kcal
        total_protein += day_protein
        total_carbs += day_carbs
        total_fat += day_fat

        daily_breakdown[day.day] = Macros(
            kcal=day_kcal,
            protein_g=day_protein,
            carbs_g=day_carbs,
            fat_g=day_fat,
        )

    num_days = len(state.draft_plan) or 7

    nutrition_summary = NutritionSummary(
        avg_daily_kcal=total_kcal / num_days,
        avg_daily_protein_g=total_protein / num_days,
        avg_daily_carbs_g=total_carbs / num_days,
        avg_daily_fat_g=total_fat / num_days,
        total_weekly_kcal=total_kcal,
        daily_breakdown=daily_breakdown,
    )

    cost_summary = CostSummary(
        weekly_total_usd=total_cost,
        daily_average_usd=total_cost / num_days,
    )

    # Create temporary plan for evaluation
    temp_plan = MealPlan(
        plan_id=state.plan_id,
        profile_id=state.profile.profile_id if state.profile else "",
        week_start=date.fromisoformat(state.week_start) if state.week_start else date.today(),
        days=state.draft_plan,
        recipes=state.enriched_recipes,
        nutrition_summary=nutrition_summary,
        cost_summary=cost_summary,
    )

    # Run evaluation
    report = evaluate_plan(temp_plan, state.profile, state.enriched_recipes)

    logger.info(
        f"Evaluation: valid={report.is_valid}, "
        f"hard_violations={len(report.hard_violations)}, "
        f"soft_violations={len(report.soft_violations)}, "
        f"score={report.scores.overall_score}"
    )

    state.log_decision(
        NODE_EVALUATE_PLAN,
        "evaluated",
        f"Score: {report.scores.overall_score}, Violations: {len(report.hard_violations) + len(report.soft_violations)}",
    )

    updates["evaluation_report"] = report

    return updates


async def repair_curator_node(state: PlanState) -> dict:
    """Curator agent repairs the plan."""
    logger.info(f"[{state.trace_id}] Curator repairing plan")

    updates = {"current_node": NODE_REPAIR_CURATOR}

    new_draft = await repair_plan(state, "curator")

    state.log_decision(
        NODE_REPAIR_CURATOR,
        "repaired",
        "Curator made recipe swaps",
    )

    updates["draft_plan"] = new_draft
    updates["iterations_used"] = state.iterations_used + 1

    return updates


async def repair_nutritionist_node(state: PlanState) -> dict:
    """Nutritionist agent repairs the plan."""
    logger.info(f"[{state.trace_id}] Nutritionist adjusting plan")

    updates = {"current_node": NODE_REPAIR_NUTRITIONIST}

    # Store count of recipes before modification
    recipes_before = len(state.enriched_recipes)

    new_draft = await adjust_for_nutrition(state)

    # Check if new recipes were added (modified recipes)
    recipes_after = len(state.enriched_recipes)
    if recipes_after > recipes_before:
        logger.info(
            f"[{state.trace_id}] Added {recipes_after - recipes_before} modified recipes. "
            f"Total recipes: {recipes_after}"
        )
        # Explicitly include enriched_recipes in updates to ensure persistence
        # (even though we mutate state directly, this ensures LangGraph sees the update)
        updates["enriched_recipes"] = state.enriched_recipes

    state.log_decision(
        NODE_REPAIR_NUTRITIONIST,
        "adjusted",
        "Nutritionist made nutrition adjustments",
    )

    updates["draft_plan"] = new_draft
    updates["iterations_used"] = state.iterations_used + 1

    return updates


async def repair_budgeter_node(state: PlanState) -> dict:
    """Budget agent repairs the plan."""
    logger.info(f"[{state.trace_id}] Budgeter optimizing plan")

    updates = {"current_node": NODE_REPAIR_BUDGETER}

    new_draft = await optimize_for_budget(state)

    state.log_decision(
        NODE_REPAIR_BUDGETER,
        "optimized",
        "Budgeter made cost optimizations",
    )

    updates["draft_plan"] = new_draft
    updates["iterations_used"] = state.iterations_used + 1

    return updates


async def repair_scheduler_node(state: PlanState) -> dict:
    """Scheduler agent repairs the plan."""
    logger.info(f"[{state.trace_id}] Scheduler optimizing plan")

    updates = {"current_node": NODE_REPAIR_SCHEDULER}

    new_draft = await optimize_schedule(state)

    state.log_decision(
        NODE_REPAIR_SCHEDULER,
        "scheduled",
        "Scheduler optimized timing and variety",
    )

    updates["draft_plan"] = new_draft
    updates["iterations_used"] = state.iterations_used + 1

    return updates


async def finalize_outputs_node(state: PlanState) -> dict:
    """Finalize the plan and build outputs."""
    logger.info(f"[{state.trace_id}] Finalizing outputs")

    updates = {"current_node": NODE_FINALIZE}

    # Calculate final summaries
    total_kcal = 0.0
    total_protein = 0.0
    total_carbs = 0.0
    total_fat = 0.0
    total_cost = 0.0
    daily_breakdown = {}

    for day in state.draft_plan:
        day_kcal = 0.0
        day_protein = 0.0
        day_carbs = 0.0
        day_fat = 0.0

        if not day.meals:
            logger.warning(
                f"[{state.trace_id}] Day {day.day} has no meals assigned! "
                f"This will result in 0 nutrition for this day."
            )
        else:
            for meal_type, slot in day.meals.items():
                recipe = state.enriched_recipes.get(slot.recipe_id)
                if recipe:
                    servings = slot.servings
                    day_kcal += recipe.nutrition.per_serving.kcal * servings
                    day_protein += recipe.nutrition.per_serving.protein_g * servings
                    day_carbs += recipe.nutrition.per_serving.carbs_g * servings
                    day_fat += recipe.nutrition.per_serving.fat_g * servings
                    total_cost += recipe.cost.usd_per_serving * servings
                else:
                    logger.warning(
                        f"[{state.trace_id}] Recipe {slot.recipe_id} not found in enriched_recipes "
                        f"for {day.day} {meal_type.value}"
                    )

        total_kcal += day_kcal
        total_protein += day_protein
        total_carbs += day_carbs
        total_fat += day_fat

        daily_breakdown[day.day] = Macros(
            kcal=day_kcal,
            protein_g=day_protein,
            carbs_g=day_carbs,
            fat_g=day_fat,
        )

    num_days = len(state.draft_plan) or 7
    
    # Log summary for debugging
    days_with_meals = sum(1 for day in state.draft_plan if day.meals)
    total_meals = sum(len(day.meals) for day in state.draft_plan)
    logger.info(
        f"[{state.trace_id}] Nutrition calculation: {days_with_meals}/{num_days} days have meals, "
        f"{total_meals} total meals, {total_kcal:.0f} total kcal, {total_protein:.0f}g total protein"
    )

    nutrition_summary = NutritionSummary(
        avg_daily_kcal=total_kcal / num_days,
        avg_daily_protein_g=total_protein / num_days,
        avg_daily_carbs_g=total_carbs / num_days,
        avg_daily_fat_g=total_fat / num_days,
        total_weekly_kcal=total_kcal,
        daily_breakdown=daily_breakdown,
    )

    cost_summary = CostSummary(
        weekly_total_usd=round(total_cost, 2),
        daily_average_usd=round(total_cost / num_days, 2),
    )

    # Build final plan
    final_plan = MealPlan(
        plan_id=state.plan_id,
        profile_id=state.profile.profile_id if state.profile else "",
        week_start=date.fromisoformat(state.week_start) if state.week_start else date.today(),
        days=state.draft_plan,
        recipes=state.enriched_recipes,
        nutrition_summary=nutrition_summary,
        cost_summary=cost_summary,
        evaluation=state.evaluation_report,
        warnings=state.warnings,
    )

    # Build shopping list
    shopping_list = build_shopping_list(final_plan, state.enriched_recipes)
    final_plan.shopping_list = shopping_list

    # Build prep schedule
    if state.profile:
        prep_schedule = build_prep_schedule(
            final_plan, state.enriched_recipes, state.profile.schedule
        )
        final_plan.prep_schedule = prep_schedule

    logger.info(
        f"Finalized plan: {len(final_plan.days)} days, "
        f"${cost_summary.weekly_total_usd:.2f}/week, "
        f"{nutrition_summary.avg_daily_kcal:.0f} kcal/day"
    )

    state.log_decision(
        NODE_FINALIZE,
        "finalized",
        f"Plan complete with {len(shopping_list.items)} shopping items",
    )

    updates["final_plan"] = final_plan
    updates["shopping_list"] = shopping_list
    updates["is_complete"] = True

    return updates


# =============================================================================
# ROUTING FUNCTIONS
# =============================================================================


def route_after_eval(state: PlanState) -> str:
    """Route based on evaluation results."""
    return route_after_evaluation(state)


# =============================================================================
# GRAPH CONSTRUCTION
# =============================================================================


def create_meal_planner_graph() -> StateGraph:
    """Create the meal planner workflow graph."""

    # Create graph with PlanState
    workflow = StateGraph(PlanState)

    # Add nodes
    workflow.add_node(NODE_NORMALIZE_INPUT, normalize_input_node)
    workflow.add_node(NODE_FETCH_CANDIDATES, fetch_candidates_node)
    workflow.add_node(NODE_NORMALIZE_RECIPES, normalize_recipes_node)
    workflow.add_node(NODE_ENRICH_NUTRITION, enrich_nutrition_node)
    workflow.add_node(NODE_ENRICH_PRICING, enrich_pricing_node)
    workflow.add_node(NODE_DRAFT_PLAN, draft_plan_node)
    workflow.add_node(NODE_EVALUATE_PLAN, evaluate_plan_node)
    workflow.add_node(NODE_REPAIR_CURATOR, repair_curator_node)
    workflow.add_node(NODE_REPAIR_NUTRITIONIST, repair_nutritionist_node)
    workflow.add_node(NODE_REPAIR_BUDGETER, repair_budgeter_node)
    workflow.add_node(NODE_REPAIR_SCHEDULER, repair_scheduler_node)
    workflow.add_node(NODE_FINALIZE, finalize_outputs_node)

    # Set entry point
    workflow.set_entry_point(NODE_NORMALIZE_INPUT)

    # Add edges for main pipeline
    workflow.add_edge(NODE_NORMALIZE_INPUT, NODE_FETCH_CANDIDATES)
    workflow.add_edge(NODE_FETCH_CANDIDATES, NODE_NORMALIZE_RECIPES)
    workflow.add_edge(NODE_NORMALIZE_RECIPES, NODE_ENRICH_NUTRITION)
    workflow.add_edge(NODE_ENRICH_NUTRITION, NODE_ENRICH_PRICING)
    workflow.add_edge(NODE_ENRICH_PRICING, NODE_DRAFT_PLAN)
    workflow.add_edge(NODE_DRAFT_PLAN, NODE_EVALUATE_PLAN)

    # Conditional routing after evaluation
    workflow.add_conditional_edges(
        NODE_EVALUATE_PLAN,
        route_after_eval,
        {
            CURATOR: NODE_REPAIR_CURATOR,
            NUTRITIONIST: NODE_REPAIR_NUTRITIONIST,
            BUDGETER: NODE_REPAIR_BUDGETER,
            SCHEDULER: NODE_REPAIR_SCHEDULER,
            FINALIZE: NODE_FINALIZE,
        },
    )

    # Repair nodes loop back to evaluation
    workflow.add_edge(NODE_REPAIR_CURATOR, NODE_EVALUATE_PLAN)
    workflow.add_edge(NODE_REPAIR_NUTRITIONIST, NODE_EVALUATE_PLAN)
    workflow.add_edge(NODE_REPAIR_BUDGETER, NODE_EVALUATE_PLAN)
    workflow.add_edge(NODE_REPAIR_SCHEDULER, NODE_EVALUATE_PLAN)

    # Finalize ends the workflow
    workflow.add_edge(NODE_FINALIZE, END)

    return workflow


def get_compiled_graph():
    """Get a compiled version of the graph."""
    workflow = create_meal_planner_graph()
    return workflow.compile()

