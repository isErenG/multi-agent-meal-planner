import logging
from typing import Literal, Optional

from src.api.models import EvaluationReport, ViolationType
from src.orchestration.state import PlanState

logger = logging.getLogger(__name__)

# Route names
CURATOR = "curator"
NUTRITIONIST = "nutritionist"
BUDGETER = "budgeter"
SCHEDULER = "scheduler"
FINALIZE = "finalize"
END = "end"


def route_after_evaluation(state: PlanState) -> str:
    """
    Route based on evaluation results.

    Returns the next node to execute.
    """
    report = state.evaluation_report

    if not report:
        logger.warning("No evaluation report, routing to curator")
        return CURATOR

    # Check if we've exhausted iterations
    if state.iterations_used >= state.max_iterations:
        logger.info(f"Max iterations reached ({state.iterations_used}), finalizing")
        return FINALIZE

    # If valid and no hard violations, we're done
    if report.is_valid and not report.hard_violations:
        # Check if soft violations are acceptable
        if len(report.soft_violations) <= 2:
            logger.info("Plan is valid with minor issues, finalizing")
            return FINALIZE

    # Route based on violation types
    violation_types = set()
    for v in report.hard_violations + report.soft_violations:
        violation_types.add(v.violation_type)

    # Priority order for routing
    # 1. Allergens/Diet -> Curator (need to swap recipes)
    if ViolationType.ALLERGEN in violation_types or ViolationType.DIET in violation_types:
        logger.info("Routing to curator for allergen/diet violations")
        return CURATOR

    # 2. Budget -> Budgeter
    if ViolationType.BUDGET in violation_types:
        logger.info("Routing to budgeter for budget violations")
        return BUDGETER

    # 3. Macros/Micros -> Nutritionist
    if ViolationType.MACRO in violation_types or ViolationType.MICRO in violation_types:
        logger.info("Routing to nutritionist for nutrition violations")
        return NUTRITIONIST

    # 4. Time/Variety -> Scheduler
    if ViolationType.TIME in violation_types or ViolationType.VARIETY in violation_types:
        logger.info("Routing to scheduler for time/variety violations")
        return SCHEDULER

    # Default: finalize if nothing specific
    return FINALIZE


def get_priority_violations(
    report: EvaluationReport, target_agent: str
) -> list:
    """Get violations relevant to a specific agent."""
    agent_violation_types = {
        CURATOR: [ViolationType.ALLERGEN, ViolationType.DIET, ViolationType.MISSING_DATA],
        NUTRITIONIST: [ViolationType.MACRO, ViolationType.MICRO],
        BUDGETER: [ViolationType.BUDGET],
        SCHEDULER: [ViolationType.TIME, ViolationType.VARIETY],
    }

    relevant_types = agent_violation_types.get(target_agent, [])
    violations = []

    for v in report.hard_violations + report.soft_violations:
        if v.violation_type in relevant_types:
            violations.append(v)

    return violations


def should_continue_loop(state: PlanState) -> bool:
    """Check if the repair loop should continue."""
    if state.is_complete or state.has_error:
        return False

    if state.iterations_used >= state.max_iterations:
        return False

    if not state.evaluation_report:
        return True

    # Continue if there are hard violations
    if state.evaluation_report.hard_violations:
        return True

    # Continue if score is too low
    if state.evaluation_report.scores.overall_score < 60:
        return True

    return False


def determine_repair_strategy(
    state: PlanState, target_agent: str
) -> dict:
    """
    Determine the repair strategy for an agent.

    Returns context/hints for the agent to use.
    """
    report = state.evaluation_report
    violations = get_priority_violations(report, target_agent) if report else []

    strategy = {
        "agent": target_agent,
        "violations": violations,
        "iteration": state.iterations_used,
        "budget_remaining": None,
        "macro_deltas": {},
        "recipes_to_replace": [],
        "hints": [],
    }

    if report:
        strategy["budget_remaining"] = (
            state.profile.constraints.budget_per_week_usd - report.budget_delta_usd
            if state.profile
            else None
        )
        strategy["macro_deltas"] = report.nutrition_deltas

        # Identify recipes that need replacement
        for v in violations:
            if v.affected_items:
                for item in v.affected_items:
                    if item.startswith(("themealdb:", "local:")):
                        strategy["recipes_to_replace"].append(item)

        # Add agent-specific hints
        if target_agent == CURATOR:
            strategy["hints"].append("Focus on replacing problematic recipes entirely")
            if ViolationType.ALLERGEN in [v.violation_type for v in violations]:
                strategy["hints"].append("Ensure replacement recipes are allergen-free")

        elif target_agent == NUTRITIONIST:
            if report.nutrition_deltas.get("protein", 0) < -0.1:
                strategy["hints"].append("Add high-protein ingredients or sides")
            if report.nutrition_deltas.get("calories", 0) < -0.1:
                strategy["hints"].append("Increase portion sizes or add calorie-dense foods")

        elif target_agent == BUDGETER:
            strategy["hints"].append("Look for cheaper protein alternatives")
            strategy["hints"].append("Maximize ingredient overlap between recipes")

        elif target_agent == SCHEDULER:
            strategy["hints"].append("Consider batch cooking and leftovers")
            strategy["hints"].append("Balance prep load across cook days")

    return strategy

