import time
import uuid
from typing import Annotated, Optional

from pydantic import BaseModel, Field

from src.api.models import (
    DayPlan,
    EnrichedRecipe,
    EvaluationReport,
    MealPlan,
    PrepSchedule,
    RecipeNormalized,
    RecipeRaw,
    ShoppingList,
    UserProfile,
    ViolationType,
)


class DecisionLogEntry(BaseModel):
    """Log entry for tracking decisions made during planning."""

    step: int
    node: str
    action: str
    reason: str
    timestamp: float = Field(default_factory=time.time)
    changes: dict = Field(default_factory=dict)


class AgentMessage(BaseModel):
    """Message passed between agents."""

    from_agent: str
    to_agent: str
    message_type: str  # "request", "response", "feedback"
    content: dict = Field(default_factory=dict)
    timestamp: float = Field(default_factory=time.time)


def merge_lists(left: list, right: list) -> list:
    """Reducer for merging lists in state updates."""
    return left + right


def replace_value(left, right):
    """Reducer that replaces the old value with the new one."""
    return right


class PlanState(BaseModel):
    """
    Shared state for the LangGraph meal planning workflow.

    This state flows through all nodes in the graph and accumulates
    results from each processing step.
    """

    # Identifiers
    trace_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    plan_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    started_at: float = Field(default_factory=time.time)

    # Input
    profile: Optional[UserProfile] = None
    week_start: Optional[str] = None  # ISO date string

    # Recipe Pipeline
    # Raw recipes fetched from external sources
    candidate_recipes_raw: list[RecipeRaw] = Field(default_factory=list)

    # Normalized recipes with parsed ingredients
    candidate_recipes_normalized: list[RecipeNormalized] = Field(default_factory=list)

    # Enriched recipes with nutrition and cost data
    enriched_recipes: dict[str, EnrichedRecipe] = Field(default_factory=dict)

    # Plan State
    # Current draft plan (list of day plans)
    draft_plan: list[DayPlan] = Field(default_factory=list)

    # Final assembled meal plan
    final_plan: Optional[MealPlan] = None

    # Evaluation
    evaluation_report: Optional[EvaluationReport] = None

    # Which violations need to be addressed
    pending_violations: list[ViolationType] = Field(default_factory=list)

    # Outputs
    shopping_list: Optional[ShoppingList] = None
    prep_schedule: Optional[PrepSchedule] = None

    # Control flow
    current_node: str = Field(default="start")
    next_node: Optional[str] = None
    iterations_used: int = Field(default=0)
    max_iterations: int = Field(default=5)
    is_complete: bool = Field(default=False)
    has_error: bool = Field(default=False)
    error_message: Optional[str] = None

    # Logging and Debug
    decision_log: Annotated[list[DecisionLogEntry], merge_lists] = Field(
        default_factory=list
    )
    agent_messages: Annotated[list[AgentMessage], merge_lists] = Field(
        default_factory=list
    )
    warnings: Annotated[list[str], merge_lists] = Field(default_factory=list)

    # Metrics
    tool_calls: int = Field(default=0)
    llm_calls: int = Field(default=0)
    total_tokens: int = Field(default=0)
    cache_hits: int = Field(default=0)
    cache_misses: int = Field(default=0)

    def log_decision(self, node: str, action: str, reason: str, changes: dict = None):
        """Add an entry to the decision log."""
        entry = DecisionLogEntry(
            step=len(self.decision_log) + 1,
            node=node,
            action=action,
            reason=reason,
            changes=changes or {},
        )
        self.decision_log.append(entry)

    def add_warning(self, warning: str):
        """Add a warning message."""
        if warning not in self.warnings:
            self.warnings.append(warning)

    def get_elapsed_time_ms(self) -> int:
        """Get elapsed time since start in milliseconds."""
        return int((time.time() - self.started_at) * 1000)

    def should_continue(self) -> bool:
        """Check if the workflow should continue iterating."""
        return (
                not self.is_complete
                and not self.has_error
                and self.iterations_used < self.max_iterations
        )

    def get_recipe_by_id(self, recipe_id: str) -> Optional[EnrichedRecipe]:
        """Get an enriched recipe by ID."""
        return self.enriched_recipes.get(recipe_id)

    def get_current_violations(self) -> list:
        """Get all current violations from the evaluation report."""
        if not self.evaluation_report:
            return []
        return (
                self.evaluation_report.hard_violations
                + self.evaluation_report.soft_violations
        )

    def model_dump_summary(self) -> dict:
        """Get a summary of the current state for logging."""
        return {
            "trace_id": self.trace_id,
            "plan_id": self.plan_id,
            "profile_id": self.profile.profile_id if self.profile else None,
            "current_node": self.current_node,
            "iterations_used": self.iterations_used,
            "is_complete": self.is_complete,
            "has_error": self.has_error,
            "num_candidate_recipes": len(self.candidate_recipes_raw),
            "num_enriched_recipes": len(self.enriched_recipes),
            "num_violations": len(self.pending_violations),
            "num_warnings": len(self.warnings),
            "elapsed_ms": self.get_elapsed_time_ms(),
        }


class PlanStateUpdate(BaseModel):
    """
    Partial state update returned by graph nodes.

    Nodes return this instead of modifying state directly,
    allowing for cleaner state management.
    """

    # Recipe updates
    candidate_recipes_raw: Optional[list[RecipeRaw]] = None
    candidate_recipes_normalized: Optional[list[RecipeNormalized]] = None
    enriched_recipes: Optional[dict[str, EnrichedRecipe]] = None

    # Plan updates
    draft_plan: Optional[list[DayPlan]] = None
    final_plan: Optional[MealPlan] = None

    # Evaluation updates
    evaluation_report: Optional[EvaluationReport] = None
    pending_violations: Optional[list[ViolationType]] = None

    # Output updates
    shopping_list: Optional[ShoppingList] = None
    prep_schedule: Optional[PrepSchedule] = None

    # Control flow
    next_node: Optional[str] = None
    is_complete: Optional[bool] = None
    has_error: Optional[bool] = None
    error_message: Optional[str] = None

    # Logging
    decision_log: Optional[list[DecisionLogEntry]] = None
    warnings: Optional[list[str]] = None

    # Metrics
    tool_calls: Optional[int] = None
    llm_calls: Optional[int] = None
    total_tokens: Optional[int] = None


def apply_state_update(state: PlanState, update: PlanStateUpdate) -> PlanState:
    """Apply a partial update to the state."""
    update_dict = update.model_dump(exclude_none=True)

    # Handle list merging for specific fields
    merge_fields = ["decision_log", "warnings"]
    for field in merge_fields:
        if field in update_dict:
            current = getattr(state, field, [])
            update_dict[field] = current + update_dict[field]

    # Handle dict merging for enriched_recipes
    if "enriched_recipes" in update_dict:
        current = state.enriched_recipes.copy()
        current.update(update_dict["enriched_recipes"])
        update_dict["enriched_recipes"] = current

    # Create new state with updates
    state_dict = state.model_dump()
    state_dict.update(update_dict)

    return PlanState(**state_dict)
