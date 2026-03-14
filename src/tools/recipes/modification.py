"""
Recipe modification utilities for ingredient substitution.

This module handles:
- Cloning recipes with modifications
- Substituting ingredients
- Recalculating nutrition and cost after modifications
- Updating recipe instructions
"""

import logging
from copy import deepcopy
from typing import Optional

from src.api.models import (
    EnrichedRecipe,
    IngredientNormalized,
    RecipeNormalized,
    RecipeNutrition,
    RecipeCost,
    Macros,
    Micros,
    ConfidenceLevel,
)
from src.agents.nutritionist.models import IngredientSubstitution
from src.tools.nutrition import lookup_nutrition_with_fallback
from src.tools.pricing import get_unit_price
from src.tools.normalization.ingredient_map import normalize_ingredient
from src.tools.normalization.units import parse_measure
from src.tools.normalization.density import get_density

logger = logging.getLogger(__name__)


async def modify_recipe_with_substitutions(
    original_recipe: EnrichedRecipe,
    substitutions: list[IngredientSubstitution],
    new_recipe_id: Optional[str] = None,
    new_recipe_name: Optional[str] = None,
) -> EnrichedRecipe:
    """
    Create a modified version of a recipe with ingredient substitutions.
    
    Args:
        original_recipe: The original recipe to modify
        substitutions: List of ingredient substitutions to apply
        new_recipe_id: Optional new recipe ID (defaults to original + '_modified')
        new_recipe_name: Optional new recipe name (defaults to original + ' (Modified)')
    
    Returns:
        Modified EnrichedRecipe with updated ingredients, nutrition, and cost
    """
    # Create new recipe ID and name
    if not new_recipe_id:
        new_recipe_id = f"{original_recipe.recipe_id}_modified"
    if not new_recipe_name:
        new_recipe_name = f"{original_recipe.name} (Modified)"
    
    # Deep copy the normalized recipe
    modified_normalized = deepcopy(original_recipe.normalized)
    modified_normalized.recipe_id = new_recipe_id
    modified_normalized.name = new_recipe_name
    
    # Create substitution map for quick lookup
    substitution_map = {}
    for sub in substitutions:
        # Match by canonical_id or display_name
        substitution_map[sub.original_ingredient.lower()] = sub
    
    # Apply substitutions to ingredients
    modified_ingredients = []
    for ing in modified_normalized.ingredients:
        # Check if this ingredient should be substituted
        should_substitute = False
        substitution = None
        
        # Try matching by canonical_id first
        if ing.canonical_id.lower() in substitution_map:
            should_substitute = True
            substitution = substitution_map[ing.canonical_id.lower()]
        # Try matching by display_name
        elif ing.display_name.lower() in substitution_map:
            should_substitute = True
            substitution = substitution_map[ing.display_name.lower()]
        # Try matching by original_name
        elif ing.original_name.lower() in substitution_map:
            should_substitute = True
            substitution = substitution_map[ing.original_name.lower()]
        
        if should_substitute and substitution:
            # Create new ingredient with substitution
            new_ing = await _create_substituted_ingredient(ing, substitution)
            if new_ing:
                modified_ingredients.append(new_ing)
                logger.info(
                    f"Substituted {ing.display_name} -> {substitution.substitute_ingredient} "
                    f"in {new_recipe_name}"
                )
            else:
                # If substitution failed, keep original
                modified_ingredients.append(ing)
                logger.warning(f"Failed to substitute {ing.display_name}, keeping original")
        else:
            # Keep original ingredient
            modified_ingredients.append(ing)
    
    modified_normalized.ingredients = modified_ingredients
    
    # Recalculate nutrition
    modified_nutrition = await _recalculate_nutrition(modified_normalized)
    
    # Recalculate cost
    modified_cost = await _recalculate_cost(modified_normalized)
    
    # Update instructions if needed
    modified_instructions = _update_instructions(
        modified_normalized.steps_compact,
        substitutions
    )
    modified_normalized.steps_compact = modified_instructions
    
    # Create modified recipe
    modified_recipe = EnrichedRecipe(
        recipe_id=new_recipe_id,
        name=new_recipe_name,
        normalized=modified_normalized,
        nutrition=modified_nutrition,
        cost=modified_cost,
        warnings=original_recipe.warnings + [
            f"Modified from {original_recipe.recipe_id} with ingredient substitutions"
        ],
    )
    
    return modified_recipe


async def _create_substituted_ingredient(
    original_ing: IngredientNormalized,
    substitution: IngredientSubstitution,
) -> Optional[IngredientNormalized]:
    """Create a new ingredient from a substitution."""
    try:
        # Normalize the substitute ingredient
        sub_info = normalize_ingredient(substitution.substitute_ingredient)
        
        # Calculate new quantity (apply quantity adjustment)
        original_grams = original_ing.grams
        new_grams = original_grams * substitution.quantity_adjustment
        
        # Parse original measure to get unit
        quantity, unit = parse_measure(original_ing.original_measure)
        if quantity is None:
            quantity = 1.0
        
        # Adjust quantity
        new_quantity = quantity * substitution.quantity_adjustment
        
        # Format new measure
        if unit:
            new_measure = f"{new_quantity:.2f} {unit}".rstrip('0').rstrip('.')
        else:
            new_measure = f"{new_quantity:.2f}"
        
        # Create new ingredient
        new_ing = IngredientNormalized(
            canonical_id=substitution.substitute_canonical_id,
            display_name=substitution.substitute_ingredient,
            original_name=substitution.substitute_ingredient,
            original_measure=new_measure,
            grams=new_grams,
            allergen_flags=sub_info.get("allergen_flags", []),
            confidence=substitution.confidence,
        )
        
        return new_ing
    
    except Exception as e:
        logger.error(f"Error creating substituted ingredient: {e}")
        return None


async def _recalculate_nutrition(
    normalized_recipe: RecipeNormalized,
) -> RecipeNutrition:
    """Recalculate nutrition for a modified recipe."""
    ingredient_breakdown = {}
    total_macros = Macros()
    total_micros = Micros()
    
    servings = normalized_recipe.servings or 4
    missing_nutrition = []
    
    for ing in normalized_recipe.ingredients:
        # Lookup nutrition
        nutrients = await lookup_nutrition_with_fallback(ing.display_name)
        
        if nutrients:
            # Calculate nutrition for this ingredient
            scale = ing.grams / 100.0  # Convert from per 100g to actual grams
            
            ing_macros = Macros(
                kcal=nutrients.macros.kcal * scale,
                protein_g=nutrients.macros.protein_g * scale,
                carbs_g=nutrients.macros.carbs_g * scale,
                fat_g=nutrients.macros.fat_g * scale,
            )
            
            ing_micros = Micros(
                fiber_g=nutrients.micros.fiber_g * scale,
                sugar_g=nutrients.micros.sugar_g * scale,
                sodium_mg=nutrients.micros.sodium_mg * scale,
                iron_mg=nutrients.micros.iron_mg * scale,
                calcium_mg=nutrients.micros.calcium_mg * scale,
                vitamin_c_mg=nutrients.micros.vitamin_c_mg * scale,
                vitamin_a_iu=nutrients.micros.vitamin_a_iu * scale,
            )
            
            # Add to totals
            total_macros.kcal += ing_macros.kcal
            total_macros.protein_g += ing_macros.protein_g
            total_macros.carbs_g += ing_macros.carbs_g
            total_macros.fat_g += ing_macros.fat_g
            
            total_micros.fiber_g += ing_micros.fiber_g
            total_micros.sugar_g += ing_micros.sugar_g
            total_micros.sodium_mg += ing_micros.sodium_mg
            total_micros.iron_mg += ing_micros.iron_mg
            total_micros.calcium_mg += ing_micros.calcium_mg
            total_micros.vitamin_c_mg += ing_micros.vitamin_c_mg
            total_micros.vitamin_a_iu += ing_micros.vitamin_a_iu
            
            # Store breakdown
            ingredient_breakdown[ing.canonical_id] = ing_macros
        else:
            missing_nutrition.append(ing.display_name)
            logger.warning(
                f"Missing nutrition data for ingredient '{ing.display_name}' "
                f"in modified recipe {normalized_recipe.recipe_id}. "
                f"This will result in incomplete nutrition calculation."
            )
    
    # Warn if nutrition is zero or very low (likely due to missing data)
    if total_macros.kcal == 0 and normalized_recipe.ingredients:
        logger.error(
            f"Modified recipe {normalized_recipe.recipe_id} has 0 calories! "
            f"Missing nutrition for: {missing_nutrition}. "
            f"This will cause nutrition calculations to fail."
        )
    elif total_macros.kcal < 10 and normalized_recipe.ingredients:
        logger.warning(
            f"Modified recipe {normalized_recipe.recipe_id} has very low calories ({total_macros.kcal:.0f}). "
            f"Missing nutrition for: {missing_nutrition}"
        )
    
    # Calculate per-serving values
    per_serving_macros = Macros(
        kcal=total_macros.kcal / servings,
        protein_g=total_macros.protein_g / servings,
        carbs_g=total_macros.carbs_g / servings,
        fat_g=total_macros.fat_g / servings,
    )
    
    per_serving_micros = Micros(
        fiber_g=total_micros.fiber_g / servings,
        sugar_g=total_micros.sugar_g / servings,
        sodium_mg=total_micros.sodium_mg / servings,
        iron_mg=total_micros.iron_mg / servings,
        calcium_mg=total_micros.calcium_mg / servings,
        vitamin_c_mg=total_micros.vitamin_c_mg / servings,
        vitamin_a_iu=total_micros.vitamin_a_iu / servings,
    )
    
    return RecipeNutrition(
        per_serving=per_serving_macros,
        per_serving_micros=per_serving_micros,
        total=total_macros,
        total_micros=total_micros,
        ingredient_breakdown=ingredient_breakdown,
    )


async def _recalculate_cost(
    normalized_recipe: RecipeNormalized,
) -> RecipeCost:
    """Recalculate cost for a modified recipe."""
    ingredient_costs = {}
    total_cost = 0.0
    
    servings = normalized_recipe.servings or 4
    
    for ing in normalized_recipe.ingredients:
        # Get price
        price_estimate = get_unit_price(ing.canonical_id, ing.grams)
        ingredient_cost = price_estimate.usd_total
        
        ingredient_costs[ing.canonical_id] = ingredient_cost
        total_cost += ingredient_cost
    
    per_serving_cost = total_cost / servings if servings > 0 else 0.0
    
    return RecipeCost(
        usd_per_serving=per_serving_cost,
        usd_total=total_cost,
        ingredient_costs=ingredient_costs,
        confidence=ConfidenceLevel.MEDIUM,
    )


def _update_instructions(
    original_steps: list[str],
    substitutions: list[IngredientSubstitution],
) -> list[str]:
    """
    Update recipe instructions to reflect ingredient substitutions.
    
    This is a simple implementation - could be enhanced with LLM for more
    sophisticated instruction updates.
    """
    if not substitutions:
        return original_steps
    
    # Create substitution mapping for instruction updates
    sub_map = {}
    for sub in substitutions:
        sub_map[sub.original_ingredient.lower()] = sub.substitute_ingredient
    
    # Simple text replacement in instructions
    updated_steps = []
    for step in original_steps:
        updated_step = step
        for orig, sub in sub_map.items():
            # Replace ingredient mentions (case-insensitive)
            import re
            pattern = re.compile(re.escape(orig), re.IGNORECASE)
            updated_step = pattern.sub(sub, updated_step)
        updated_steps.append(updated_step)
    
    # Add note about substitutions if instructions changed
    if updated_steps != original_steps:
        updated_steps.insert(0, "Note: This recipe has been modified with ingredient substitutions.")
    
    return updated_steps

