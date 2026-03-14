from typing import Optional

from pydantic import BaseModel, Field, field_validator


class MealSelection(BaseModel):
    """A single meal selection."""
    recipe_id: str = Field(description="Recipe ID in format 'source:id'")
    recipe_name: str = Field(description="Name of the recipe")
    servings: float = Field(default=1.0, description="Number of servings")
    reasoning: str = Field(description="Why this recipe was selected")

    @field_validator("servings", mode="before")
    @classmethod
    def _clamp_servings(cls, v):
        try:
            return max(0.5, float(v))
        except Exception:
            return 1.0


class DayMealPlan(BaseModel):
    """Meals for a single day."""
    day: str = Field(description="Day of week (mon, tue, wed, thu, fri, sat, sun)")
    breakfast: Optional[MealSelection] = Field(
        default=None,
        description="Breakfast meal (REQUIRED - must not be null)"
    )
    lunch: Optional[MealSelection] = Field(
        default=None,
        description="Lunch meal (REQUIRED - must not be null)"
    )
    dinner: Optional[MealSelection] = Field(
        default=None,
        description="Dinner meal (REQUIRED - must not be null)"
    )
    snack: Optional[MealSelection] = Field(
        default=None,
        description="Snack meal (OPTIONAL - can be null)"
    )


class WeeklyMealPlan(BaseModel):
    """Complete weekly meal plan."""
    days: list[DayMealPlan] = Field(description="Meal plan for each day of the week")
    total_estimated_cost: float = Field(description="Estimated weekly cost in USD")
    variety_score: int = Field(description="1-10 score for recipe variety")
    notes: str = Field(description="Any notes or recommendations")


class RecipeSwapResult(BaseModel):
    """Result of a recipe swap operation."""
    swapped: bool = Field(description="Whether a swap was made")
    original_recipe_id: str = Field(description="Original recipe ID")
    new_recipe_id: Optional[str] = Field(description="New recipe ID if swapped")
    new_recipe_name: Optional[str] = Field(description="New recipe name if swapped")
    reason: str = Field(description="Reason for swap or why no swap was needed")
