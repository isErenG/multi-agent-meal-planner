"""Integration tests for orchestration flow."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import date

from src.orchestration.state import PlanState
from src.orchestration.router import route_after_evaluation
from src.api.models import (
    DayOfWeek,
    DayPlan,
    DietType,
    EvaluationReport,
    EvaluationScores,
    MealSlot,
    MealType,
    NutritionGoals,
    UserProfile,
    ViolationType,
)


@pytest.fixture
def sample_profile():
    """Create a sample user profile."""
    return UserProfile(
        profile_id="test_user",
        name="Test User",
        diet=[DietType.OMNIVORE],
        allergens=[],
        dislikes=[],
        goals=NutritionGoals(
            calories_per_day=2000,
            protein_g_per_day=100,
        ),
    )


@pytest.fixture
def sample_state(sample_profile):
    """Create a sample plan state."""
    return PlanState(
        trace_id="test_trace",
        plan_id="test_plan",
        profile=sample_profile,
        week_start=date(2024, 1, 1).isoformat(),
        max_iterations=3,
    )


class TestOrchestrationFlow:
    """Integration tests for orchestration flow."""

    def test_route_after_evaluation_with_violations(self, sample_state):
        """Test routing logic when violations are present."""
        # Create evaluation report with violations
        report = EvaluationReport(
            is_valid=False,
            hard_violations=[],
            soft_violations=[],
            scores=EvaluationScores(),
        )
        sample_state.evaluation_report = report
        sample_state.iterations_used = 1

        # Route should go to repair
        next_node = route_after_evaluation(sample_state)
        
        assert next_node is not None
        assert next_node in ["repair_curator", "repair_nutritionist", "repair_budgeter", "repair_scheduler"]

    def test_route_after_evaluation_valid_plan(self, sample_state):
        """Test routing logic when plan is valid."""
        # Create evaluation report with no violations
        report = EvaluationReport(
            is_valid=True,
            hard_violations=[],
            soft_violations=[],
            scores=EvaluationScores(),
        )
        sample_state.evaluation_report = report
        sample_state.iterations_used = 1

        # Route should go to finalize
        next_node = route_after_evaluation(sample_state)
        
        assert next_node == "finalize_outputs"

    def test_route_after_evaluation_max_iterations(self, sample_state):
        """Test routing logic when max iterations reached."""
        # Create evaluation report with violations
        report = EvaluationReport(
            is_valid=False,
            hard_violations=[],
            soft_violations=[],
            scores=EvaluationScores(),
        )
        sample_state.evaluation_report = report
        sample_state.iterations_used = 3  # Max iterations
        sample_state.max_iterations = 3

        # Route should go to finalize even with violations
        next_node = route_after_evaluation(sample_state)
        
        assert next_node == "finalize_outputs"

