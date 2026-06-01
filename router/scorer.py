"""Deterministic, keyword-based scorer that routes a task to a routing lane.

No network calls, no LLM calls.  Every decision is reproducible given the
same input text.

Lanes
-----
claude-depth  -- complex reasoning: architecture, refactors, security, subtle bugs
codex-volume  -- high-throughput / boilerplate: renames, lint, docstrings, scaffolding
codex-review  -- code review: finding bugs, audits, diff checks

Default (no signals fire)
--------------------------
Route to claude-depth with low confidence.  Ambiguous scope is higher blast-radius
than it looks; the deeper model plus tighter review is the safe fail.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Tuple


class Lane(str, Enum):
    CLAUDE_DEPTH = "claude-depth"
    CODEX_VOLUME = "codex-volume"
    CODEX_REVIEW = "codex-review"


# ---------------------------------------------------------------------------
# Signal tables
# ---------------------------------------------------------------------------
# Each entry is (pattern_string, weight).  Patterns are compiled with
# re.IGNORECASE and matched against the combined "title + description" text.
# Whole-word matching is used where the keyword is a standalone English word;
# substring matching is used for prefixes/compounds (e.g. "auth" covers
# "authentication", "authorize").
# ---------------------------------------------------------------------------

_DEPTH_SIGNALS: List[Tuple[str, float, str]] = [
    (r"\barchitect(?:ure|ural)?\b", 0.9, "architecture"),
    (r"\bdesign\b", 0.7, "design"),
    (r"\brefactor\b", 0.85, "refactor"),
    (r"\bredesign\b", 0.85, "redesign"),
    (r"\bconcurrenc(?:y|ies)\b", 0.9, "concurrency"),
    (r"\brace\s+condition\b", 0.95, "race condition"),
    (r"\bdeadlock\b", 0.9, "deadlock"),
    (r"\bsecurity\b", 0.9, "security"),
    (r"\bauth(?:entication|orization|oriz)?\b", 0.85, "auth"),
    (r"\bmigration\b", 0.8, "migration"),
    (r"\bperformance\b", 0.75, "performance"),
    (r"\boptimiz(?:e|ation)\b", 0.7, "optimize"),
    (r"\binvestigat(?:e|ion)\b", 0.8, "investigate"),
    (r"\broot\s+cause\b", 0.9, "root cause"),
    (r"\bcross[- ]cutting\b", 0.85, "cross-cutting"),
    (r"\bschema\s+change\b", 0.9, "schema change"),
    (r"\bdata\s+model\b", 0.8, "data model"),
    (r"\bmodule\s+boundary\b", 0.8, "module boundary"),
    (r"\binterfac(?:e|es)\b", 0.6, "interface"),
    (r"\bapi\s+contract\b", 0.8, "api contract"),
    (r"\bcomplex\b", 0.65, "complex"),
    (r"\bsubtle\b", 0.7, "subtle"),
    (r"\bunclear\b", 0.7, "unclear"),
    (r"\bambiguous\b", 0.75, "ambiguous"),
    (r"\bscope\s+unclear\b", 0.8, "scope unclear"),
    (r"\bsplit\s+across\b", 0.75, "split across"),
    (r"\bmulti[- ]file\b", 0.8, "multi-file"),
    (r"\bsystem[- ]wide\b", 0.85, "system-wide"),
    (r"\bglobal\s+state\b", 0.8, "global state"),
    (r"\bthreat\s+model\b", 0.9, "threat model"),
    (r"\bvulnerabilit(?:y|ies)\b", 0.9, "vulnerability"),
    (r"\bencrypt(?:ion|ed)?\b", 0.85, "encryption"),
    (r"\btokens?\b", 0.5, "token"),
    (r"\bsession\s+management\b", 0.85, "session management"),
]

_VOLUME_SIGNALS: List[Tuple[str, float, str]] = [
    (r"\bboilerplate\b", 0.95, "boilerplate"),
    (r"\bscaffold\b", 0.9, "scaffold"),
    (r"\brename\b", 0.9, "rename"),
    (r"\bformat(?:ting)?\b", 0.85, "format"),
    (r"\blint\b", 0.85, "lint"),
    (r"\bdocstring\b", 0.9, "docstring"),
    (r"\badd\s+(?:missing\s+)?(?:type\s+)?(?:hints?|annotations?)\b", 0.8, "add type hints"),
    (r"\brepetitive\b", 0.9, "repetitive"),
    (r"\bcodemod\b", 0.95, "codemod"),
    (r"\bbulk\b", 0.9, "bulk"),
    (r"\btypo\b", 0.9, "typo"),
    (r"\bcomments?\b", 0.7, "comment"),
    (r"\bchangelog\b", 0.9, "changelog"),
    (r"\badd\s+tests?\s+for\b", 0.85, "add tests for"),
    (r"\bgenerate\s+tests?\b", 0.85, "generate tests"),
    (r"\bstub(?:s|bed)?\b", 0.8, "stub"),
    (r"\bmock(?:s|ed)?\b", 0.7, "mock"),
    (r"\bfixture(?:s)?\b", 0.7, "fixture"),
    (r"\bsort\b", 0.6, "sort"),
    (r"\bimport\s+order\b", 0.85, "import order"),
    (r"\bwhitespace\b", 0.9, "whitespace"),
    (r"\btrailing\b", 0.85, "trailing"),
    (r"\bcopy[- ]paste\b", 0.9, "copy-paste"),
    (r"\bauto[- ]?generat(?:e|ed|ion)\b", 0.85, "auto-generate"),
    (r"\btemplate\b", 0.7, "template"),
    (r"\bfill\s+in\b", 0.75, "fill in"),
]

_REVIEW_SIGNALS: List[Tuple[str, float, str]] = [
    (r"\breview\b", 0.9, "review"),
    (r"\baudit\b", 0.9, "audit"),
    (r"\bfind\s+bugs?\b", 0.95, "find bugs"),
    (r"\bcheck\b", 0.7, "check"),
    (r"\blint\s+pr\b", 0.9, "lint PR"),
    (r"\bverif(?:y|ication)\b", 0.8, "verify"),
    (r"\bverify\s+diff\b", 0.9, "verify diff"),
    (r"\bcode\s+review\b", 0.95, "code review"),
    (r"\bspot[- ]check\b", 0.85, "spot-check"),
    (r"\bpr\s+review\b", 0.95, "PR review"),
    (r"\bpull\s+request\s+review\b", 0.95, "pull request review"),
    (r"\bscan\s+for\b", 0.85, "scan for"),
    (r"\bwalk[- ]through\b", 0.8, "walkthrough"),
    (r"\binspect\b", 0.8, "inspect"),
    (r"\bqa\b", 0.75, "QA"),
    (r"\bquality\s+check\b", 0.8, "quality check"),
    (r"\bensure\s+correctness\b", 0.85, "ensure correctness"),
    (r"\blogicel\s+error\b", 0.9, "logical error"),
    (r"\blocial\s+error\b", 0.9, "logical error"),
    (r"\blogic(?:al)?\s+error\b", 0.9, "logical error"),
    (r"\bedge\s+case\b", 0.85, "edge case"),
]

# Pre-compile all patterns once at module load time.
# Each entry is (compiled_pattern, weight, label)
def _compile(table: List[Tuple[str, float, str]]):
    return [(re.compile(pat, re.IGNORECASE), w, label) for pat, w, label in table]

_DEPTH_RE = _compile(_DEPTH_SIGNALS)
_VOLUME_RE = _compile(_VOLUME_SIGNALS)
_REVIEW_RE = _compile(_REVIEW_SIGNALS)


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class SignalHit:
    """A single signal that fired during scoring."""
    label: str    # human-readable keyword, e.g. "race condition"
    weight: float


@dataclass
class LaneScore:
    total: float = 0.0
    hits: List[SignalHit] = field(default_factory=list)

    def add(self, label: str, weight: float) -> None:
        self.total += weight
        self.hits.append(SignalHit(label=label, weight=weight))


@dataclass
class RoutingResult:
    task_id: str
    lane: Lane
    confidence: float          # 0.0 - 1.0
    rationale: str
    signals_depth: List[str]
    signals_volume: List[str]
    signals_review: List[str]


# ---------------------------------------------------------------------------
# Core scoring logic
# ---------------------------------------------------------------------------

def _collect_scores(text: str) -> Tuple[LaneScore, LaneScore, LaneScore]:
    """Return (depth_score, volume_score, review_score) for the given text."""
    depth = LaneScore()
    volume = LaneScore()
    review = LaneScore()

    for pat, weight, label in _DEPTH_RE:
        if pat.search(text):
            depth.add(label, weight)

    for pat, weight, label in _VOLUME_RE:
        if pat.search(text):
            volume.add(label, weight)

    for pat, weight, label in _REVIEW_RE:
        if pat.search(text):
            review.add(label, weight)

    return depth, volume, review


def _normalize_confidence(raw_score: float) -> float:
    """Map a raw accumulated weight to a 0-1 confidence value.

    A single strong signal (~0.9) yields ~0.75 confidence.
    Two strong signals yield ~0.90+.
    Uses a saturation curve: conf = 1 - exp(-k * raw)
    """
    import math
    k = 1.8
    return round(min(1.0, 1.0 - math.exp(-k * raw_score)), 3)


def _build_rationale(
    lane: Lane,
    depth: LaneScore,
    volume: LaneScore,
    review: LaneScore,
    is_default: bool,
) -> Tuple[str, List[str], List[str], List[str]]:
    """Return (rationale_text, depth_signal_labels, volume_signal_labels, review_signal_labels)."""

    def _labels(score: LaneScore) -> List[str]:
        return [h.label for h in score.hits]

    d_labels = _labels(depth)
    v_labels = _labels(volume)
    r_labels = _labels(review)

    if is_default:
        rationale = (
            "No strong signals detected. Defaulting to claude-depth: ambiguous or "
            "unclear scope carries higher blast-radius and benefits from deeper "
            "reasoning before any code is written or merged."
        )
        return rationale, d_labels, v_labels, r_labels

    if lane == Lane.CLAUDE_DEPTH:
        fired = ", ".join(d_labels[:5])
        extras = f" (+{len(d_labels) - 5} more)" if len(d_labels) > 5 else ""
        rationale = (
            f"Depth signals fired: {fired}{extras}. "
            "This task involves architecture, subtle bugs, security, refactoring, "
            "or cross-cutting concerns where Claude Opus 4.8's reasoning depth "
            "reduces the risk of missing non-obvious interactions."
        )
    elif lane == Lane.CODEX_VOLUME:
        fired = ", ".join(v_labels[:5])
        extras = f" (+{len(v_labels) - 5} more)" if len(v_labels) > 5 else ""
        rationale = (
            f"Volume signals fired: {fired}{extras}. "
            "This is high-throughput / boilerplate work well-suited to Codex's "
            "speed and throughput advantages. Low blast-radius changes."
        )
    else:  # CODEX_REVIEW
        fired = ", ".join(r_labels[:5])
        extras = f" (+{len(r_labels) - 5} more)" if len(r_labels) > 5 else ""
        rationale = (
            f"Review signals fired: {fired}{extras}. "
            "Codex excels at catching logical errors, race conditions, and edge "
            "cases during code review -- use it as the first-pass reviewer."
        )

    return rationale, d_labels, v_labels, r_labels



# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def score_task(task_id: str, title: str, description: str = "") -> RoutingResult:
    """Route a single task and return a RoutingResult.

    Parameters
    ----------
    task_id:
        Caller-supplied identifier (used verbatim in output).
    title:
        Short task title.  Required.
    description:
        Optional longer description.  Combined with title for signal matching.
    """
    text = f"{title} {description}".strip()
    depth, volume, review = _collect_scores(text)

    # Determine winning lane
    scores = {
        Lane.CLAUDE_DEPTH: depth.total,
        Lane.CODEX_VOLUME: volume.total,
        Lane.CODEX_REVIEW: review.total,
    }

    best_lane = max(scores, key=lambda l: scores[l])
    best_score = scores[best_lane]

    is_default = best_score == 0.0
    if is_default:
        chosen_lane = Lane.CLAUDE_DEPTH
        confidence = 0.15  # low confidence flagged for the caller
    else:
        chosen_lane = best_lane
        confidence = _normalize_confidence(best_score)

    rationale, d_names, v_names, r_names = _build_rationale(
        chosen_lane, depth, volume, review, is_default
    )

    return RoutingResult(
        task_id=task_id,
        lane=chosen_lane,
        confidence=confidence,
        rationale=rationale,
        signals_depth=d_names,
        signals_volume=v_names,
        signals_review=r_names,
    )
