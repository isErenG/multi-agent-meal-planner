"""
USDA FoodData Central API adapter for nutrition data.

API Documentation: https://fdc.nal.usda.gov/api-guide
API Key Signup: https://fdc.nal.usda.gov/api-key-signup
"""

import logging
import os
from typing import Optional

import httpx

from src.api.models import ConfidenceLevel, Macros, Micros, NutrientsPer100g

logger = logging.getLogger(__name__)

USDA_FDC_BASE_URL = "https://api.nal.usda.gov/fdc/v1"

# Common nutrient IDs in USDA FDC
NUTRIENT_IDS = {
    "energy": 1008,  # kcal
    "protein": 1003,
    "carbs": 1005,
    "fat": 1004,
    "fiber": 1079,
    "sugar": 2000,
    "sodium": 1093,
    "iron": 1089,
    "calcium": 1087,
    "vitamin_c": 1162,
    "vitamin_a": 1106,  # IU
}


class USDAFDCClient:
    """Client for USDA FoodData Central API."""

    def __init__(
            self,
            api_key: Optional[str] = None,
            base_url: str = USDA_FDC_BASE_URL,
            timeout: float = 15.0,
    ):
        self.api_key = api_key or os.getenv("USDA_API_KEY")
        self.base_url = base_url
        self.timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.timeout)
        return self._client

    async def close(self):
        """Close the HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None

    def _extract_nutrient(
            self, nutrients: list[dict], nutrient_id: int
    ) -> Optional[float]:
        """Extract a specific nutrient value from the nutrients list."""
        for nutrient in nutrients:
            if nutrient.get("nutrientId") == nutrient_id:
                nutrient = nutrient.get("value", 0.0)
                if nutrient < 0:
                    return abs(nutrient)
                return nutrient
        return None

    def _parse_food_nutrients(
            self, food_data: dict, query: str = ""
    ) -> NutrientsPer100g:
        """Parse USDA food data into NutrientsPer100g."""
        nutrients = food_data.get("foodNutrients", [])

        # Extract macros
        macros = Macros(
            kcal=self._extract_nutrient(nutrients, NUTRIENT_IDS["energy"]) or 0,
            protein_g=self._extract_nutrient(nutrients, NUTRIENT_IDS["protein"]) or 0,
            carbs_g=self._extract_nutrient(nutrients, NUTRIENT_IDS["carbs"]) or 0,
            fat_g=self._extract_nutrient(nutrients, NUTRIENT_IDS["fat"]) or 0,
        )

        # Extract micros
        micros = Micros(
            fiber_g=self._extract_nutrient(nutrients, NUTRIENT_IDS["fiber"]) or 0,
            sugar_g=self._extract_nutrient(nutrients, NUTRIENT_IDS["sugar"]) or 0,
            sodium_mg=self._extract_nutrient(nutrients, NUTRIENT_IDS["sodium"]) or 0,
            iron_mg=self._extract_nutrient(nutrients, NUTRIENT_IDS["iron"]) or 0,
            calcium_mg=self._extract_nutrient(nutrients, NUTRIENT_IDS["calcium"]) or 0,
            vitamin_c_mg=self._extract_nutrient(nutrients, NUTRIENT_IDS["vitamin_c"])
                         or 0,
            vitamin_a_iu=self._extract_nutrient(nutrients, NUTRIENT_IDS["vitamin_a"])
                         or 0,
        )

        # Determine confidence based on data type
        data_type = food_data.get("dataType", "")
        if data_type in ["SR Legacy", "Survey (FNDDS)"]:
            confidence = ConfidenceLevel.HIGH
        elif data_type == "Foundation":
            confidence = ConfidenceLevel.HIGH
        elif data_type == "Branded":
            confidence = ConfidenceLevel.MEDIUM
        else:
            confidence = ConfidenceLevel.LOW

        return NutrientsPer100g(
            food_id=str(food_data.get("fdcId", "")),
            food_name=food_data.get("description", query),
            macros=macros,
            micros=micros,
            source="usda",
            confidence=confidence,
        )

    async def search_foods(
            self,
            query: str,
            data_types: Optional[list[str]] = None,
            page_size: int = 10,
    ) -> list[dict]:
        """Search for foods by query."""
        client = await self._get_client()

        # Default to SR Legacy and Foundation for best quality data
        if data_types is None:
            data_types = ["SR Legacy", "Foundation", "Survey (FNDDS)"]

        try:
            response = await client.post(
                f"{self.base_url}/foods/search",
                params={"api_key": self.api_key},
                json={
                    "query": query,
                    "dataType": data_types,
                    "pageSize": page_size,
                    "sortBy": "dataType.keyword",
                    "sortOrder": "asc",
                },
            )
            response.raise_for_status()
            data = response.json()
            return data.get("foods", [])

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 429:
                # Rate limited - DEMO_KEY has strict limits
                if self.api_key == "DEMO_KEY":
                    logger.debug(f"USDA FDC rate limited (DEMO_KEY). Skipping API call for: {query}")
                else:
                    logger.warning(f"USDA FDC rate limited. Consider upgrading API key.")
            else:
                logger.error(f"USDA FDC search error: {e}")
            return []
        except httpx.HTTPError as e:
            logger.error(f"USDA FDC search error: {e}")
            return []

    async def get_food(self, fdc_id: str) -> Optional[dict]:
        """Get food details by FDC ID."""
        client = await self._get_client()

        try:
            response = await client.get(
                f"{self.base_url}/food/{fdc_id}",
                params={"api_key": self.api_key},
            )
            response.raise_for_status()
            return response.json()

        except httpx.HTTPError as e:
            logger.error(f"USDA FDC get food error: {e}")
            return None

    async def get_nutrients(self, query: str) -> Optional[NutrientsPer100g]:
        """Search for a food and return its nutrients per 100g."""
        foods = await self.search_foods(query, page_size=5)

        if not foods:
            logger.warning(f"No USDA results for: {query}")
            return None

        # Return the first (best) match
        best_match = foods[0]
        return self._parse_food_nutrients(best_match, query)

    async def get_nutrients_by_id(self, fdc_id: str) -> Optional[NutrientsPer100g]:
        """Get nutrients for a specific food by FDC ID."""
        food_data = await self.get_food(fdc_id)

        if not food_data:
            return None

        return self._parse_food_nutrients(food_data)


# Global client instance with caching
_client: Optional[USDAFDCClient] = None
_cache: dict[str, NutrientsPer100g] = {}


def get_usda_client() -> USDAFDCClient:
    """Get the global USDA client instance."""
    global _client
    if _client is None:
        _client = USDAFDCClient()
    return _client


async def lookup_nutrition(query: str) -> Optional[NutrientsPer100g]:
    """
    Look up nutrition data for an ingredient.

    Results are cached to minimize API calls.
    """
    # Check cache first
    cache_key = query.lower().strip()
    if cache_key in _cache:
        logger.debug(f"Cache hit for nutrition: {query}")
        return _cache[cache_key]

    # Query USDA
    client = get_usda_client()
    result = await client.get_nutrients(query)

    if result:
        _cache[cache_key] = result
        logger.debug(f"Cached nutrition for: {query}")

    return result


async def lookup_nutrition_batch(
        queries: list[str],
) -> dict[str, Optional[NutrientsPer100g]]:
    """Look up nutrition data for multiple ingredients."""
    results = {}
    for query in queries:
        results[query] = await lookup_nutrition(query)
    return results


def clear_nutrition_cache():
    """Clear the nutrition cache."""
    global _cache
    _cache = {}


def get_cache_stats() -> dict:
    """Get cache statistics."""
    return {
        "size": len(_cache),
        "keys": list(_cache.keys())[:10],  # First 10 keys
    }
