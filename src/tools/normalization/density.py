"""
Density data for converting volumes to weights.

Different ingredients have different densities, so "1 cup" of flour
weighs differently than "1 cup" of sugar.
"""

import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_DENSITIES_PATH = (
    Path(__file__).parent.parent.parent.parent / "data" / "densities.json"
)

# Built-in density table (grams per ml)
# Values are approximate and based on common cooking measurements
DENSITY_TABLE = {
    # Flours and powders
    "ing:all_purpose_flour": 0.53,  # 1 cup = 125g
    "ing:bread_flour": 0.53,
    "ing:whole_wheat_flour": 0.51,
    "ing:almond_flour": 0.42,
    "ing:coconut_flour": 0.50,
    "ing:cocoa_powder": 0.42,
    "ing:powdered_sugar": 0.50,
    "ing:cornstarch": 0.54,
    "ing:baking_powder": 0.92,
    "ing:baking_soda": 0.92,
    # Sugars
    "ing:granulated_sugar": 0.85,  # 1 cup = 200g
    "ing:brown_sugar": 0.83,
    "ing:honey": 1.42,
    "ing:maple_syrup": 1.32,
    "ing:molasses": 1.42,
    # Fats and oils
    "ing:butter": 0.96,  # 1 cup = 227g
    "ing:olive_oil": 0.92,
    "ing:vegetable_oil": 0.92,
    "ing:coconut_oil": 0.92,
    # Dairy
    "ing:milk": 1.03,
    "ing:heavy_cream": 1.01,
    "ing:sour_cream": 1.02,
    "ing:greek_yogurt": 1.05,
    "ing:cream_cheese": 1.02,
    # Grains
    "ing:rice_white": 0.79,  # uncooked
    "ing:rice_brown": 0.79,
    "ing:oats": 0.38,  # rolled oats
    "ing:quinoa": 0.71,
    # Liquids
    "ing:water": 1.0,
    "ing:soy_sauce": 1.12,
    "ing:vinegar": 1.01,
    "ing:lemon_juice": 1.03,
    "ing:tomato_sauce": 1.05,
    "ing:broth": 1.0,
    "ing:stock": 1.0,
    # Nuts and seeds
    "ing:peanut_butter": 1.09,
    "ing:almonds": 0.53,
    "ing:walnuts": 0.42,
    "ing:peanuts": 0.58,
    "ing:sesame_seeds": 0.63,
    "ing:chia_seeds": 0.67,
    # Produce (chopped)
    "ing:onion": 0.63,
    "ing:garlic": 0.63,
    "ing:tomato": 0.67,
    "ing:bell_pepper": 0.54,
    "ing:carrot": 0.58,
    "ing:celery": 0.50,
    "ing:spinach": 0.13,
    "ing:lettuce": 0.21,
    "ing:broccoli": 0.38,
    # Proteins
    "ing:ground_beef": 0.96,
    "ing:ground_turkey": 0.92,
    "ing:shredded_chicken": 0.58,
    # Default
    "default": 1.0,
}


class DensityLookup:
    """Lookup density values for ingredients."""

    def __init__(self, densities_path: Path = DEFAULT_DENSITIES_PATH):
        self.densities_path = densities_path
        self._densities = DENSITY_TABLE.copy()
        self._loaded = False

    def _load_densities(self):
        """Load additional densities from JSON file."""
        if self._loaded:
            return

        if self.densities_path.exists():
            try:
                with open(self.densities_path, "r") as f:
                    data = json.load(f)

                for item in data.get("densities", []):
                    canonical_id = item.get("canonical_id", "")
                    density = item.get("g_per_ml", 1.0)
                    if canonical_id:
                        self._densities[canonical_id] = density

                logger.info(f"Loaded {len(data.get('densities', []))} densities from file")

            except Exception as e:
                logger.error(f"Error loading densities: {e}")

        self._loaded = True

    def get_density(self, canonical_id: str) -> float:
        """Get density (g/ml) for an ingredient."""
        self._load_densities()

        # Direct lookup
        if canonical_id in self._densities:
            return self._densities[canonical_id]

        # Try without 'ing:' prefix
        if canonical_id.startswith("ing:"):
            base_id = canonical_id[4:]
            if base_id in self._densities:
                return self._densities[base_id]

        # Default density (water-like)
        return self._densities.get("default", 1.0)

    def get_all_densities(self) -> dict[str, float]:
        """Get all density values."""
        self._load_densities()
        return self._densities.copy()


# Global instance
_density_lookup: Optional[DensityLookup] = None


def get_density_lookup() -> DensityLookup:
    """Get the global density lookup instance."""
    global _density_lookup
    if _density_lookup is None:
        _density_lookup = DensityLookup()
    return _density_lookup


def get_density(canonical_id: str) -> float:
    """Get density for an ingredient."""
    return get_density_lookup().get_density(canonical_id)


def volume_to_grams(canonical_id: str, volume_ml: float) -> float:
    """Convert volume in ml to grams using ingredient density."""
    density = get_density(canonical_id)
    return volume_ml * density

