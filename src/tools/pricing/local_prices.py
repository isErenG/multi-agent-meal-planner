"""
Local baseline price table for MVP pricing.

Provides stable, reproducible prices that don't depend on external APIs.
Prices are approximate USD per 100g.
"""

import json
import logging
from pathlib import Path
from typing import Optional

from src.api.models import ConfidenceLevel, PriceEstimate

logger = logging.getLogger(__name__)

DEFAULT_PRICES_PATH = (
    Path(__file__).parent.parent.parent.parent / "data" / "prices_baseline.json"
)


# Built-in baseline prices (USD per 100g)
BASELINE_PRICES = {
    # Proteins
    "ing:chicken_breast": 0.88,  # ~$4/lb
    "ing:chicken_thigh": 0.66,  # ~$3/lb
    "ing:ground_beef": 1.10,  # ~$5/lb
    "ing:ground_turkey": 0.99,  # ~$4.50/lb
    "ing:salmon": 2.20,  # ~$10/lb
    "ing:tuna": 1.76,  # canned
    "ing:shrimp": 2.64,  # ~$12/lb
    "ing:tofu": 0.44,  # ~$2/lb
    "ing:eggs": 0.40,  # ~$4/dozen, 50g each
    "ing:bacon": 1.54,  # ~$7/lb
    "ing:sausage": 0.88,  # ~$4/lb
    # Dairy
    "ing:milk": 0.13,  # ~$3.50/gallon
    "ing:butter": 0.77,  # ~$3.50/lb
    "ing:cheese_cheddar": 1.10,  # ~$5/lb
    "ing:cream_cheese": 0.88,
    "ing:greek_yogurt": 0.66,
    "ing:sour_cream": 0.44,
    "ing:heavy_cream": 0.55,
    # Grains
    "ing:rice_white": 0.22,  # ~$1/lb
    "ing:rice_brown": 0.33,
    "ing:pasta": 0.22,
    "ing:bread": 0.33,
    "ing:oats": 0.22,
    "ing:quinoa": 0.88,
    "ing:flour": 0.11,
    "ing:tortillas": 0.44,
    # Vegetables
    "ing:onion": 0.22,  # ~$1/lb
    "ing:garlic": 0.88,
    "ing:tomato": 0.44,  # ~$2/lb
    "ing:carrot": 0.22,
    "ing:celery": 0.33,
    "ing:broccoli": 0.44,
    "ing:spinach": 0.88,
    "ing:lettuce": 0.44,
    "ing:bell_pepper": 0.66,
    "ing:potato": 0.22,
    "ing:sweet_potato": 0.33,
    "ing:zucchini": 0.44,
    "ing:cucumber": 0.33,
    "ing:mushrooms": 0.88,
    "ing:corn": 0.33,
    "ing:green_beans": 0.44,
    # Fruits
    "ing:banana": 0.15,
    "ing:apple": 0.33,
    "ing:orange": 0.33,
    "ing:lemon": 0.44,
    "ing:lime": 0.55,
    "ing:berries": 1.10,
    "ing:avocado": 0.88,
    # Oils & Fats
    "ing:olive_oil": 0.88,
    "ing:vegetable_oil": 0.22,
    "ing:coconut_oil": 0.88,
    # Seasonings & Condiments
    "ing:salt": 0.02,
    "ing:black_pepper": 0.44,
    "ing:soy_sauce": 0.22,
    "ing:vinegar": 0.11,
    "ing:ketchup": 0.22,
    "ing:mustard": 0.22,
    "ing:mayonnaise": 0.33,
    "ing:hot_sauce": 0.44,
    # Canned goods
    "ing:canned_tomatoes": 0.22,
    "ing:tomato_sauce": 0.22,
    "ing:tomato_paste": 0.33,
    "ing:coconut_milk": 0.33,
    "ing:beans": 0.22,
    "ing:chickpeas": 0.22,
    # Nuts & Seeds
    "ing:peanuts": 0.66,
    "ing:almonds": 1.54,
    "ing:cashews": 1.76,
    "ing:walnuts": 1.54,
    "ing:peanut_butter": 0.55,
    # Baking
    "ing:sugar": 0.11,
    "ing:brown_sugar": 0.15,
    "ing:honey": 0.88,
    "ing:maple_syrup": 1.32,
    "ing:vanilla_extract": 4.40,
    "ing:baking_powder": 0.44,
    "ing:baking_soda": 0.22,
    "ing:cocoa_powder": 0.88,
    "ing:chocolate_chips": 0.88,
    # Default fallback
    "default": 0.50,
}


class LocalPriceProvider:
    """Local price lookup from baseline table."""

    def __init__(self, prices_path: Path = DEFAULT_PRICES_PATH):
        self.prices_path = prices_path
        self._prices = BASELINE_PRICES.copy()
        self._loaded = False

    def _load_prices(self):
        """Load additional prices from JSON file."""
        if self._loaded:
            return

        if self.prices_path.exists():
            try:
                with open(self.prices_path, "r") as f:
                    data = json.load(f)

                for item in data.get("prices", []):
                    canonical_id = item.get("canonical_id", "")
                    price = item.get("usd_per_100g", 0.5)
                    if canonical_id:
                        self._prices[canonical_id] = price

                logger.info(f"Loaded {len(data.get('prices', []))} prices from file")

            except Exception as e:
                logger.error(f"Error loading prices: {e}")

        self._loaded = True

    def get_price_per_100g(self, canonical_id: str) -> float:
        """Get price per 100g for an ingredient."""
        self._load_prices()

        # Direct lookup
        if canonical_id in self._prices:
            return self._prices[canonical_id]

        # Try without 'ing:' prefix
        if canonical_id.startswith("ing:"):
            base_id = canonical_id[4:]
            if base_id in self._prices:
                return self._prices[base_id]

        # Try partial match
        for key, price in self._prices.items():
            if key in canonical_id or canonical_id in key:
                return price

        # Default
        return self._prices.get("default", 0.50)

    def get_price_estimate(
        self, canonical_id: str, grams: float, region: Optional[str] = None
    ) -> PriceEstimate:
        """Get price estimate for a specific amount."""
        self._load_prices()

        price_per_100g = self.get_price_per_100g(canonical_id)
        total_price = (grams / 100) * price_per_100g

        # Determine confidence based on whether we had a direct match
        confidence = (
            ConfidenceLevel.MEDIUM
            if canonical_id in self._prices
            else ConfidenceLevel.ESTIMATED
        )

        return PriceEstimate(
            usd_per_100g=price_per_100g,
            usd_total=round(total_price, 2),
            confidence=confidence,
            source="local_baseline",
        )

    def get_all_prices(self) -> dict[str, float]:
        """Get all price values."""
        self._load_prices()
        return self._prices.copy()


# Global instance
_price_provider: Optional[LocalPriceProvider] = None


def get_price_provider() -> LocalPriceProvider:
    """Get the global price provider instance."""
    global _price_provider
    if _price_provider is None:
        _price_provider = LocalPriceProvider()
    return _price_provider


def get_unit_price(
    canonical_id: str, grams: float, region: Optional[str] = None
) -> PriceEstimate:
    """Get price estimate for an ingredient."""
    return get_price_provider().get_price_estimate(canonical_id, grams, region)


def calculate_recipe_cost(
    ingredients: list[dict], servings: int = 4
) -> dict:
    """
    Calculate cost for a recipe.

    Args:
        ingredients: List of dicts with 'canonical_id' and 'grams'
        servings: Number of servings

    Returns:
        Dict with total cost, per-serving cost, and ingredient breakdown
    """
    provider = get_price_provider()
    ingredient_costs = {}
    total_cost = 0.0

    for ing in ingredients:
        canonical_id = ing.get("canonical_id", "")
        grams = ing.get("grams", 0)

        estimate = provider.get_price_estimate(canonical_id, grams)
        ingredient_costs[canonical_id] = estimate.usd_total
        total_cost += estimate.usd_total

    return {
        "usd_total": round(total_cost, 2),
        "usd_per_serving": round(total_cost / servings, 2) if servings > 0 else 0,
        "ingredient_costs": ingredient_costs,
        "confidence": "medium",
    }

