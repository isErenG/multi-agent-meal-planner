"""Recipe data sources."""

from src.tools.recipes.themealdb import (
    TheMealDBClient,
    search_recipes,
    get_recipe_by_id,
    get_recipes_by_cuisine,
)
from src.tools.recipes.local_store import (
    LocalRecipeStore,
    get_local_store,
    get_all_local_recipes,
    search_local_recipes,
)
from src.tools.recipes.modification import (
    modify_recipe_with_substitutions,
)

__all__ = [
    "TheMealDBClient",
    "search_recipes",
    "get_recipe_by_id",
    "get_recipes_by_cuisine",
    "LocalRecipeStore",
    "get_local_store",
    "get_all_local_recipes",
    "search_local_recipes",
    "modify_recipe_with_substitutions",
]

