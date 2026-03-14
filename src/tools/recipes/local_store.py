"""
Local recipe store for curated/seed recipes.

This provides stable, reproducible recipes that don't depend on external APIs.
"""

import json
import logging
from pathlib import Path
from typing import Optional

from src.api.models import IngredientRaw, MealType, RecipeRaw

logger = logging.getLogger(__name__)

# Default path to seed recipes
DEFAULT_RECIPES_PATH = Path(__file__).parent.parent.parent.parent / "data" / "recipes_seed.json"


class LocalRecipeStore:
    """Local store for curated recipes."""

    def __init__(self, recipes_path: Path = DEFAULT_RECIPES_PATH):
        self.recipes_path = recipes_path
        self._recipes: dict[str, RecipeRaw] = {}
        self._loaded = False

    def _load_recipes(self):
        """Load recipes from JSON file."""
        if self._loaded:
            return

        if not self.recipes_path.exists():
            logger.warning(f"Recipes file not found: {self.recipes_path}")
            self._loaded = True
            return

        try:
            with open(self.recipes_path, "r") as f:
                data = json.load(f)

            for recipe_data in data.get("recipes", []):
                recipe = RecipeRaw(
                    source="local",
                    source_id=recipe_data.get("id", ""),
                    name=recipe_data.get("name", ""),
                    instructions=recipe_data.get("instructions", ""),
                    ingredients=[
                        IngredientRaw(name=ing["name"], measure=ing.get("measure", ""))
                        for ing in recipe_data.get("ingredients", [])
                    ],
                    tags=recipe_data.get("tags", []),
                    image_url=recipe_data.get("image_url"),
                    category=recipe_data.get("category"),
                    area=recipe_data.get("area"),
                )
                self._recipes[f"local:{recipe.source_id}"] = recipe

            logger.info(f"Loaded {len(self._recipes)} recipes from local store")
            self._loaded = True

        except Exception as e:
            logger.error(f"Error loading recipes: {e}")
            self._loaded = True

    def get_all(self) -> list[RecipeRaw]:
        """Get all local recipes."""
        self._load_recipes()
        return list(self._recipes.values())

    def get_by_id(self, recipe_id: str) -> Optional[RecipeRaw]:
        """Get a recipe by ID."""
        self._load_recipes()
        # Handle both "local:id" and just "id" formats
        if not recipe_id.startswith("local:"):
            recipe_id = f"local:{recipe_id}"
        return self._recipes.get(recipe_id)

    def search(self, query: str) -> list[RecipeRaw]:
        """Search recipes by name or ingredients."""
        self._load_recipes()
        query_lower = query.lower()
        results = []

        for recipe in self._recipes.values():
            # Check name
            if query_lower in recipe.name.lower():
                results.append(recipe)
                continue

            # Check ingredients
            for ing in recipe.ingredients:
                if query_lower in ing.name.lower():
                    results.append(recipe)
                    break

            # Check tags
            for tag in recipe.tags:
                if query_lower in tag.lower():
                    results.append(recipe)
                    break

        return results

    def filter_by_tags(self, tags: list[str]) -> list[RecipeRaw]:
        """Filter recipes by tags."""
        self._load_recipes()
        tags_lower = [t.lower() for t in tags]
        results = []

        for recipe in self._recipes.values():
            recipe_tags = [t.lower() for t in recipe.tags]
            if any(tag in recipe_tags for tag in tags_lower):
                results.append(recipe)

        return results

    def filter_by_meal_type(self, meal_type: MealType) -> list[RecipeRaw]:
        """Filter recipes suitable for a specific meal type."""
        self._load_recipes()
        meal_type_str = meal_type.value.lower()
        results = []

        for recipe in self._recipes.values():
            recipe_tags = [t.lower() for t in recipe.tags]
            category = (recipe.category or "").lower()

            # Check if meal type is in tags or category
            if meal_type_str in recipe_tags or meal_type_str in category:
                results.append(recipe)
            # Also check for common mappings
            elif meal_type == MealType.BREAKFAST and any(
                t in recipe_tags for t in ["breakfast", "morning", "brunch"]
            ):
                results.append(recipe)
            elif meal_type == MealType.DINNER and any(
                t in recipe_tags for t in ["dinner", "main", "entree"]
            ):
                results.append(recipe)
            elif meal_type == MealType.LUNCH and any(
                t in recipe_tags for t in ["lunch", "salad", "sandwich", "light"]
            ):
                results.append(recipe)
            elif meal_type == MealType.SNACK and any(
                t in recipe_tags for t in ["snack", "appetizer", "side"]
            ):
                results.append(recipe)

        return results

    def filter_by_cuisine(self, cuisine: str) -> list[RecipeRaw]:
        """Filter recipes by cuisine/area."""
        self._load_recipes()
        cuisine_lower = cuisine.lower()
        results = []

        for recipe in self._recipes.values():
            area = (recipe.area or "").lower()
            if cuisine_lower in area:
                results.append(recipe)
                continue

            # Check tags too
            for tag in recipe.tags:
                if cuisine_lower in tag.lower():
                    results.append(recipe)
                    break

        return results

    def filter_excluding_ingredients(self, exclude: list[str]) -> list[RecipeRaw]:
        """Filter out recipes containing specific ingredients (for allergens/dislikes)."""
        self._load_recipes()
        exclude_lower = [e.lower() for e in exclude]
        results = []

        for recipe in self._recipes.values():
            has_excluded = False
            for ing in recipe.ingredients:
                ing_name = ing.name.lower()
                if any(excl in ing_name for excl in exclude_lower):
                    has_excluded = True
                    break
            if not has_excluded:
                results.append(recipe)

        return results


# Global instance
_store: Optional[LocalRecipeStore] = None


def get_local_store() -> LocalRecipeStore:
    """Get the global local recipe store instance."""
    global _store
    if _store is None:
        _store = LocalRecipeStore()
    return _store


# Convenience functions
def get_all_local_recipes() -> list[RecipeRaw]:
    """Get all local recipes."""
    return get_local_store().get_all()


def get_local_recipe_by_id(recipe_id: str) -> Optional[RecipeRaw]:
    """Get a local recipe by ID."""
    return get_local_store().get_by_id(recipe_id)


def search_local_recipes(query: str) -> list[RecipeRaw]:
    """Search local recipes."""
    return get_local_store().search(query)


def get_local_recipes_for_meal(meal_type: MealType) -> list[RecipeRaw]:
    """Get local recipes suitable for a meal type."""
    return get_local_store().filter_by_meal_type(meal_type)

