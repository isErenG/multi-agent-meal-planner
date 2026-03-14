from pydantic import BaseModel, Field


class CostAnalysis(BaseModel):
    """Cost analysis of a meal plan."""
    total_weekly_cost: float = Field(description="Total estimated weekly cost in USD")
    budget: float = Field(description="User's weekly budget in USD")
    over_budget_amount: float = Field(description="Amount over budget (0 if under)")
    cost_by_meal_type: dict[str, float] = Field(description="Cost breakdown by meal type")
    most_expensive_meals: list[str] = Field(default_factory=list, description="Top 3 most expensive meals")
    analysis: str = Field(description="Detailed cost analysis")


class BudgetSwap(BaseModel):
    """A recommended recipe swap for budget optimization."""
    day: str = Field(description="Day of week")
    meal_type: str = Field(description="Meal type")
    current_recipe: str = Field(description="Current recipe name")
    current_cost: float = Field(description="Current cost per serving")
    suggested_recipe_id: str = Field(description="Suggested replacement recipe ID")
    suggested_recipe_name: str = Field(description="Suggested replacement name")
    suggested_cost: float = Field(description="Suggested recipe cost per serving")
    savings: float = Field(description="Estimated savings")
    reason: str = Field(description="Why this swap is recommended")


class BudgetRecommendations(BaseModel):
    """Complete budget optimization recommendations."""
    can_meet_budget: bool = Field(description="Whether budget can be met with swaps")
    total_potential_savings: float = Field(description="Total potential savings in USD")
    recommended_swaps: list[BudgetSwap] = Field(default_factory=list, description="Recommended recipe swaps")
    portion_reductions: list[str] = Field(default_factory=list, description="Suggested portion reductions")
    ingredient_overlap_tips: list[str] = Field(default_factory=list, description="Tips for ingredient reuse")
    overall_strategy: str = Field(description="Overall budget strategy summary")
