from datetime import date
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class DietType(str, Enum):
    OMNIVORE = "omnivore"
    VEGETARIAN = "vegetarian"
    VEGAN = "vegan"
    PESCATARIAN = "pescatarian"
    KETO = "keto"
    PALEO = "paleo"


class MealType(str, Enum):
    BREAKFAST = "breakfast"
    LUNCH = "lunch"
    DINNER = "dinner"
    SNACK = "snack"


class DayOfWeek(str, Enum):
    MON = "mon"
    TUE = "tue"
    WED = "wed"
    THU = "thu"
    FRI = "fri"
    SAT = "sat"
    SUN = "sun"


class ViolationType(str, Enum):
    ALLERGEN = "allergen"
    DIET = "diet"
    MACRO = "macro"
    MICRO = "micro"
    BUDGET = "budget"
    TIME = "time"
    VARIETY = "variety"
    MISSING_DATA = "missing_data"


class ConfidenceLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    ESTIMATED = "estimated"


class NutritionGoals(BaseModel):
    """Daily nutrition targets."""

    calories_per_day: int = Field(default=2000, ge=1000, le=5000)
    protein_g_per_day: int = Field(default=50, ge=20, le=300)
    carbs_g_per_day: Optional[int] = Field(default=None, ge=50, le=500)
    fat_g_per_day: Optional[int] = Field(default=None, ge=20, le=200)
    fiber_g_per_day: Optional[int] = Field(default=25, ge=10, le=60)
    sodium_mg_per_day: Optional[int] = Field(default=2300, ge=500, le=5000)


class UserPreferences(BaseModel):
    """User taste and variety preferences."""

    cuisines: list[str] = Field(default_factory=list)
    favorite_ingredients: list[str] = Field(default_factory=list)
    variety_min_unique_dinners: int = Field(default=5, ge=3, le=7)
    max_repetition_per_week: int = Field(default=2, ge=1, le=5)


class UserConstraints(BaseModel):
    """Hard constraints for meal planning."""

    budget_per_week_usd: float = Field(default=100.0, ge=30.0, le=500.0)
    max_cook_time_min: int = Field(default=45, ge=10, le=180)
    meals_per_day: dict[MealType, int] = Field(
        default_factory=lambda: {
            MealType.BREAKFAST: 1,
            MealType.LUNCH: 1,
            MealType.DINNER: 1,
            MealType.SNACK: 1,
        }
    )


class UserSchedule(BaseModel):
    """User availability for cooking."""

    cook_days: list[DayOfWeek] = Field(
        default_factory=lambda: [DayOfWeek.SUN, DayOfWeek.WED]
    )
    time_windows: list[str] = Field(default_factory=lambda: ["18:00-20:00"])
    batch_cooking_preferred: bool = Field(default=True)


class UserProfile(BaseModel):
    """Complete user profile for meal planning."""

    profile_id: str = Field(..., min_length=1, max_length=100)
    name: str = Field(default="User")
    diet: list[DietType] = Field(default_factory=lambda: [DietType.OMNIVORE])
    allergens: list[str] = Field(default_factory=list)
    dislikes: list[str] = Field(default_factory=list)
    goals: NutritionGoals = Field(default_factory=NutritionGoals)
    preferences: UserPreferences = Field(default_factory=UserPreferences)
    constraints: UserConstraints = Field(default_factory=UserConstraints)
    schedule: UserSchedule = Field(default_factory=UserSchedule)


class IngredientRaw(BaseModel):
    """Raw ingredient from external source."""

    name: str
    measure: str


class RecipeRaw(BaseModel):
    """Recipe as received from external API (e.g., TheMealDB)."""

    source: str = Field(..., description="e.g., 'themealdb', 'local'")
    source_id: str
    name: str
    instructions: str = ""
    ingredients: list[IngredientRaw] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    image_url: Optional[str] = None
    category: Optional[str] = None
    area: Optional[str] = None


class IngredientNormalized(BaseModel):
    """Normalized ingredient with canonical ID and gram weight."""

    canonical_id: str = Field(..., description="e.g., 'ing:chicken_breast'")
    display_name: str
    original_name: str
    original_measure: str
    grams: float = Field(ge=0)
    allergen_flags: list[str] = Field(default_factory=list)
    confidence: ConfidenceLevel = ConfidenceLevel.MEDIUM


class RecipeNormalized(BaseModel):
    """Normalized recipe with parsed ingredients."""

    recipe_id: str = Field(..., description="e.g., 'themealdb:52772'")
    name: str
    source: str
    servings: int = Field(default=4, ge=1, le=20)
    cook_time_min: int = Field(default=30, ge=5, le=480)
    prep_time_min: int = Field(default=15, ge=0, le=240)
    ingredients: list[IngredientNormalized] = Field(default_factory=list)
    steps_compact: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    suitable_meals: list[MealType] = Field(default_factory=list)
    cuisine: Optional[str] = None


class Macros(BaseModel):
    """Macronutrient values."""

    kcal: float = Field(default=0, ge=0)
    protein_g: float = Field(default=0, ge=0)
    carbs_g: float = Field(default=0, ge=0)
    fat_g: float = Field(default=0, ge=0)


class Micros(BaseModel):
    """Selected micronutrient values."""

    fiber_g: float = Field(default=0, ge=0)
    sugar_g: float = Field(default=0, ge=0)
    sodium_mg: float = Field(default=0, ge=0)
    iron_mg: float = Field(default=0, ge=0)
    calcium_mg: float = Field(default=0, ge=0)
    vitamin_c_mg: float = Field(default=0, ge=0)
    vitamin_a_iu: float = Field(default=0, ge=0)


class NutrientsPer100g(BaseModel):
    """Nutrient content per 100g of food."""

    food_id: str
    food_name: str
    macros: Macros = Field(default_factory=Macros)
    micros: Micros = Field(default_factory=Micros)
    source: str = Field(default="usda")
    confidence: ConfidenceLevel = ConfidenceLevel.MEDIUM


class RecipeNutrition(BaseModel):
    """Computed nutrition for a recipe."""

    per_serving: Macros = Field(default_factory=Macros)
    per_serving_micros: Micros = Field(default_factory=Micros)
    total: Macros = Field(default_factory=Macros)
    total_micros: Micros = Field(default_factory=Micros)
    ingredient_breakdown: dict[str, Macros] = Field(default_factory=dict)


class PriceEstimate(BaseModel):
    """Price estimate for an ingredient or recipe."""

    usd_per_100g: float = Field(default=0.0, ge=0)
    usd_total: float = Field(default=0.0, ge=0)
    confidence: ConfidenceLevel = ConfidenceLevel.MEDIUM
    source: str = Field(default="local")
    last_updated: Optional[date] = None


class RecipeCost(BaseModel):
    """Cost breakdown for a recipe."""

    usd_per_serving: float = Field(default=0.0, ge=0)
    usd_total: float = Field(default=0.0, ge=0)
    ingredient_costs: dict[str, float] = Field(default_factory=dict)
    confidence: ConfidenceLevel = ConfidenceLevel.MEDIUM


class EnrichedRecipe(BaseModel):
    """Recipe with full nutrition and cost data."""

    recipe_id: str
    name: str
    normalized: RecipeNormalized
    nutrition: RecipeNutrition = Field(default_factory=RecipeNutrition)
    cost: RecipeCost = Field(default_factory=RecipeCost)
    warnings: list[str] = Field(default_factory=list)


class MealSlot(BaseModel):
    """A single meal slot in the plan."""

    recipe_id: str
    recipe_name: str
    servings: float = Field(default=1.0, ge=0.5, le=5.0)
    is_leftover: bool = Field(default=False)
    prep_day: Optional[DayOfWeek] = None


class DayPlan(BaseModel):
    """Meals for a single day."""

    day: DayOfWeek
    meals: dict[MealType, MealSlot] = Field(default_factory=dict)


class NutritionSummary(BaseModel):
    """Aggregated nutrition stats for a plan."""

    avg_daily_kcal: float = Field(default=0, ge=0)
    avg_daily_protein_g: float = Field(default=0, ge=0)
    avg_daily_carbs_g: float = Field(default=0, ge=0)
    avg_daily_fat_g: float = Field(default=0, ge=0)
    avg_daily_fiber_g: float = Field(default=0, ge=0)
    total_weekly_kcal: float = Field(default=0, ge=0)
    daily_breakdown: dict[DayOfWeek, Macros] = Field(default_factory=dict)


class CostSummary(BaseModel):
    """Cost breakdown for a plan."""

    weekly_total_usd: float = Field(default=0, ge=0)
    daily_average_usd: float = Field(default=0, ge=0)
    per_meal_breakdown: dict[str, float] = Field(default_factory=dict)
    ingredient_overlap_savings_usd: float = Field(default=0, ge=0)


class ShoppingItem(BaseModel):
    """Single item on shopping list."""

    canonical_id: str
    display_name: str
    total_grams: float = Field(ge=0)
    display_quantity: str
    category: str = Field(default="other")
    estimated_cost_usd: float = Field(default=0, ge=0)
    used_in_recipes: list[str] = Field(default_factory=list)


class ShoppingList(BaseModel):
    """Aggregated shopping list."""

    items: list[ShoppingItem] = Field(default_factory=list)
    total_estimated_cost_usd: float = Field(default=0, ge=0)
    categories: dict[str, list[ShoppingItem]] = Field(default_factory=dict)


class PrepTask(BaseModel):
    """A single prep task."""

    task_id: str
    recipe_id: str
    recipe_name: str
    description: str
    duration_min: int = Field(ge=0)
    day: DayOfWeek
    time_slot: Optional[str] = None
    batch_servings: int = Field(default=1, ge=1)


class PrepSchedule(BaseModel):
    """Weekly prep schedule."""

    tasks: list[PrepTask] = Field(default_factory=list)
    total_cook_time_min: int = Field(default=0, ge=0)
    by_day: dict[DayOfWeek, list[PrepTask]] = Field(default_factory=dict)


class Violation(BaseModel):
    """A constraint violation detected in the plan."""

    violation_type: ViolationType
    severity: str = Field(default="warning")  # "error" or "warning"
    message: str
    affected_items: list[str] = Field(default_factory=list)
    suggested_fix: Optional[str] = None


class EvaluationScores(BaseModel):
    """Objective scores for the plan."""

    nutrition_score: float = Field(default=0.0, ge=0, le=100)
    budget_score: float = Field(default=0.0, ge=0, le=100)
    time_score: float = Field(default=0.0, ge=0, le=100)
    variety_score: float = Field(default=0.0, ge=0, le=100)
    overlap_score: float = Field(default=0.0, ge=0, le=100)
    overall_score: float = Field(default=0.0, ge=0, le=100)


class EvaluationReport(BaseModel):
    """Complete evaluation of a meal plan."""

    is_valid: bool = Field(default=False)
    hard_violations: list[Violation] = Field(default_factory=list)
    soft_violations: list[Violation] = Field(default_factory=list)
    scores: EvaluationScores = Field(default_factory=EvaluationScores)
    nutrition_deltas: dict[str, float] = Field(default_factory=dict)
    budget_delta_usd: float = Field(default=0.0)
    recommendations: list[str] = Field(default_factory=list)


class MealPlan(BaseModel):
    """Complete weekly meal plan."""

    plan_id: str
    profile_id: str
    week_start: date
    days: list[DayPlan] = Field(default_factory=list)
    recipes: dict[str, EnrichedRecipe] = Field(default_factory=dict)
    nutrition_summary: NutritionSummary = Field(default_factory=NutritionSummary)
    cost_summary: CostSummary = Field(default_factory=CostSummary)
    shopping_list: ShoppingList = Field(default_factory=ShoppingList)
    prep_schedule: PrepSchedule = Field(default_factory=PrepSchedule)
    evaluation: EvaluationReport = Field(default_factory=EvaluationReport)
    warnings: list[str] = Field(default_factory=list)


class PlanRequest(BaseModel):
    """Request to generate a meal plan."""

    profile: UserProfile
    week_start: Optional[date] = None
    max_iterations: int = Field(default=5, ge=1, le=20)
    include_alternatives: bool = Field(default=False)


class PlanResponse(BaseModel):
    """Response containing the meal plan."""

    task_id: str
    status: str  # "pending", "running", "completed", "failed"
    plan: Optional[MealPlan] = None
    error: Optional[str] = None
    iterations_used: int = Field(default=0)
    processing_time_ms: int = Field(default=0)


class RepairRequest(BaseModel):
    """Request to repair/adjust an existing plan."""

    plan_id: str
    additional_constraints: list[str] = Field(default_factory=list)
    swap_recipes: dict[str, str] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    """Health check response."""

    status: str = "healthy"
    version: str = "1.0.0"
    uptime_seconds: float = Field(default=0)
