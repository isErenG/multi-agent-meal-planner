"""Nutrition data sources.

Lookup order:
1. Redis cache (fastest, persistent)
2. Local FoodData database (fuzzy search, offline)
3. USDA FDC API (online, rate limited)
4. Open Food Facts API (online)
5. LLM estimation (last resort)

Results from external sources are cached in Redis for fast future lookups.
"""

from src.tools.nutrition.cache import (
    get_cached_nutrition,
    cache_nutrition,
    clear_nutrition_cache as clear_redis_cache,
    get_cache_stats,
    is_cache_available,
)
from src.tools.nutrition.local_fooddata import (
    LocalFoodDatabase,
    get_local_food_db,
    lookup_local_nutrition,
    search_local_foods,
)
from src.tools.nutrition.usda_fdc import (
    USDAFDCClient,
    lookup_nutrition,
    lookup_nutrition_batch,
)
from src.tools.nutrition.openfoodfacts import (
    OpenFoodFactsClient,
    lookup_nutrition_off,
    lookup_nutrition_with_fallback,
    estimate_nutrition_with_llm,
    clear_all_nutrition_cache,
)

__all__ = [
    # Redis cache (fastest)
    "get_cached_nutrition",
    "cache_nutrition",
    "clear_redis_cache",
    "get_cache_stats",
    "is_cache_available",
    # Local database
    "LocalFoodDatabase",
    "get_local_food_db",
    "lookup_local_nutrition",
    "search_local_foods",
    # USDA API
    "USDAFDCClient",
    "lookup_nutrition",
    "lookup_nutrition_batch",
    # Open Food Facts API
    "OpenFoodFactsClient",
    "lookup_nutrition_off",
    # Main lookup function (tries all sources)
    "lookup_nutrition_with_fallback",
    # LLM fallback
    "estimate_nutrition_with_llm",
    # Cache management
    "clear_all_nutrition_cache",
]

