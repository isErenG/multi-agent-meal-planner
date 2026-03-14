"""
Ingredient normalization and canonical ID mapping.

Maps ingredient names/synonyms to canonical IDs for consistent matching
across recipes, nutrition lookups, and pricing.
"""

import json
import logging
import re
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_SYNONYMS_PATH = (
    Path(__file__).parent.parent.parent.parent / "data" / "ingredient_synonyms.json"
)


class IngredientMapper:
    """Maps ingredient names to canonical IDs."""

    def __init__(self, synonyms_path: Path = DEFAULT_SYNONYMS_PATH):
        self.synonyms_path = synonyms_path
        self._canonical_to_display: dict[str, str] = {}
        self._synonym_to_canonical: dict[str, str] = {}
        self._canonical_to_category: dict[str, str] = {}
        self._canonical_to_allergens: dict[str, list[str]] = {}
        self._loaded = False

    def _load_synonyms(self):
        """Load synonym mappings from JSON file."""
        if self._loaded:
            return

        # Built-in base mappings
        self._init_base_mappings()

        # Load additional mappings from file if exists
        if self.synonyms_path.exists():
            try:
                with open(self.synonyms_path, "r") as f:
                    data = json.load(f)

                for item in data.get("ingredients", []):
                    canonical_id = item.get("canonical_id", "")
                    display_name = item.get("display_name", "")
                    synonyms = item.get("synonyms", [])
                    category = item.get("category", "other")
                    allergens = item.get("allergens", [])

                    if canonical_id:
                        self._canonical_to_display[canonical_id] = display_name
                        self._canonical_to_category[canonical_id] = category
                        self._canonical_to_allergens[canonical_id] = allergens

                        # Map all synonyms to canonical
                        for syn in synonyms + [display_name]:
                            syn_key = self._normalize_key(syn)
                            self._synonym_to_canonical[syn_key] = canonical_id

                logger.info(
                    f"Loaded {len(self._canonical_to_display)} ingredients from file"
                )

            except Exception as e:
                logger.error(f"Error loading synonyms: {e}")

        self._loaded = True

    def _init_base_mappings(self):
        """Initialize base ingredient mappings."""
        base_ingredients = [
            # Proteins
            {
                "id": "ing:chicken_breast",
                "name": "Chicken Breast",
                "synonyms": [
                    "chicken breasts",
                    "boneless chicken",
                    "chicken fillet",
                    "skinless chicken breast",
                ],
                "category": "protein",
                "allergens": [],
            },
            {
                "id": "ing:chicken_thigh",
                "name": "Chicken Thigh",
                "synonyms": ["chicken thighs", "bone-in chicken thigh"],
                "category": "protein",
                "allergens": [],
            },
            {
                "id": "ing:ground_beef",
                "name": "Ground Beef",
                "synonyms": ["minced beef", "beef mince", "hamburger meat"],
                "category": "protein",
                "allergens": [],
            },
            {
                "id": "ing:salmon",
                "name": "Salmon",
                "synonyms": ["salmon fillet", "fresh salmon", "atlantic salmon"],
                "category": "protein",
                "allergens": ["fish"],
            },
            {
                "id": "ing:eggs",
                "name": "Eggs",
                "synonyms": ["egg", "large eggs", "whole eggs"],
                "category": "protein",
                "allergens": ["egg"],
            },
            {
                "id": "ing:tofu",
                "name": "Tofu",
                "synonyms": ["firm tofu", "silken tofu", "bean curd"],
                "category": "protein",
                "allergens": ["soy"],
            },
            # Dairy
            {
                "id": "ing:milk",
                "name": "Milk",
                "synonyms": ["whole milk", "2% milk", "skim milk"],
                "category": "dairy",
                "allergens": ["dairy"],
            },
            {
                "id": "ing:butter",
                "name": "Butter",
                "synonyms": ["unsalted butter", "salted butter"],
                "category": "dairy",
                "allergens": ["dairy"],
            },
            {
                "id": "ing:cheese_cheddar",
                "name": "Cheddar Cheese",
                "synonyms": ["cheddar", "sharp cheddar", "mild cheddar"],
                "category": "dairy",
                "allergens": ["dairy"],
            },
            {
                "id": "ing:greek_yogurt",
                "name": "Greek Yogurt",
                "synonyms": ["plain greek yogurt", "yogurt", "natural yogurt"],
                "category": "dairy",
                "allergens": ["dairy"],
            },
            # Grains
            {
                "id": "ing:rice_white",
                "name": "White Rice",
                "synonyms": ["rice", "long grain rice", "jasmine rice", "basmati rice"],
                "category": "grains",
                "allergens": [],
            },
            {
                "id": "ing:rice_brown",
                "name": "Brown Rice",
                "synonyms": ["whole grain rice"],
                "category": "grains",
                "allergens": [],
            },
            {
                "id": "ing:pasta",
                "name": "Pasta",
                "synonyms": ["spaghetti", "penne", "fusilli", "macaroni"],
                "category": "grains",
                "allergens": ["gluten"],
            },
            {
                "id": "ing:bread",
                "name": "Bread",
                "synonyms": ["white bread", "whole wheat bread", "sliced bread"],
                "category": "grains",
                "allergens": ["gluten"],
            },
            {
                "id": "ing:oats",
                "name": "Oats",
                "synonyms": ["rolled oats", "oatmeal", "quick oats"],
                "category": "grains",
                "allergens": ["gluten"],
            },
            # Vegetables
            {
                "id": "ing:onion",
                "name": "Onion",
                "synonyms": ["onions", "yellow onion", "white onion"],
                "category": "vegetable",
                "allergens": [],
            },
            {
                "id": "ing:garlic",
                "name": "Garlic",
                "synonyms": ["garlic cloves", "fresh garlic", "minced garlic"],
                "category": "vegetable",
                "allergens": [],
            },
            {
                "id": "ing:tomato",
                "name": "Tomato",
                "synonyms": ["tomatoes", "fresh tomatoes", "roma tomatoes"],
                "category": "vegetable",
                "allergens": [],
            },
            {
                "id": "ing:carrot",
                "name": "Carrot",
                "synonyms": ["carrots"],
                "category": "vegetable",
                "allergens": [],
            },
            {
                "id": "ing:broccoli",
                "name": "Broccoli",
                "synonyms": ["broccoli florets"],
                "category": "vegetable",
                "allergens": [],
            },
            {
                "id": "ing:spinach",
                "name": "Spinach",
                "synonyms": ["fresh spinach", "baby spinach"],
                "category": "vegetable",
                "allergens": [],
            },
            {
                "id": "ing:bell_pepper",
                "name": "Bell Pepper",
                "synonyms": [
                    "bell peppers",
                    "red pepper",
                    "green pepper",
                    "capsicum",
                ],
                "category": "vegetable",
                "allergens": [],
            },
            # Fruits
            {
                "id": "ing:banana",
                "name": "Banana",
                "synonyms": ["bananas"],
                "category": "fruit",
                "allergens": [],
            },
            {
                "id": "ing:apple",
                "name": "Apple",
                "synonyms": ["apples", "green apple", "red apple"],
                "category": "fruit",
                "allergens": [],
            },
            {
                "id": "ing:lemon",
                "name": "Lemon",
                "synonyms": ["lemons", "lemon juice", "fresh lemon"],
                "category": "fruit",
                "allergens": [],
            },
            # Oils & Fats
            {
                "id": "ing:olive_oil",
                "name": "Olive Oil",
                "synonyms": ["extra virgin olive oil", "evoo"],
                "category": "oil",
                "allergens": [],
            },
            {
                "id": "ing:vegetable_oil",
                "name": "Vegetable Oil",
                "synonyms": ["cooking oil", "canola oil"],
                "category": "oil",
                "allergens": [],
            },
            # Seasonings
            {
                "id": "ing:salt",
                "name": "Salt",
                "synonyms": ["sea salt", "table salt", "kosher salt"],
                "category": "seasoning",
                "allergens": [],
            },
            {
                "id": "ing:black_pepper",
                "name": "Black Pepper",
                "synonyms": ["pepper", "ground pepper", "freshly ground pepper"],
                "category": "seasoning",
                "allergens": [],
            },
            {
                "id": "ing:soy_sauce",
                "name": "Soy Sauce",
                "synonyms": ["soya sauce", "light soy sauce", "dark soy sauce"],
                "category": "seasoning",
                "allergens": ["soy", "gluten"],
            },
            # Nuts (allergens)
            {
                "id": "ing:peanuts",
                "name": "Peanuts",
                "synonyms": ["peanut", "groundnuts"],
                "category": "nuts",
                "allergens": ["peanut"],
            },
            {
                "id": "ing:almonds",
                "name": "Almonds",
                "synonyms": ["almond", "sliced almonds"],
                "category": "nuts",
                "allergens": ["tree_nuts"],
            },
            {
                "id": "ing:cashews",
                "name": "Cashews",
                "synonyms": ["cashew nuts"],
                "category": "nuts",
                "allergens": ["tree_nuts"],
            },
        ]

        for item in base_ingredients:
            canonical_id = item["id"]
            display_name = item["name"]
            self._canonical_to_display[canonical_id] = display_name
            self._canonical_to_category[canonical_id] = item["category"]
            self._canonical_to_allergens[canonical_id] = item["allergens"]

            for syn in item["synonyms"] + [display_name]:
                syn_key = self._normalize_key(syn)
                self._synonym_to_canonical[syn_key] = canonical_id

    def _normalize_key(self, name: str) -> str:
        """Normalize ingredient name for lookup."""
        # Lowercase, remove extra spaces, remove common modifiers
        key = name.lower().strip()
        key = re.sub(r"\s+", " ", key)

        # Remove common prefixes/suffixes that don't affect identity
        remove_patterns = [
            r"^fresh\s+",
            r"^dried\s+",
            r"^frozen\s+",
            r"^canned\s+",
            r"^chopped\s+",
            r"^diced\s+",
            r"^sliced\s+",
            r"^minced\s+",
            r"\s*\(.*\)\s*$",  # Remove parenthetical notes
        ]

        for pattern in remove_patterns:
            key = re.sub(pattern, "", key)

        return key.strip()

    def get_canonical_id(self, ingredient_name: str) -> Optional[str]:
        """Get canonical ID for an ingredient name."""
        self._load_synonyms()
        key = self._normalize_key(ingredient_name)
        return self._synonym_to_canonical.get(key)

    def get_display_name(self, canonical_id: str) -> str:
        """Get display name for a canonical ID."""
        self._load_synonyms()
        return self._canonical_to_display.get(canonical_id, canonical_id)

    def get_category(self, canonical_id: str) -> str:
        """Get category for a canonical ID."""
        self._load_synonyms()
        return self._canonical_to_category.get(canonical_id, "other")

    def get_allergens(self, canonical_id: str) -> list[str]:
        """Get allergen flags for a canonical ID."""
        self._load_synonyms()
        return self._canonical_to_allergens.get(canonical_id, [])

    def normalize_ingredient(self, raw_name: str) -> dict:
        """
        Normalize an ingredient name to canonical form.

        Returns dict with canonical_id, display_name, category, allergens.
        """
        self._load_synonyms()

        canonical_id = self.get_canonical_id(raw_name)

        if canonical_id:
            return {
                "canonical_id": canonical_id,
                "display_name": self.get_display_name(canonical_id),
                "category": self.get_category(canonical_id),
                "allergen_flags": self.get_allergens(canonical_id),
                "matched": True,
            }
        else:
            # Generate a fallback ID
            fallback_id = f"ing:{self._normalize_key(raw_name).replace(' ', '_')}"
            return {
                "canonical_id": fallback_id,
                "display_name": raw_name.title(),
                "category": "unknown",
                "allergen_flags": [],
                "matched": False,
            }


# Global instance
_mapper: Optional[IngredientMapper] = None


def get_ingredient_mapper() -> IngredientMapper:
    """Get the global ingredient mapper instance."""
    global _mapper
    if _mapper is None:
        _mapper = IngredientMapper()
    return _mapper


def normalize_ingredient(raw_name: str) -> dict:
    """Normalize an ingredient name."""
    return get_ingredient_mapper().normalize_ingredient(raw_name)


def get_allergens_for_ingredient(raw_name: str) -> list[str]:
    """Get allergen flags for an ingredient."""
    result = normalize_ingredient(raw_name)
    return result.get("allergen_flags", [])

