# =============================================================================
# OUTPUT SCHEMAS
# =============================================================================
from typing import Optional

from pydantic import BaseModel, Field


class ScheduleAnalysis(BaseModel):
    """Analysis of meal plan schedule."""
    variety_score: int = Field(description="1-10 score for variety")
    unique_dinners: int = Field(description="Number of unique dinner recipes")
    repeated_recipes: list[str] = Field(description="Recipes that appear too often")
    batch_cooking_opportunities: list[str] = Field(description="Recipes suitable for batch cooking")
    total_prep_time_minutes: int = Field(description="Total weekly prep time")
    busiest_day: str = Field(description="Day with most cooking")
    analysis: str = Field(description="Detailed schedule analysis")


class ScheduleChange(BaseModel):
    """A recommended schedule change."""
    day: str = Field(description="Day of week")
    meal_type: str = Field(description="Meal type")
    change_type: str = Field(description="Type of change: swap, mark_leftover, reassign_prep")
    current_recipe: str = Field(description="Current recipe name")
    new_recipe: Optional[str] = Field(description="New recipe if swapping (name or id)")
    prep_day: Optional[str] = Field(description="Assigned prep day")
    is_leftover: bool = Field(description="Whether this will be leftovers")
    reason: str = Field(description="Reason for change")


class ScheduleRecommendations(BaseModel):
    """Complete schedule optimization recommendations."""
    changes: list[ScheduleChange] = Field(description="Recommended changes")
    batch_cooking_plan: list[str] = Field(description="What to batch cook and when")
    leftover_assignments: list[str] = Field(description="How to use leftovers")
    variety_improvements: list[str] = Field(description="Changes to improve variety")
    overall_strategy: str = Field(description="Summary of scheduling strategy")
