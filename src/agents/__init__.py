"""LLM-powered worker agents for meal planning."""

from src.agents.base import BaseAgent, get_llm
from src.agents.curator.curator import CuratorAgent, create_initial_plan, repair_plan
from src.agents.nutritionist.nutritionist import NutritionistAgent, adjust_for_nutrition
from src.agents.budgeter.budgeter import BudgeterAgent, optimize_for_budget
from src.agents.scheduler.scheduler import SchedulerAgent, optimize_schedule
from src.agents.tools import (
    get_all_tools,
    get_curator_tools,
    get_nutritionist_tools,
    get_budgeter_tools,
)

__all__ = [
    # Base
    "BaseAgent",
    "get_llm",
    # Agent classes
    "CuratorAgent",
    "NutritionistAgent", 
    "BudgeterAgent",
    "SchedulerAgent",
    # State functions (for graph)
    "create_initial_plan",
    "repair_plan",
    "adjust_for_nutrition",
    "optimize_for_budget",
    "optimize_schedule",
    # Tools
    "get_all_tools",
    "get_curator_tools",
    "get_nutritionist_tools",
    "get_budgeter_tools",
]

