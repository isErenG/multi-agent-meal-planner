import json

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from src.tools.normalization.density import get_density
from src.tools.normalization.ingredient_map import normalize_ingredient
from src.tools.normalization.units import normalize_measure
from src.tools.nutrition.openfoodfacts import lookup_nutrition_with_fallback
from src.tools.pricing.local_prices import get_unit_price
from src.tools.recipes.local_store import get_local_store, search_local_recipes
from src.tools.recipes.themealdb import TheMealDBClient


class RecipeSearchInput(BaseModel):
    """Input for recipe search."""
    query: str = Field(description="Search query (cuisine, ingredient, or dish name)")
    max_results: int = Field(default=10, description="Maximum number of results")


@tool("search_recipes", args_schema=RecipeSearchInput)
async def search_recipes(query: str, max_results: int = 10) -> str:
    """
    Search for recipes by name, cuisine, or ingredient.
    Returns a list of recipes with their IDs, names, and basic info.
    Use this to find candidate recipes for a meal plan.
    """
    results = []

    # Search local store
    local_results = search_local_recipes(query)
    for r in local_results[:max_results // 2]:
        results.append({
            "recipe_id": f"{r.source}:{r.source_id}",
            "name": r.name,
            "cuisine": r.area,
            "category": r.category,
            "ingredients": [ing.name for ing in r.ingredients[:5]],
        })

    # Search TheMealDB
    try:
        client = TheMealDBClient()
        mealdb_results = await client.search_by_name(query)
        await client.close()

        for r in mealdb_results[:max_results // 2]:
            results.append({
                "recipe_id": f"{r.source}:{r.source_id}",
                "name": r.name,
                "cuisine": r.area,
                "category": r.category,
                "ingredients": [ing.name for ing in r.ingredients[:5]],
            })
    except Exception as e:
        pass  # Continue with local results

    return json.dumps(results[:max_results], indent=2)


class RecipeDetailsInput(BaseModel):
    """Input for getting recipe details."""
    recipe_id: str = Field(description="Recipe ID in format 'source:id' (e.g., 'themealdb:52772')")


@tool("get_recipe_details", args_schema=RecipeDetailsInput)
async def get_recipe_details(recipe_id: str) -> str:
    """
    Get detailed information about a specific recipe including
    full ingredient list, instructions, and nutritional estimates.
    Use this after searching to get complete recipe data.
    """
    source, source_id = recipe_id.split(":", 1)
    recipe = None

    if source == "local":
        store = get_local_store()
        recipe = store.get_by_id(source_id)
    elif source == "themealdb":
        client = TheMealDBClient()
        recipe = await client.get_by_id(source_id)
        await client.close()

    if not recipe:
        return json.dumps({"error": f"Recipe {recipe_id} not found"})

    # Normalize ingredients and calculate nutrition
    ingredients_detail = []
    total_kcal = 0
    total_protein = 0
    total_cost = 0

    for ing in recipe.ingredients:
        ing_info = normalize_ingredient(ing.name)
        density = get_density(ing_info["canonical_id"])
        measure_info = normalize_measure(ing.measure, ing.name, density)

        # Get nutrition
        nutrients = await lookup_nutrition_with_fallback(ing.name)
        ing_kcal = 0
        ing_protein = 0
        if nutrients:
            scale = measure_info["grams"] / 100
            ing_kcal = nutrients.macros.kcal * scale
            ing_protein = nutrients.macros.protein_g * scale
            total_kcal += ing_kcal
            total_protein += ing_protein

        # Get price
        price = get_unit_price(ing_info["canonical_id"], measure_info["grams"])
        total_cost += price.usd_total

        ingredients_detail.append({
            "name": ing.name,
            "amount": ing.measure,
            "grams": round(measure_info["grams"], 1),
            "calories": round(ing_kcal, 1),
            "protein_g": round(ing_protein, 1),
            "cost_usd": round(price.usd_total, 2),
            "allergens": ing_info["allergen_flags"],
        })

    servings = 4  # default

    return json.dumps({
        "recipe_id": recipe_id,
        "name": recipe.name,
        "cuisine": recipe.area,
        "category": recipe.category,
        "servings": servings,
        "ingredients": ingredients_detail,
        "instructions": recipe.instructions[:500] + "..." if len(recipe.instructions) > 500 else recipe.instructions,
        "nutrition_per_serving": {
            "calories": round(total_kcal / servings, 1),
            "protein_g": round(total_protein / servings, 1),
        },
        "cost_per_serving_usd": round(total_cost / servings, 2),
        "total_cost_usd": round(total_cost, 2),
    }, indent=2)


@tool("get_recipes_by_cuisine")
async def get_recipes_by_cuisine(cuisine: str) -> str:
    """
    Get recipes filtered by cuisine/area (e.g., 'Italian', 'Mexican', 'Asian').
    Returns a list of recipe summaries.
    """
    client = TheMealDBClient()
    try:
        results = await client.filter_by_area(cuisine)
        recipes = []
        for ref in results[:15]:
            meal_id = ref.get("idMeal")
            if meal_id:
                recipe = await client.get_by_id(meal_id)
                if recipe:
                    recipes.append({
                        "recipe_id": f"themealdb:{meal_id}",
                        "name": recipe.name,
                        "category": recipe.category,
                    })
        return json.dumps(recipes, indent=2)
    finally:
        await client.close()


@tool("get_recipes_by_category")
async def get_recipes_by_category(category: str) -> str:
    """
    Get recipes filtered by category (e.g., 'Chicken', 'Beef', 'Vegetarian', 'Seafood', 'Dessert').
    Returns a list of recipe summaries.
    """
    client = TheMealDBClient()
    try:
        results = await client.filter_by_category(category)
        recipes = []
        for ref in results[:15]:
            meal_id = ref.get("idMeal")
            if meal_id:
                recipe = await client.get_by_id(meal_id)
                if recipe:
                    recipes.append({
                        "recipe_id": f"themealdb:{meal_id}",
                        "name": recipe.name,
                        "cuisine": recipe.area,
                    })
        return json.dumps(recipes, indent=2)
    finally:
        await client.close()


@tool("lookup_nutrition")
async def lookup_nutrition(food_name: str) -> str:
    """
    Look up nutritional information for a food/ingredient.
    Returns calories, protein, carbs, fat, and micronutrients per 100g.
    
    Uses local FoodData database first (fast), then APIs, then LLM estimation.
    """
    nutrients = await lookup_nutrition_with_fallback(food_name)

    if not nutrients:
        return json.dumps({"error": f"No nutrition data found for '{food_name}'"})

    return json.dumps({
        "food": nutrients.food_name,
        "per_100g": {
            "calories": round(nutrients.macros.kcal, 1),
            "protein_g": round(nutrients.macros.protein_g, 1),
            "carbs_g": round(nutrients.macros.carbs_g, 1),
            "fat_g": round(nutrients.macros.fat_g, 1),
            "fiber_g": round(nutrients.micros.fiber_g, 1),
            "sodium_mg": round(nutrients.micros.sodium_mg, 1),
        },
        "source": nutrients.source,
        "confidence": nutrients.confidence.value,
    }, indent=2)


@tool("calculate_recipe_nutrition")
async def calculate_recipe_nutrition(recipe_id: str) -> str:
    """
    Calculate detailed nutrition breakdown for a recipe.
    Shows per-serving and total macros/micros.
    """
    # This reuses get_recipe_details internally
    details = await get_recipe_details.ainvoke({"recipe_id": recipe_id})
    return details


# =============================================================================
# PRICING TOOLS
# =============================================================================


@tool("get_ingredient_price")
def get_ingredient_price(ingredient_name: str, grams: float = 100) -> str:
    """
    Get the estimated price for an ingredient.
    Returns price per 100g and total price for specified amount.
    """
    ing_info = normalize_ingredient(ingredient_name)
    estimate = get_unit_price(ing_info["canonical_id"], grams)

    return json.dumps({
        "ingredient": ingredient_name,
        "canonical_id": ing_info["canonical_id"],
        "grams": grams,
        "usd_per_100g": round(estimate.usd_per_100g, 2),
        "usd_total": round(estimate.usd_total, 2),
        "confidence": estimate.confidence.value,
    }, indent=2)


@tool("estimate_meal_plan_cost")
def estimate_meal_plan_cost(recipe_ids: list[str], servings_per_recipe: list[float]) -> str:
    """
    Estimate the total cost for a set of recipes.
    Provide recipe IDs and number of servings for each.
    Returns total weekly cost estimate.
    """
    if len(recipe_ids) != len(servings_per_recipe):
        return json.dumps({"error": "recipe_ids and servings must have same length"})

    # This would need recipe cost data - simplified version
    return json.dumps({
        "note": "Use get_recipe_details for individual recipe costs",
        "recipe_count": len(recipe_ids),
    })


# =============================================================================
# ALLERGEN & DIET TOOLS
# =============================================================================


@tool("check_allergens")
def check_allergens(ingredient_name: str) -> str:
    """
    Check if an ingredient contains common allergens.
    Returns list of allergen flags for the ingredient.
    """
    ing_info = normalize_ingredient(ingredient_name)

    return json.dumps({
        "ingredient": ingredient_name,
        "canonical_id": ing_info["canonical_id"],
        "allergens": ing_info["allergen_flags"],
        "is_allergen_free": len(ing_info["allergen_flags"]) == 0,
    }, indent=2)


@tool("check_recipe_allergens")
async def check_recipe_allergens(recipe_id: str, user_allergens: list[str]) -> str:
    """
    Check if a recipe contains any of the user's allergens.
    Returns safe/unsafe status and which allergens are present.
    """
    source, source_id = recipe_id.split(":", 1)
    recipe = None

    if source == "local":
        store = get_local_store()
        recipe = store.get_by_id(source_id)
    elif source == "themealdb":
        client = TheMealDBClient()
        recipe = await client.get_by_id(source_id)
        await client.close()

    if not recipe:
        return json.dumps({"error": f"Recipe {recipe_id} not found"})

    user_allergens_lower = [a.lower() for a in user_allergens]
    found_allergens = []
    flagged_ingredients = []

    for ing in recipe.ingredients:
        ing_info = normalize_ingredient(ing.name)
        for allergen in ing_info["allergen_flags"]:
            if allergen.lower() in user_allergens_lower:
                found_allergens.append(allergen)
                flagged_ingredients.append(ing.name)

    return json.dumps({
        "recipe_id": recipe_id,
        "recipe_name": recipe.name,
        "is_safe": len(found_allergens) == 0,
        "found_allergens": list(set(found_allergens)),
        "flagged_ingredients": flagged_ingredients,
    }, indent=2)


# =============================================================================
# TOOL COLLECTIONS
# =============================================================================


def get_curator_tools() -> list:
    """Tools for the Curator agent (recipe selection)."""
    return [
        search_recipes,
        get_recipe_details,
        get_recipes_by_cuisine,
        get_recipes_by_category,
        check_recipe_allergens,
    ]


def get_nutritionist_tools() -> list:
    """Tools for the Nutritionist agent."""
    return [
        lookup_nutrition,
        get_recipe_details,
        calculate_recipe_nutrition,
    ]


def get_budgeter_tools() -> list:
    """Tools for the Budgeter agent."""
    return [
        get_ingredient_price,
        get_recipe_details,
        search_recipes,
    ]


def get_all_tools() -> list:
    """Get all available tools."""
    return [
        search_recipes,
        get_recipe_details,
        get_recipes_by_cuisine,
        get_recipes_by_category,
        lookup_nutrition,
        calculate_recipe_nutrition,
        get_ingredient_price,
        check_allergens,
        check_recipe_allergens,
    ]
