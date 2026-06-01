"""Input parsing utilities for JSON backlog files and plain-text task lists."""
from __future__ import annotations

import json
from typing import List, Dict


class ParseError(ValueError):
    """Raised when input cannot be understood."""


def load_backlog(path: str) -> List[Dict]:
    """Load tasks from *path*.

    Supports two formats:

    1. JSON object with a ``tasks`` key::

         {"tasks": [{"id": "T1", "title": "..."}]}

    2. JSON array of task objects::

         [{"id": "T1", "title": "..."}, ...]

    3. Plain-text file: one task per line.  Lines starting with ``#`` or
       blank lines are ignored.  The line itself becomes the ``title``; the
       ``id`` is auto-assigned as ``T1``, ``T2``, ...

    Parameters
    ----------
    path:
        Filesystem path to the input file.
    """
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except OSError as exc:
        raise ParseError(f"Cannot read file '{path}': {exc}") from exc

    # Try JSON first
    stripped = raw.strip()
    if stripped.startswith(("{", "[")):
        return _parse_json(stripped, path)

    # Fall back to plain text
    return _parse_text(raw)


def _parse_json(raw: str, path: str) -> List[Dict]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ParseError(f"Invalid JSON in '{path}': {exc}") from exc

    if isinstance(data, list):
        tasks = data
    elif isinstance(data, dict):
        tasks = data.get("tasks")
        if tasks is None:
            raise ParseError(
                f"JSON object in '{path}' has no 'tasks' key. "
                "Expected {{\"tasks\": [...]}}"
            )
    else:
        raise ParseError(f"Unexpected JSON root type in '{path}': {type(data)}")

    if not isinstance(tasks, list):
        raise ParseError(f"'tasks' in '{path}' must be a JSON array.")

    # Ensure minimal keys
    validated: List[Dict] = []
    for i, t in enumerate(tasks):
        if not isinstance(t, dict):
            raise ParseError(
                f"Task at index {i} in '{path}' is not a JSON object."
            )
        if "title" not in t:
            raise ParseError(
                f"Task at index {i} in '{path}' is missing the 'title' key."
            )
        if "id" not in t:
            t = dict(t, id=f"T{i + 1}")
        validated.append(t)

    return validated


def _parse_text(raw: str) -> List[Dict]:
    tasks: List[Dict] = []
    counter = 1
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        tasks.append({"id": f"T{counter}", "title": line, "description": ""})
        counter += 1
    if not tasks:
        raise ParseError("The input file contains no tasks.")
    return tasks
