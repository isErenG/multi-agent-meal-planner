"""
Open Food Facts API adapter for packaged food nutrition data.

API Documentation: https://openfoodfacts.github.io/openfoodfacts-server/api/
This serves as a fallback for items not found in USDA FDC.
"""

import logging
from typing import TYPE_CHECKING, Optional

import httpx
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

from src.agents.base import get_llm
from src.api.models import ConfidenceLevel, Macros, Micros, NutrientsPer100g
from src.storage.redis import get_redis_client
from src.tools.nutrition.cache import cache_nutrition, clear_nutrition_cache, get_cached_nutrition
from src.tools.nutrition.local_fooddata import lookup_local_nutrition
from src.tools.nutrition.usda_fdc import lookup_nutrition
from src.utils.config import get_settings

if TYPE_CHECKING:
    from src.storage.redis import RedisClient

logger = logging.getLogger(__name__)

OPENFOODFACTS_BASE_URL = "https://world.openfoodfacts.org"


class OpenFoodFactsClient:
    """Client for Open Food Facts API."""

    def __init__(
        self,
        base_url: str = OPENFOODFACTS_BASE_URL,
        timeout: float = 15.0,
    ):
        self.base_url = base_url
        self.timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self.timeout,
                headers={"User-Agent": "MealPlannerApp/1.0"},
            )
        return self._client

    async def close(self):
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None

    def _safe_float(self, value, default=0.0) -> float:
        """Safely convert value to float, handling malformed strings."""
        if value is None:
            return default
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            # Handle malformed concatenated strings like "0.0120.0120.012..."
            # Try to extract first valid number
            try:
                # Remove any non-numeric characters except decimal point and minus
                cleaned = ''.join(c for c in value if c.isdigit() or c in '.-')
                if cleaned:
                    # Take first number before any repeated pattern
                    parts = cleaned.split('.')
                    if len(parts) >= 2:
                        # Take first decimal number
                        first_num = f"{parts[0]}.{parts[1][:2]}"  # Take first 2 digits after decimal
                        return float(first_num)
                    return float(cleaned)
            except (ValueError, IndexError):
                pass
            # Fallback: try direct conversion
            try:
                return float(value)
            except ValueError:
                return default
        return default

    def _parse_product_nutrients(
        self, product_data: dict, query: str = ""
    ) -> Optional[NutrientsPer100g]:
        """Parse Open Food Facts product data into NutrientsPer100g."""
        nutriments = product_data.get("nutriments", {})

        if not nutriments:
            return None

        # Validate product name
        product_name = product_data.get("product_name", query)
        if not product_name or len(product_name) < 2:
            logger.debug(f"Invalid product name from OFF: {product_name}")
            return None

        # Extract macros (OFF uses *_100g suffix) with safe conversion
        try:
            macros = Macros(
                kcal=max(0, self._safe_float(nutriments.get("energy-kcal_100g"))),
                protein_g=max(0, self._safe_float(nutriments.get("proteins_100g"))),
                carbs_g=max(0, self._safe_float(nutriments.get("carbohydrates_100g"))),
                fat_g=max(0, self._safe_float(nutriments.get("fat_100g"))),
            )

            # Extract micros with safe conversion
            # Note: OFF provides sodium in g, we need mg
            sodium_g = self._safe_float(nutriments.get("sodium_100g"))
            sodium_mg = max(0, sodium_g * 1000) if sodium_g > 0 else 0

            micros = Micros(
                fiber_g=max(0, self._safe_float(nutriments.get("fiber_100g"))),
                sugar_g=max(0, self._safe_float(nutriments.get("sugars_100g"))),
                sodium_mg=sodium_mg,
                iron_mg=max(0, self._safe_float(nutriments.get("iron_100g")) * 1000),
                calcium_mg=max(0, self._safe_float(nutriments.get("calcium_100g")) * 1000),
                vitamin_c_mg=max(0, self._safe_float(nutriments.get("vitamin-c_100g")) * 1000),
                vitamin_a_iu=0,  # OFF doesn't typically have this
            )
        except Exception as e:
            logger.warning(f"Error parsing OFF nutrients for '{product_name}': {e}")
            return None

        # Determine confidence based on completeness
        completeness = product_data.get("completeness", 0)
        if completeness > 0.7:
            confidence = ConfidenceLevel.MEDIUM
        elif completeness > 0.4:
            confidence = ConfidenceLevel.LOW
        else:
            confidence = ConfidenceLevel.ESTIMATED

        return NutrientsPer100g(
            food_id=product_data.get("code", ""),
            food_name=product_data.get("product_name", query),
            macros=macros,
            micros=micros,
            source="openfoodfacts",
            confidence=confidence,
        )

    async def search_products(
        self,
        query: str,
        page_size: int = 10,
    ) -> list[dict]:
        """Search for products by query."""
        client = await self._get_client()

        try:
            response = await client.get(
                f"{self.base_url}/cgi/search.pl",
                params={
                    "search_terms": query,
                    "search_simple": 1,
                    "action": "process",
                    "json": 1,
                    "page_size": page_size,
                },
            )
            response.raise_for_status()
            data = response.json()
            return data.get("products", [])

        except httpx.HTTPError as e:
            logger.error(f"Open Food Facts search error: {e}")
            return []

    async def get_product_by_barcode(self, barcode: str) -> Optional[dict]:
        """Get product details by barcode."""
        client = await self._get_client()

        try:
            response = await client.get(
                f"{self.base_url}/api/v0/product/{barcode}.json"
            )
            response.raise_for_status()
            data = response.json()

            if data.get("status") == 1:
                return data.get("product")
            return None

        except httpx.HTTPError as e:
            logger.error(f"Open Food Facts get product error: {e}")
            return None

    async def get_nutrients(self, query: str) -> Optional[NutrientsPer100g]:
        """Search for a product and return its nutrients per 100g."""
        products = await self.search_products(query, page_size=5)

        if not products:
            logger.debug(f"No Open Food Facts results for: {query}")
            return None

        # Find the best match with complete nutrient data
        for product in products:
            result = self._parse_product_nutrients(product, query)
            if result and result.macros.kcal > 0:
                return result

        return None


# Global client instance
_off_client: Optional[OpenFoodFactsClient] = None
_off_cache: dict[str, Optional[NutrientsPer100g]] = {}


def get_off_client() -> OpenFoodFactsClient:
    """Get the global Open Food Facts client instance."""
    global _off_client
    if _off_client is None:
        _off_client = OpenFoodFactsClient()
    return _off_client


async def lookup_nutrition_off(query: str) -> Optional[NutrientsPer100g]:
    """
    Look up nutrition data from Open Food Facts.

    Results are cached to minimize API calls.
    """
    # Check cache first
    cache_key = query.lower().strip()
    if cache_key in _off_cache:
        logger.debug(f"OFF cache hit for: {query}")
        return _off_cache[cache_key]

    # Query Open Food Facts
    client = get_off_client()
    result = await client.get_nutrients(query)

    _off_cache[cache_key] = result
    return result


async def lookup_nutrition_with_fallback(query: str) -> Optional[NutrientsPer100g]:
    """
    Look up nutrition data with multi-tier fallback:
    
    1. Redis cache (fastest, persisted across restarts)
    2. Local FoodData database (fuzzy search, offline)
    3. USDA FDC API (online, rate limited)
    4. Open Food Facts API (online)
    5. LLM estimation (as last resort)
    
    Results from APIs and LLM are cached in Redis for future lookups.
    
    Returns nutrition data per 100g.
    """
    # Get global Redis client singleton (reuses same connection)
    redis_client = get_redis_client()
    
    cache_key = query.lower().strip()
    
    # 0. Check in-memory cache (fastest)
    if cache_key in _nutrition_cache:
        logger.debug(f"Memory cache hit for: {query}")
        return _nutrition_cache[cache_key]
    
    # 1. Check Redis cache (persistent, fast)
    result = get_cached_nutrition(query, redis_client=redis_client)
    if result:
        logger.info(f"Redis cache hit for '{query}': {result.food_name}")
        _nutrition_cache[cache_key] = result  # Also store in memory
        return result
    
    # 2. Try local FoodData database (fast, offline)
    result = lookup_local_nutrition(query, threshold=0.4)
    if result:
        logger.info(f"Local FoodData match for '{query}': {result.food_name}")
        _nutrition_cache[cache_key] = result
        # Don't cache local DB results in Redis (they're already local)
        return result
    
    # 3. Try USDA FDC API (skip if using DEMO_KEY to avoid rate limits)
    settings = get_settings()
    
    if settings.usda_fdc_api_key and settings.usda_fdc_api_key != "DEMO_KEY":
        logger.debug(f"No local match, trying USDA API for: {query}")
        try:
            result = await lookup_nutrition(query)
            if result:
                logger.info(f"USDA API match for '{query}': {result.food_name}")
                _nutrition_cache[cache_key] = result
                cache_nutrition(query, result, redis_client)  # Cache in Redis
                return result
        except Exception as e:
            logger.warning(f"USDA API error for '{query}': {e}")
    else:
        logger.debug(f"Skipping USDA API (using DEMO_KEY with rate limits) for: {query}")
    
    # 4. Try Open Food Facts API
    logger.debug(f"No USDA match, trying Open Food Facts for: {query}")
    try:
        result = await lookup_nutrition_off(query)
        if result:
            logger.info(f"Open Food Facts match for '{query}': {result.food_name}")
            _nutrition_cache[cache_key] = result
            cache_nutrition(query, result, redis_client=redis_client)  # Cache in Redis
            return result
    except Exception as e:
        logger.warning(f"Open Food Facts error for '{query}': {e}")
    
    # 5. LLM estimation as last resort
    logger.info(f"No database match found, using LLM estimation for: {query}")
    result = await estimate_nutrition_with_llm(query)
    if result:
        _nutrition_cache[cache_key] = result
        cache_nutrition(query, result, redis_client=redis_client)  # Cache LLM estimates too
    
    return result


async def estimate_nutrition_with_llm(food_name: str) -> Optional[NutrientsPer100g]:
    """
    Use LLM to estimate nutrition when no database match is found.
    
    This is a last resort - the LLM makes an educated guess based on
    its knowledge of common foods.
    """
    try:
        class NutritionEstimate(BaseModel):
            """LLM's nutrition estimate."""
            calories: float = Field(description="Estimated calories per 100g")
            protein_g: float = Field(description="Estimated protein in grams per 100g")
            carbs_g: float = Field(description="Estimated carbohydrates in grams per 100g")
            fat_g: float = Field(description="Estimated fat in grams per 100g")
            fiber_g: float = Field(description="Estimated fiber in grams per 100g")
            confidence_note: str = Field(description="Note about estimation confidence")
        
        llm = get_llm(temperature=0.1)  # Low temperature for consistency
        llm_structured = llm.with_structured_output(NutritionEstimate)
        
        prompt = f"""Estimate the nutritional content per 100g for: "{food_name}"

Based on your knowledge of common foods, provide your best estimate.
If this is a prepared dish, estimate based on typical ingredients.
If uncertain, provide a reasonable middle-ground estimate.

Be realistic - most foods have 50-500 calories per 100g.
Proteins and carbs have ~4 cal/g, fat has ~9 cal/g."""

        estimate = await llm_structured.ainvoke([HumanMessage(content=prompt)])
        
        logger.info(f"LLM estimated nutrition for '{food_name}': {estimate.calories} kcal")
        
        return NutrientsPer100g(
            food_id=f"llm_estimate:{food_name.lower().replace(' ', '_')}",
            food_name=f"{food_name} (estimated)",
            macros=Macros(
                kcal=estimate.calories,
                protein_g=estimate.protein_g,
                carbs_g=estimate.carbs_g,
                fat_g=estimate.fat_g,
            ),
            micros=Micros(
                fiber_g=estimate.fiber_g,
                sugar_g=0,  # LLM doesn't estimate sugar
                sodium_mg=0,
                iron_mg=0,
                calcium_mg=0,
                vitamin_c_mg=0,
                vitamin_a_iu=0,
            ),
            source="llm_estimate",
            confidence=ConfidenceLevel.ESTIMATED,
        )
        
    except Exception as e:
        logger.error(f"LLM nutrition estimation failed for '{food_name}': {e}")
        return None


# Combined nutrition cache
_nutrition_cache: dict[str, NutrientsPer100g] = {}


def clear_off_cache():
    """Clear the Open Food Facts cache."""
    global _off_cache
    _off_cache = {}


def clear_all_nutrition_cache(redis_client: "RedisClient"):
    """
    Clear all nutrition caches (in-memory and Redis).
    
    Args:
        redis_client: RedisClient instance (required)
    """
    global _off_cache, _nutrition_cache
    _off_cache = {}
    _nutrition_cache = {}
    
    # Also clear Redis cache
    clear_nutrition_cache(redis_client)


def get_nutrition_cache_stats() -> dict:
    """Get cache statistics."""
    return {
        "combined_cache_size": len(_nutrition_cache),
        "off_cache_size": len(_off_cache),
        "sample_keys": list(_nutrition_cache.keys())[:5],
    }

