"""Models for Nutritionist Agent."""

from pydantic import BaseModel, Field, field_validator

from src.api.models import ConfidenceLevel


class NutritionAnalysis(BaseModel):
    """Analysis of a meal plan's nutrition."""

    avg_daily_calories: float = Field(description="Average daily calories")
    avg_daily_protein_g: float = Field(description="Average daily protein in grams")
    avg_daily_carbs_g: float = Field(description="Average daily carbs in grams")
    avg_daily_fat_g: float = Field(description="Average daily fat in grams")
    calorie_delta_percent: float = Field(description="Percent difference from target calories")
    protein_delta_percent: float = Field(description="Percent difference from target protein")
    analysis: str = Field(description="Detailed analysis of nutritional profile")
    concerns: list[str] = Field(default_factory=list, description="List of nutritional concerns")


class PortionAdjustment(BaseModel):
    """Recommended portion adjustment for a meal."""

    day: str = Field(description="Day of week")
    meal_type: str = Field(description="Meal type (breakfast, lunch, dinner, snack)")
    recipe_name: str = Field(description="Recipe name")
    current_servings: float = Field(description="Current serving size")
    recommended_servings: float = Field(description="Recommended serving size")
    reason: str = Field(description="Reason for adjustment")

    @field_validator("current_servings", mode="before")
    @classmethod
    def _clamp_current_servings(cls, v):
        try:
            return max(0.5, float(v))
        except Exception:
            return 1.0

    @field_validator("recommended_servings", mode="before")
    @classmethod
    def _clamp_recommended_servings(cls, v):
        try:
            return max(0.5, float(v))
        except Exception:
            return 1.0


class IngredientSubstitution(BaseModel):
    """A single ingredient substitution within a recipe."""

    original_ingredient: str = Field(description="Original ingredient name or canonical_id")
    substitute_ingredient: str = Field(description="Substitute ingredient name")
    substitute_canonical_id: str = Field(description="Canonical ID of substitute (e.g., 'ing:tofu')")
    reason: str = Field(description="Reason for substitution (e.g., 'increase_protein', 'remove_allergen')")
    quantity_adjustment: float = Field(
        default=1.0,
        description="Multiplier for quantity (1.0 = same amount, 1.5 = 50% more, 0.8 = 20% less)"
    )
    makes_sense: bool = Field(description="Whether this substitution makes culinary sense")
    confidence: ConfidenceLevel = Field(default=ConfidenceLevel.MEDIUM)


class RecipeModification(BaseModel):
    """A recipe modification with ingredient substitutions."""

    original_recipe_id: str = Field(description="Original recipe ID")
    modified_recipe_id: str = Field(description="New recipe ID for modified version")
    recipe_name: str = Field(description="Modified recipe name (may include 'with X' or 'adapted')")
    substitutions: list[IngredientSubstitution] = Field(description="List of ingredient substitutions")
    makes_sense: bool = Field(description="Whether the overall recipe modification makes culinary sense")
    reason: str = Field(description="Overall reason for modification")
    expected_protein_change_g: float = Field(default=0.0, description="Expected protein change per serving")
    expected_calorie_change: float = Field(default=0.0, description="Expected calorie change per serving")


class NutritionRecommendations(BaseModel):
    """Complete nutrition recommendations for a meal plan."""

    is_meeting_targets: bool = Field(description="Whether the plan meets nutrition targets")
    portion_adjustments: list[PortionAdjustment] = Field(description="Recommended portion changes")
    recipe_swaps: list[str] = Field(description="Suggested recipe swaps for better nutrition")
    recipe_modifications: list[RecipeModification] = Field(
        default_factory=list,
        description="Suggested recipe modifications with ingredient substitutions"
    )
    additions: list[str] = Field(description="Suggested food additions")
    overall_recommendation: str = Field(description="Summary recommendation")
