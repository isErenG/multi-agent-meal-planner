"""
TheMealDB API adapter for fetching recipe data.

API Documentation: https://www.themealdb.com/api.php
Free API key: "1" for testing
"""

import logging
from typing import Optional

import httpx

from src.api.models import IngredientRaw, RecipeRaw

logger = logging.getLogger(__name__)

THEMEALDB_BASE_URL = "https://www.themealdb.com/api/json/v1/1"


class TheMealDBClient:
    """Client for TheMealDB API."""

    def __init__(self, base_url: str = THEMEALDB_BASE_URL, timeout: float = 10.0):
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

    def _parse_meal(self, meal_data: dict) -> RecipeRaw:
        """Parse TheMealDB meal JSON into RecipeRaw."""
        ingredients = []

        # TheMealDB uses strIngredient1-20 and strMeasure1-20
        for i in range(1, 21):
            ingredient = meal_data.get(f"strIngredient{i}", "")
            measure = meal_data.get(f"strMeasure{i}", "")

            if ingredient and ingredient.strip():
                ingredients.append(
                    IngredientRaw(
                        name=ingredient.strip(), measure=(measure or "").strip()
                    )
                )

        # Parse tags
        tags_str = meal_data.get("strTags", "") or ""
        tags = [t.strip().lower() for t in tags_str.split(",") if t.strip()]

        # Determine meal type from category
        category = meal_data.get("strCategory", "")
        if category:
            tags.append(category.lower())

        return RecipeRaw(
            source="themealdb",
            source_id=meal_data.get("idMeal", ""),
            name=meal_data.get("strMeal", "Unknown"),
            instructions=meal_data.get("strInstructions", ""),
            ingredients=ingredients,
            tags=tags,
            image_url=meal_data.get("strMealThumb"),
            category=category,
            area=meal_data.get("strArea"),
        )

    async def search_by_name(self, query: str) -> list[RecipeRaw]:
        """Search meals by name."""
        client = await self._get_client()
        try:
            response = await client.get(
                f"{self.base_url}/search.php", params={"s": query}
            )
            response.raise_for_status()
            data = response.json()

            meals = data.get("meals") or []
            return [self._parse_meal(m) for m in meals]

        except httpx.HTTPError as e:
            logger.error(f"TheMealDB search error: {e}")
            return []

    async def search_by_first_letter(self, letter: str) -> list[RecipeRaw]:
        """Search meals by first letter."""
        client = await self._get_client()
        try:
            response = await client.get(
                f"{self.base_url}/search.php", params={"f": letter[0].lower()}
            )
            response.raise_for_status()
            data = response.json()

            meals = data.get("meals") or []
            return [self._parse_meal(m) for m in meals]

        except httpx.HTTPError as e:
            logger.error(f"TheMealDB search error: {e}")
            return []

    async def get_by_id(self, meal_id: str) -> Optional[RecipeRaw]:
        """Get a specific meal by ID."""
        client = await self._get_client()
        try:
            response = await client.get(
                f"{self.base_url}/lookup.php", params={"i": meal_id}
            )
            response.raise_for_status()
            data = response.json()

            meals = data.get("meals") or []
            if meals:
                return self._parse_meal(meals[0])
            return None

        except httpx.HTTPError as e:
            logger.error(f"TheMealDB lookup error: {e}")
            return None

    async def get_random(self) -> Optional[RecipeRaw]:
        """Get a random meal."""
        client = await self._get_client()
        try:
            response = await client.get(f"{self.base_url}/random.php")
            response.raise_for_status()
            data = response.json()

            meals = data.get("meals") or []
            if meals:
                return self._parse_meal(meals[0])
            return None

        except httpx.HTTPError as e:
            logger.error(f"TheMealDB random error: {e}")
            return None

    async def filter_by_category(self, category: str) -> list[dict]:
        """Filter meals by category (returns minimal data)."""
        client = await self._get_client()
        try:
            response = await client.get(
                f"{self.base_url}/filter.php", params={"c": category}
            )
            response.raise_for_status()
            data = response.json()

            return data.get("meals") or []

        except httpx.HTTPError as e:
            logger.error(f"TheMealDB filter error: {e}")
            return []

    async def filter_by_area(self, area: str) -> list[dict]:
        """Filter meals by area/cuisine (returns minimal data)."""
        client = await self._get_client()
        try:
            response = await client.get(
                f"{self.base_url}/filter.php", params={"a": area}
            )
            response.raise_for_status()
            data = response.json()

            return data.get("meals") or []

        except httpx.HTTPError as e:
            logger.error(f"TheMealDB filter error: {e}")
            return []

    async def filter_by_ingredient(self, ingredient: str) -> list[dict]:
        """Filter meals by main ingredient (returns minimal data)."""
        client = await self._get_client()
        try:
            response = await client.get(
                f"{self.base_url}/filter.php", params={"i": ingredient}
            )
            response.raise_for_status()
            data = response.json()

            return data.get("meals") or []

        except httpx.HTTPError as e:
            logger.error(f"TheMealDB filter error: {e}")
            return []

    async def list_categories(self) -> list[str]:
        """List all available categories."""
        client = await self._get_client()
        try:
            response = await client.get(f"{self.base_url}/list.php", params={"c": "list"})
            response.raise_for_status()
            data = response.json()

            meals = data.get("meals") or []
            return [m.get("strCategory", "") for m in meals if m.get("strCategory")]

        except httpx.HTTPError as e:
            logger.error(f"TheMealDB list categories error: {e}")
            return []

    async def list_areas(self) -> list[str]:
        """List all available areas/cuisines."""
        client = await self._get_client()
        try:
            response = await client.get(f"{self.base_url}/list.php", params={"a": "list"})
            response.raise_for_status()
            data = response.json()

            meals = data.get("meals") or []
            return [m.get("strArea", "") for m in meals if m.get("strArea")]

        except httpx.HTTPError as e:
            logger.error(f"TheMealDB list areas error: {e}")
            return []


# Convenience functions for use as tools
async def search_recipes(query: str, max_results: int = 10) -> list[RecipeRaw]:
    """Search for recipes by name."""
    client = TheMealDBClient()
    try:
        results = await client.search_by_name(query)
        return results[:max_results]
    finally:
        await client.close()


async def get_recipe_by_id(recipe_id: str) -> Optional[RecipeRaw]:
    """Get a recipe by its TheMealDB ID."""
    client = TheMealDBClient()
    try:
        return await client.get_by_id(recipe_id)
    finally:
        await client.close()


async def get_recipes_by_cuisine(cuisine: str, max_results: int = 20) -> list[RecipeRaw]:
    """Get recipes for a specific cuisine."""
    client = TheMealDBClient()
    try:
        # First get the list of meal IDs
        meal_refs = await client.filter_by_area(cuisine)

        # Then fetch full details for each
        recipes = []
        for ref in meal_refs[:max_results]:
            meal_id = ref.get("idMeal")
            if meal_id:
                recipe = await client.get_by_id(meal_id)
                if recipe:
                    recipes.append(recipe)

        return recipes
    finally:
        await client.close()


async def get_recipes_by_category(
    category: str, max_results: int = 20
) -> list[RecipeRaw]:
    """Get recipes for a specific category (e.g., 'Breakfast', 'Chicken')."""
    client = TheMealDBClient()
    try:
        meal_refs = await client.filter_by_category(category)

        recipes = []
        for ref in meal_refs[:max_results]:
            meal_id = ref.get("idMeal")
            if meal_id:
                recipe = await client.get_by_id(meal_id)
                if recipe:
                    recipes.append(recipe)

        return recipes
    finally:
        await client.close()

