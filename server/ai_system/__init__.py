"""AI SYSTEM — the autonomous multi-agent brain of APK Agent Studio.

Planner -> 9 specialized Workers -> Checker -> Builder, with a hidden
hyper-advanced System AI supervising every step (never shown in the UI).
"""
from .planner import make_plan, system_context, PlanState
from .checker import Checker
from .builder import Builder
from .system_ai import SystemAI
from .report import ChangeReport
from . import roles, playbooks, brain

__all__ = [
    "make_plan", "system_context", "PlanState", "Checker", "Builder",
    "SystemAI", "ChangeReport", "roles", "playbooks", "brain",
]
