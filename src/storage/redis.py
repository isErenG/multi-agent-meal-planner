import logging
from typing import Optional, Any

from src.utils.config import get_settings

logger = logging.getLogger(__name__)

# Global singleton instance
_global_redis_client: Optional["RedisClient"] = None


class RedisClient:
    """
    Redis client wrapper class.
    
    Takes configuration as argument and creates a Redis client internally.
    Provides methods for all Redis operations with specific key generation
    for different data types.
    """

    # Cache key prefixes - very specific to prevent key collisions
    KEY_PREFIX_NUTRITION = "nutrition:food:"
    KEY_PREFIX_RECIPE = "recipe:"
    KEY_PREFIX_PLAN = "plan:"
    KEY_PREFIX_SESSION = "session:"

    def __init__(self, redis_url: Optional[str] = None):
        """
        Initialize Redis client.
        
        Args:
            redis_url: Redis connection URL. If not provided, uses settings.redis_url
        """
        self._client: Optional[Any] = None
        self._redis_url = redis_url
        self._is_available = False

        # Try to initialize connection
        self._init_client()

    def _init_client(self) -> None:
        """Initialize the Redis client connection."""
        if self._client is not None:
            return

        try:
            import redis

            # Get Redis URL from config if not provided
            if self._redis_url is None:
                settings = get_settings()
                self._redis_url = settings.redis_url

            # Create Redis client
            self._client = redis.from_url(
                self._redis_url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
                retry_on_timeout=True,
                health_check_interval=30,
            )

            # Test connection
            self._client.ping()
            self._is_available = True
            logger.info(f"Connected to Redis at {self._redis_url}")

        except ImportError:
            logger.warning("Redis package not installed. Install with: pip install redis")
            self._client = None
            self._is_available = False
        except Exception as e:
            logger.warning(f"Redis not available: {e}. Cache disabled.")
            self._client = None
            self._is_available = False

    @property
    def client(self) -> Optional[Any]:
        """Get the underlying Redis client instance."""
        if self._client is None:
            self._init_client()
        return self._client if self._is_available else None

    def is_available(self) -> bool:
        """Check if Redis is available."""
        if self._client is None:
            self._init_client()
        return self._is_available and self._client is not None

    def ping(self) -> bool:
        """Ping Redis server to check connection."""
        if not self.is_available():
            return False
        try:
            return self._client.ping()
        except Exception as e:
            logger.warning(f"Redis ping failed: {e}")
            self._is_available = False
            return False

    # =========================================================================
    # Specific key generation methods - prevents users from setting arbitrary keys
    # =========================================================================

    def _nutrition_key(self, food_name: str) -> str:
        """Generate specific key for nutrition data."""
        normalized = food_name.lower().strip().replace(" ", "_")
        return f"{self.KEY_PREFIX_NUTRITION}{normalized}"

    def _recipe_key(self, recipe_id: str) -> str:
        """Generate specific key for recipe data."""
        return f"{self.KEY_PREFIX_RECIPE}{recipe_id}"

    def _plan_key(self, plan_id: str) -> str:
        """Generate specific key for meal plan data."""
        return f"{self.KEY_PREFIX_PLAN}{plan_id}"

    def _session_key(self, session_id: str) -> str:
        """Generate specific key for session data."""
        return f"{self.KEY_PREFIX_SESSION}{session_id}"

    # =========================================================================
    # Core Redis operations
    # =========================================================================

    def get(self, key: str) -> Optional[str]:
        """Get value from Redis."""
        if not self.is_available():
            return None
        try:
            return self._client.get(key)
        except Exception as e:
            logger.warning(f"Redis get error: {e}")
            return None

    def set(self, key: str, value: str) -> bool:
        """Set value in Redis."""
        if not self.is_available():
            return False
        try:
            return self._client.set(key, value)
        except Exception as e:
            logger.warning(f"Redis set error: {e}")
            return False

    def setex(self, key: str, time: int, value: str) -> bool:
        """Set value in Redis with expiration time."""
        if not self.is_available():
            return False
        try:
            return self._client.setex(key, time, value)
        except Exception as e:
            logger.warning(f"Redis setex error: {e}")
            return False

    def delete(self, *keys: str) -> int:
        """Delete one or more keys from Redis."""
        if not self.is_available():
            return 0
        try:
            return self._client.delete(*keys)
        except Exception as e:
            logger.warning(f"Redis delete error: {e}")
            return 0

    def keys(self, pattern: str) -> list[str]:
        """Get keys matching pattern."""
        if not self.is_available():
            return []
        try:
            return self._client.keys(pattern)
        except Exception as e:
            logger.warning(f"Redis keys error: {e}")
            return []

    def exists(self, key: str) -> bool:
        """Check if key exists in Redis."""
        if not self.is_available():
            return False
        try:
            return bool(self._client.exists(key))
        except Exception as e:
            logger.warning(f"Redis exists error: {e}")
            return False

    # =========================================================================
    # Type-specific cache methods - these enforce specific key formats
    # =========================================================================

    def get_nutrition(self, food_name: str) -> Optional[str]:
        """Get nutrition data for a specific food."""
        key = self._nutrition_key(food_name)
        return self.get(key)

    def set_nutrition(self, food_name: str, value: str, ttl: Optional[int] = None) -> bool:
        """Set nutrition data for a specific food."""
        key = self._nutrition_key(food_name)
        if ttl:
            return self.setex(key, ttl, value)
        return self.set(key, value)

    def delete_nutrition(self, food_name: str) -> bool:
        """Delete nutrition data for a specific food."""
        key = self._nutrition_key(food_name)
        return self.delete(key) > 0

    def get_recipe(self, recipe_id: str) -> Optional[str]:
        """Get recipe data by recipe ID."""
        key = self._recipe_key(recipe_id)
        return self.get(key)

    def set_recipe(self, recipe_id: str, value: str, ttl: Optional[int] = None) -> bool:
        """Set recipe data by recipe ID."""
        key = self._recipe_key(recipe_id)
        if ttl:
            return self.setex(key, ttl, value)
        return self.set(key, value)

    def delete_recipe(self, recipe_id: str) -> bool:
        """Delete recipe data by recipe ID."""
        key = self._recipe_key(recipe_id)
        return self.delete(key) > 0

    def get_plan(self, plan_id: str) -> Optional[str]:
        """Get meal plan data by plan ID."""
        key = self._plan_key(plan_id)
        return self.get(key)

    def set_plan(self, plan_id: str, value: str, ttl: Optional[int] = None) -> bool:
        """Set meal plan data by plan ID."""
        key = self._plan_key(plan_id)
        if ttl:
            return self.setex(key, ttl, value)
        return self.set(key, value)

    def delete_plan(self, plan_id: str) -> bool:
        """Delete meal plan data by plan ID."""
        key = self._plan_key(plan_id)
        return self.delete(key) > 0

    def get_all_nutrition_keys(self) -> list[str]:
        """Get all nutrition cache keys."""
        return self.keys(f"{self.KEY_PREFIX_NUTRITION}*")

    def get_all_recipe_keys(self) -> list[str]:
        """Get all recipe cache keys."""
        return self.keys(f"{self.KEY_PREFIX_RECIPE}*")

    def get_all_plan_keys(self) -> list[str]:
        """Get all plan cache keys."""
        return self.keys(f"{self.KEY_PREFIX_PLAN}*")

    def clear_all_nutrition(self) -> int:
        """Clear all nutrition cache entries."""
        keys = self.get_all_nutrition_keys()
        if keys:
            return self.delete(*keys)
        return 0

    def clear_all_recipes(self) -> int:
        """Clear all recipe cache entries."""
        keys = self.get_all_recipe_keys()
        if keys:
            return self.delete(*keys)
        return 0

    def clear_all_plans(self) -> int:
        """Clear all plan cache entries."""
        keys = self.get_all_plan_keys()
        if keys:
            return self.delete(*keys)
        return 0

    def close(self) -> None:
        """Close Redis connection."""
        if self._client and self._is_available:
            try:
                self._client.close()
                logger.info("Redis connection closed")
            except Exception as e:
                logger.warning(f"Error closing Redis connection: {e}")
            finally:
                self._client = None
                self._is_available = False

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()


def get_redis_client(redis_url: Optional[str] = None) -> RedisClient:
    """
    Get the global Redis client singleton instance.
    
    This ensures we reuse the same Redis connection throughout the application
    instead of creating new connections for each usage.
    
    Args:
        redis_url: Optional Redis URL. If provided, creates a new instance.
                   If None, returns the global singleton.
    
    Returns:
        RedisClient instance
    """
    global _global_redis_client

    if redis_url is not None:
        # Return a new instance for the provided URL (for testing/multi-instance)
        return RedisClient(redis_url=redis_url)

    # Return global singleton
    if _global_redis_client is None:
        _global_redis_client = RedisClient()

    return _global_redis_client


def close_redis_client() -> None:
    """Close the global Redis client connection."""
    global _global_redis_client
    if _global_redis_client:
        _global_redis_client.close()
        _global_redis_client = None
