"""
Local FoodData Central database lookup with fuzzy search.

This module provides fast, offline nutrition lookup using a local copy
of the USDA FoodData Central Foundation Foods database.

Lookup order:
1. Local database with fuzzy search
2. USDA FDC API (if local not found)
3. LLM estimation (if API fails)
"""

import json
import logging
import os
from pathlib import Path
from typing import Optional
from difflib import SequenceMatcher

from src.api.models import ConfidenceLevel, Macros, Micros, NutrientsPer100g

logger = logging.getLogger(__name__)

# Path to local FoodData JSON - check multiple locations
# 1. Project root data/ (local development)
# 2. /app/data/ (Docker container)
# 3. Current working directory data/
_PROJECT_ROOT = Path(__file__).parent.parent.parent.parent
_DOCKER_DATA_DIR = Path("/app/data")
_CWD_DATA_DIR = Path.cwd() / "data"

FOODDATA_FILENAME = "FoodData_Central_foundation_food_json_2025-12-18.json"

# Try to find the file in order of preference
FOODDATA_FILE = None
for data_dir in [_PROJECT_ROOT / "data", _DOCKER_DATA_DIR, _CWD_DATA_DIR]:
    candidate = data_dir / FOODDATA_FILENAME
    if candidate.exists():
        FOODDATA_FILE = candidate
        break

# Key nutrient IDs from USDA FDC
NUTRIENT_IDS = {
    "energy": 1008,      # kcal
    "protein": 1003,     # g
    "fat": 1004,         # g
    "carbs": 1005,       # g
    "fiber": 1079,       # g
    "sugar": 2000,       # g (may not be in Foundation)
    "sodium": 1093,      # mg
    "iron": 1089,        # mg
    "calcium": 1087,     # mg
    "vitamin_c": 1162,   # mg
    "vitamin_a": 1106,   # IU
}


class LocalFoodDatabase:
    """
    Local FoodData Central database with fuzzy search.
    
    Loads the Foundation Foods JSON and provides fast, offline lookups.
    """
    
    _instance: Optional["LocalFoodDatabase"] = None
    _foods: list[dict] = []
    _loaded: bool = False
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if not self._loaded:
            self._load_database()
    
    def _load_database(self):
        """Load the FoodData JSON file."""
        if self._loaded:
            return
            
        try:
            if FOODDATA_FILE and FOODDATA_FILE.exists():
                with open(FOODDATA_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self._foods = data.get("FoundationFoods", [])
                    self._loaded = True
                    logger.info(f"Loaded {len(self._foods)} foods from local FoodData database at {FOODDATA_FILE}")
            else:
                logger.warning(f"FoodData file not found. Checked: {_PROJECT_ROOT / 'data' / FOODDATA_FILENAME}, {_DOCKER_DATA_DIR / FOODDATA_FILENAME}, {_CWD_DATA_DIR / FOODDATA_FILENAME}")
                self._foods = []
                self._loaded = True
        except Exception as e:
            logger.error(f"Error loading FoodData database: {e}")
            self._foods = []
            self._loaded = True
    
    def _fuzzy_score(self, query: str, description: str) -> float:
        """
        Calculate fuzzy match score between query and food description.
        
        Returns a score from 0.0 to 1.0.
        """
        query_lower = query.lower().strip()
        desc_lower = description.lower()
        
        # Exact match
        if query_lower == desc_lower:
            return 1.0
        
        # Query is substring of description
        if query_lower in desc_lower:
            # Bonus for being at the start
            if desc_lower.startswith(query_lower):
                return 0.95
            return 0.85
        
        # Check if all query words are in description
        query_words = set(query_lower.split())
        desc_words = set(desc_lower.replace(',', ' ').split())
        
        if query_words.issubset(desc_words):
            return 0.8
        
        # Partial word match
        matched_words = query_words.intersection(desc_words)
        if matched_words:
            word_score = len(matched_words) / len(query_words)
            if word_score >= 0.5:
                return 0.6 + (word_score * 0.2)
        
        # Use SequenceMatcher for general similarity
        similarity = SequenceMatcher(None, query_lower, desc_lower).ratio()
        
        return similarity * 0.7  # Scale down raw similarity
    
    def search(self, query: str, threshold: float = 0.4, max_results: int = 5) -> list[dict]:
        """
        Search for foods matching the query using fuzzy matching.
        
        Args:
            query: Search term (e.g., "chicken breast", "rice")
            threshold: Minimum score to include (0.0 to 1.0)
            max_results: Maximum number of results to return
            
        Returns:
            List of matching food entries sorted by relevance.
        """
        if not self._foods:
            return []
        
        scored_results = []
        
        for food in self._foods:
            description = food.get("description", "")
            score = self._fuzzy_score(query, description)
            
            if score >= threshold:
                scored_results.append((score, food))
        
        # Sort by score descending
        scored_results.sort(key=lambda x: x[0], reverse=True)
        
        return [food for _, food in scored_results[:max_results]]
    
    def get_best_match(self, query: str, threshold: float = 0.4) -> Optional[dict]:
        """Get the best matching food for a query."""
        results = self.search(query, threshold=threshold, max_results=1)
        return results[0] if results else None
    
    def _extract_nutrient(self, food: dict, nutrient_id: int) -> Optional[float]:
        """Extract a specific nutrient value from a food entry."""
        for nutrient_data in food.get("foodNutrients", []):
            nutrient_info = nutrient_data.get("nutrient", {})
            if nutrient_info.get("id") == nutrient_id:
                return nutrient_data.get("amount")
        return None
    
    def get_nutrients(self, query: str, threshold: float = 0.4) -> Optional[NutrientsPer100g]:
        """
        Get nutrition data for a food query.
        
        Uses fuzzy search to find the best match in the local database.
        
        Args:
            query: Food name to search for
            threshold: Minimum match score (0.0 to 1.0)
            
        Returns:
            NutrientsPer100g if found, None otherwise.
        """
        food = self.get_best_match(query, threshold=threshold)
        
        if not food:
            logger.debug(f"No local match for: {query}")
            return None
        
        description = food.get("description", query)
        fdc_id = food.get("fdcId", "")
        
        # Extract macros - clamp negative values to 0 (Pydantic requires ge=0)
        macros = Macros(
            kcal=max(0, self._extract_nutrient(food, NUTRIENT_IDS["energy"]) or 0),
            protein_g=max(0, self._extract_nutrient(food, NUTRIENT_IDS["protein"]) or 0),
            carbs_g=max(0, self._extract_nutrient(food, NUTRIENT_IDS["carbs"]) or 0),
            fat_g=max(0, self._extract_nutrient(food, NUTRIENT_IDS["fat"]) or 0),
        )
        
        # Extract micros - clamp negative values to 0
        micros = Micros(
            fiber_g=max(0, self._extract_nutrient(food, NUTRIENT_IDS["fiber"]) or 0),
            sugar_g=max(0, self._extract_nutrient(food, NUTRIENT_IDS["sugar"]) or 0),
            sodium_mg=max(0, self._extract_nutrient(food, NUTRIENT_IDS["sodium"]) or 0),
            iron_mg=max(0, self._extract_nutrient(food, NUTRIENT_IDS["iron"]) or 0),
            calcium_mg=max(0, self._extract_nutrient(food, NUTRIENT_IDS["calcium"]) or 0),
            vitamin_c_mg=max(0, self._extract_nutrient(food, NUTRIENT_IDS["vitamin_c"]) or 0),
            vitamin_a_iu=max(0, self._extract_nutrient(food, NUTRIENT_IDS["vitamin_a"]) or 0),
        )
        
        logger.debug(f"Local match for '{query}': {description}")
        
        return NutrientsPer100g(
            food_id=str(fdc_id),
            food_name=description,
            macros=macros,
            micros=micros,
            source="local_fooddata",
            confidence=ConfidenceLevel.HIGH,  # Local data is high quality
        )
    
    @property
    def food_count(self) -> int:
        """Number of foods in the database."""
        return len(self._foods)
    
    def get_all_descriptions(self) -> list[str]:
        """Get all food descriptions (useful for debugging)."""
        return [f.get("description", "") for f in self._foods]


# Global instance
_local_db: Optional[LocalFoodDatabase] = None


def get_local_food_db() -> LocalFoodDatabase:
    """Get the global local food database instance."""
    global _local_db
    if _local_db is None:
        _local_db = LocalFoodDatabase()
    return _local_db


def search_local_foods(query: str, threshold: float = 0.4, max_results: int = 5) -> list[dict]:
    """Search the local food database."""
    db = get_local_food_db()
    return db.search(query, threshold=threshold, max_results=max_results)


def lookup_local_nutrition(query: str, threshold: float = 0.4) -> Optional[NutrientsPer100g]:
    """Look up nutrition from the local database."""
    db = get_local_food_db()
    return db.get_nutrients(query, threshold=threshold)

