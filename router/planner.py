"""Planner: accepts a list of raw task dicts and returns RoutingResult objects."""
from __future__ import annotations

from typing import Dict, List

from .scorer import RoutingResult, score_task


def plan_backlog(tasks: List[Dict]) -> List[RoutingResult]:
    """Route every task in *tasks* and return results in input order.

    Each task dict must have at least an ``id`` and ``title`` key.
    A ``description`` key is optional.

    Parameters
    ----------
    tasks:
        List of task dicts, e.g.
        ``[{"id": "T1", "title": "...", "description": "..."}]``
    """
    results: List[RoutingResult] = []
    for task in tasks:
        task_id = str(task.get("id", "unknown"))
        title = str(task.get("title", ""))
        description = str(task.get("description", ""))
        results.append(score_task(task_id, title, description))
    return results
