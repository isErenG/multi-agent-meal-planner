"""Application settings with validation."""

import os
from pathlib import Path
from typing import Optional

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Find the project root (where .env should be)
_PROJECT_ROOT = Path(__file__).parent.parent.parent
_ENV_FILE = _PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # API Keys - At least one LLM provider key is REQUIRED
    openai_api_key: Optional[str] = Field(default=None, alias="OPENAI_API_KEY")
    anthropic_api_key: Optional[str] = Field(default=None, alias="ANTHROPIC_API_KEY")
    usda_fdc_api_key: str = Field(default=None, alias="USDA_API_KEY")
    
    @model_validator(mode='after')
    def validate_llm_api_key(self):
        """Ensure at least one LLM API key is provided."""
        if not self.openai_api_key and not self.anthropic_api_key:
            raise ValueError(
                "At least one LLM API key is required. "
                "Set either OPENAI_API_KEY or ANTHROPIC_API_KEY in your .env file. "
                f"Looking for .env at: {_ENV_FILE}"
            )
        return self

    # External API URLs
    themealdb_base_url: str = Field(
        default="https://www.themealdb.com/api/json/v1/1",
        alias="THEMEALDB_BASE_URL"
    )
    openfoodfacts_base_url: str = Field(
        default="https://world.openfoodfacts.org",
        alias="OPENFOODFACTS_BASE_URL"
    )
    open_prices_base_url: str = Field(
        default="https://prices.openfoodfacts.org",
        alias="OPEN_PRICES_BASE_URL"
    )

    # Model Config
    model_name: str = Field(default="gpt-4", alias="MODEL_NAME")
    temperature: float = Field(default=0.7, ge=0, le=2, alias="TEMPERATURE")
    max_iterations: int = Field(default=5, ge=1, le=20, alias="MAX_ITERATIONS")

    # Infrastructure
    redis_url: str = Field(default="redis://localhost:6379", alias="REDIS_URL")
    database_url: str = Field(
        default="postgresql+psycopg2://mealplanner:mealplanner_dev@localhost:5432/mealplanner",
        alias="DATABASE_URL",
        description="PostgreSQL database URL (postgresql+psycopg2://user:pass@host:port/dbname)"
    )

    # Monitoring
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    enable_metrics: bool = Field(default=True, alias="ENABLE_METRICS")

    # Rate Limiting
    rate_limit_per_minute: int = Field(default=60, alias="RATE_LIMIT_PER_MINUTE")

    # Costs
    max_cost_per_request: float = Field(default=0.50, alias="MAX_COST_PER_REQUEST")

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


# Global settings instance
_settings: Optional[Settings] = None


def get_settings() -> Settings:
    """Get the global settings instance."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reload_settings() -> Settings:
    """Reload settings from environment."""
    global _settings
    _settings = Settings()
    return _settings
