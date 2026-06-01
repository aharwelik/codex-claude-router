"""Output formatters: human-readable table and machine-readable JSON."""
from __future__ import annotations

import json
from collections import Counter
from typing import List

from .scorer import Lane, RoutingResult


# Column widths for the routing table
_W_ID = 12
_W_LANE = 14
_W_CONF = 6
_W_RATIONALE = 60


def _truncate(text: str, width: int) -> str:
    if len(text) <= width:
        return text
    return text[: width - 3] + "..."


def format_table(results: List[RoutingResult]) -> str:
    """Return a human-readable routing table string."""
    header = (
        f"{'ID':<{_W_ID}}  {'LANE':<{_W_LANE}}  {'CONF':>{_W_CONF}}  RATIONALE"
    )
    sep = "-" * (len(header) + 20)

    lines = [sep, header, sep]

    for r in results:
        conf_str = f"{r.confidence:.2f}"
        # Condense rationale to first sentence for the table
        short_rationale = r.rationale.split(".")[0] + "."
        lines.append(
            f"{_truncate(r.task_id, _W_ID):<{_W_ID}}  "
            f"{r.lane.value:<{_W_LANE}}  "
            f"{conf_str:>{_W_CONF}}  "
            f"{_truncate(short_rationale, _W_RATIONALE)}"
        )

    lines.append(sep)
    lines.append(_summary(results))
    return "\n".join(lines)


def _summary(results: List[RoutingResult]) -> str:
    counts = Counter(r.lane.value for r in results)
    parts = [f"{lane}: {n}" for lane, n in sorted(counts.items())]
    total = len(results)
    return f"Summary ({total} task(s)):  " + "  |  ".join(parts)


def format_json(results: List[RoutingResult]) -> str:
    """Return a JSON string representing the routing results."""
    payload = {
        "tasks": [
            {
                "id": r.task_id,
                "lane": r.lane.value,
                "confidence": r.confidence,
                "rationale": r.rationale,
                "signals": {
                    "depth": r.signals_depth,
                    "volume": r.signals_volume,
                    "review": r.signals_review,
                },
            }
            for r in results
        ],
        "summary": {
            lane.value: sum(1 for r in results if r.lane == lane)
            for lane in Lane
        },
    }
    return json.dumps(payload, indent=2)
