"""router -- deterministic task router for OpenAI Codex and Claude Opus 4.8."""

from .scorer import score_task, Lane, RoutingResult
from .planner import plan_backlog

__all__ = ["score_task", "Lane", "RoutingResult", "plan_backlog"]
