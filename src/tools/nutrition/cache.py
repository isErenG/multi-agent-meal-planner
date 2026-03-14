"""
Redis-based nutrition cache for fast lookups.

Caches nutrition data from all sources (local DB, APIs, LLM estimates)
to avoid repeated lookups.
"""

import json
import logging
from typing import Optional

from src.api.models import ConfidenceLevel, Macros, Micros, NutrientsPer100g
from src.storage.redis import RedisClient

logger = logging.getLogger(__name__)

# Default TTL: 30 days (nutrition data doesn't change often)
DEFAULT_TTL = 60 * 60 * 24 * 30


# Removed _normalize_key - now using RedisClient._nutrition_key() method


def _nutrients_to_dict(nutrients: NutrientsPer100g) -> dict:
    """Convert NutrientsPer100g to JSON-serializable dict."""
    return {
        "food_id": nutrients.food_id,
        "food_name": nutrients.food_name,
        "macros": {
            "kcal": nutrients.macros.kcal,
            "protein_g": nutrients.macros.protein_g,
            "carbs_g": nutrients.macros.carbs_g,
            "fat_g": nutrients.macros.fat_g,
        },
        "micros": {
            "fiber_g": nutrients.micros.fiber_g,
            "sugar_g": nutrients.micros.sugar_g,
            "sodium_mg": nutrients.micros.sodium_mg,
            "iron_mg": nutrients.micros.iron_mg,
            "calcium_mg": nutrients.micros.calcium_mg,
            "vitamin_c_mg": nutrients.micros.vitamin_c_mg,
            "vitamin_a_iu": nutrients.micros.vitamin_a_iu,
        },
        "source": nutrients.source,
        "confidence": nutrients.confidence.value,
    }


def _dict_to_nutrients(data: dict) -> NutrientsPer100g:
    """Convert dict back to NutrientsPer100g."""
    return NutrientsPer100g(
        food_id=data["food_id"],
        food_name=data["food_name"],
        macros=Macros(**data["macros"]),
        micros=Micros(**data["micros"]),
        source=data["source"],
        confidence=ConfidenceLevel(data["confidence"]),
    )


def get_cached_nutrition(
    food_name: str, redis_client: RedisClient
) -> Optional[NutrientsPer100g]:
    """
    Get nutrition data from Redis cache.
    
    Args:
        food_name: Name of the food to look up
        redis_client: RedisClient instance (required)
    
    Returns None if not cached or Redis unavailable.
    """
    if not redis_client.is_available():
        return None
    
    try:
        data = redis_client.get_nutrition(food_name)
        
        if data:
            logger.debug(f"Redis cache hit for: {food_name}")
            return _dict_to_nutrients(json.loads(data))
        
        return None
    except Exception as e:
        logger.warning(f"Redis get error: {e}")
        return None


def cache_nutrition(
    food_name: str,
    nutrients: NutrientsPer100g,
    redis_client: RedisClient,
    ttl: int = DEFAULT_TTL,
):
    """
    Cache nutrition data in Redis.
    
    Args:
        food_name: Original search term
        nutrients: Nutrition data to cache
        ttl: Time to live in seconds (default 30 days)
        redis_client: RedisClient instance (required)
    """
    if not redis_client or not redis_client.is_available():
        return
    
    try:
        data = json.dumps(_nutrients_to_dict(nutrients))
        redis_client.set_nutrition(food_name, data, ttl=ttl)
        logger.debug(f"Cached nutrition for: {food_name} (source: {nutrients.source})")
    except Exception as e:
        logger.warning(f"Redis set error: {e}")


def delete_cached_nutrition(
    food_name: str, redis_client: RedisClient
) -> bool:
    """
    Delete a specific cache entry.
    
    Args:
        food_name: Name of the food to delete from cache
        redis_client: RedisClient instance (required)
    """
    if not redis_client.is_available():
        return False
    
    try:
        return redis_client.delete_nutrition(food_name)
    except Exception as e:
        logger.warning(f"Redis delete error: {e}")
        return False


def clear_nutrition_cache(redis_client: RedisClient) -> int:
    """
    Clear all nutrition cache entries.
    
    Args:
        redis_client: RedisClient instance (required)
    
    Returns number of keys deleted.
    """
    if not redis_client.is_available():
        return 0
    
    try:
        return redis_client.clear_all_nutrition()
    except Exception as e:
        logger.warning(f"Redis clear error: {e}")
        return 0


def get_cache_stats(redis_client: RedisClient) -> dict:
    """
    Get cache statistics.
    
    Args:
        redis_client: RedisClient instance (required)
    """
    if not redis_client.is_available():
        return {"status": "unavailable"}
    
    try:
        keys = redis_client.get_all_nutrition_keys()
        
        # Sample a few entries to show sources
        sources = {}
        for key in keys[:100]:
            data = redis_client.get(key)
            if data:
                entry = json.loads(data)
                source = entry.get("source", "unknown")
                sources[source] = sources.get(source, 0) + 1
        
        # Remove prefix from sample keys for display
        prefix = redis_client.KEY_PREFIX_NUTRITION
        sample_keys = [k.replace(prefix, "") for k in keys[:10]]
        
        return {
            "status": "connected",
            "total_entries": len(keys),
            "by_source": sources,
            "sample_keys": sample_keys,
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}


def is_cache_available(redis_client: RedisClient) -> bool:
    """
    Check if Redis cache is available.
    
    Args:
        redis_client: RedisClient instance (required)
    """
    return redis_client.is_available()

