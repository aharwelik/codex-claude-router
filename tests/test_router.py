"""Unit tests for the codex-claude-router package.

Run from the repo root:
    python -m unittest discover -s tests -p 'test_*.py' -v
"""
import json
import os
import sys
import tempfile
import unittest

# Ensure the repo root is on sys.path so ``import router`` works regardless
# of where the test runner is invoked.
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from router.scorer import Lane, RoutingResult, score_task
from router.planner import plan_backlog
from router.formatter import format_json, format_table
from router.io_utils import load_backlog, ParseError


class TestVolumeTasks(unittest.TestCase):
    """Clearly volume-signal tasks must route to codex-volume."""

    def test_docstring_task(self):
        result = score_task("T1", "Add docstrings to all public functions", "repetitive boilerplate pass")
        self.assertEqual(result.lane, Lane.CODEX_VOLUME)
        self.assertGreater(result.confidence, 0.5)

    def test_rename_task(self):
        result = score_task("T2", "Rename UserRecord to UserEntity across codebase", "bulk codemod rename")
        self.assertEqual(result.lane, Lane.CODEX_VOLUME)
        self.assertGreater(result.confidence, 0.5)

    def test_lint_format_task(self):
        result = score_task("T3", "Format and lint all files", "fix whitespace, trailing newlines, import order")
        self.assertEqual(result.lane, Lane.CODEX_VOLUME)
        self.assertGreater(result.confidence, 0.4)

    def test_scaffold_tests(self):
        result = score_task("T4", "Generate test stubs for billing module", "scaffold boilerplate fixture stubs")
        self.assertEqual(result.lane, Lane.CODEX_VOLUME)

    def test_changelog_typo(self):
        result = score_task("T5", "Fix changelog typo and whitespace", "trailing whitespace, typo corrections")
        self.assertEqual(result.lane, Lane.CODEX_VOLUME)


class TestReviewTasks(unittest.TestCase):
    """Clearly review-signal tasks must route to codex-review."""

    def test_code_review_task(self):
        result = score_task("R1", "Review PR #247 payment service", "code review, find bugs, check edge cases")
        self.assertEqual(result.lane, Lane.CODEX_REVIEW)
        self.assertGreater(result.confidence, 0.6)

    def test_audit_task(self):
        result = score_task("R2", "Audit the session management middleware", "verify correctness, scan for logical errors")
        self.assertEqual(result.lane, Lane.CODEX_REVIEW)

    def test_verify_diff_task(self):
        result = score_task("R3", "Verify diff before merge", "lint PR, spot-check, find bugs in the diff")
        self.assertEqual(result.lane, Lane.CODEX_REVIEW)
        self.assertGreater(result.confidence, 0.5)

    def test_edge_case_review(self):
        result = score_task("R4", "Check edge cases in pagination logic", "review the pagination code for edge case bugs")
        self.assertEqual(result.lane, Lane.CODEX_REVIEW)


class TestDepthTasks(unittest.TestCase):
    """Architecture/refactor tasks must route to claude-depth."""

    def test_architecture_task(self):
        result = score_task("D1", "Redesign notification architecture", "multi-file cross-cutting concern, complex refactor")
        self.assertEqual(result.lane, Lane.CLAUDE_DEPTH)
        self.assertGreater(result.confidence, 0.6)

    def test_concurrency_task(self):
        result = score_task("D2", "Investigate race condition in job queue", "concurrency, deadlock, root cause analysis")
        self.assertEqual(result.lane, Lane.CLAUDE_DEPTH)
        self.assertGreater(result.confidence, 0.7)

    def test_security_task(self):
        result = score_task("D3", "Harden authentication and session management", "security, auth, token encryption")
        self.assertEqual(result.lane, Lane.CLAUDE_DEPTH)
        self.assertGreater(result.confidence, 0.7)

    def test_schema_migration_task(self):
        result = score_task("D4", "Design schema change for multi-tenant migration", "schema change, data model, architecture")
        self.assertEqual(result.lane, Lane.CLAUDE_DEPTH)

    def test_performance_investigation(self):
        result = score_task("D5", "Investigate performance bottleneck", "optimize the slow query path, root cause unknown")
        self.assertEqual(result.lane, Lane.CLAUDE_DEPTH)


class TestAmbiguousDefault(unittest.TestCase):
    """Ambiguous or empty tasks must default to claude-depth with low confidence."""

    def test_single_word_defaults_to_depth(self):
        result = score_task("A1", "stuff", "")
        self.assertEqual(result.lane, Lane.CLAUDE_DEPTH)
        self.assertLess(result.confidence, 0.3)

    def test_empty_title_defaults_to_depth(self):
        result = score_task("A2", "", "")
        self.assertEqual(result.lane, Lane.CLAUDE_DEPTH)
        self.assertLess(result.confidence, 0.3)

    def test_generic_task_defaults_to_depth(self):
        result = score_task("A3", "Update the thing", "")
        self.assertEqual(result.lane, Lane.CLAUDE_DEPTH)

    def test_ambiguous_rationale_mentions_blast_radius(self):
        result = score_task("A4", "xyz", "")
        self.assertIn("blast-radius", result.rationale.lower())

    def test_low_confidence_is_flagged(self):
        result = score_task("A5", "foo bar", "")
        self.assertLessEqual(result.confidence, 0.3)


class TestRoutingResultShape(unittest.TestCase):
    """RoutingResult must have the correct fields and types."""

    def _get_result(self) -> RoutingResult:
        return score_task("SH1", "Refactor auth module for new API design", "security, architecture, multi-file")

    def test_is_routing_result(self):
        r = self._get_result()
        self.assertIsInstance(r, RoutingResult)

    def test_lane_is_lane_enum(self):
        r = self._get_result()
        self.assertIsInstance(r.lane, Lane)

    def test_confidence_in_range(self):
        r = self._get_result()
        self.assertGreaterEqual(r.confidence, 0.0)
        self.assertLessEqual(r.confidence, 1.0)

    def test_rationale_is_str(self):
        r = self._get_result()
        self.assertIsInstance(r.rationale, str)
        self.assertGreater(len(r.rationale), 10)

    def test_signals_are_lists(self):
        r = self._get_result()
        self.assertIsInstance(r.signals_depth, list)
        self.assertIsInstance(r.signals_volume, list)
        self.assertIsInstance(r.signals_review, list)

    def test_task_id_preserved(self):
        r = score_task("MY-TASK-999", "rename boilerplate", "")
        self.assertEqual(r.task_id, "MY-TASK-999")


class TestJsonOutput(unittest.TestCase):
    """JSON output must have the correct schema."""

    def _routing_results(self):
        tasks = [
            {"id": "J1", "title": "Add docstrings", "description": "boilerplate"},
            {"id": "J2", "title": "Review PR", "description": "code review find bugs"},
            {"id": "J3", "title": "Redesign auth architecture", "description": "security refactor"},
        ]
        return plan_backlog(tasks)

    def test_json_is_valid(self):
        results = self._routing_results()
        raw = format_json(results)
        data = json.loads(raw)
        self.assertIn("tasks", data)
        self.assertIn("summary", data)

    def test_json_tasks_length(self):
        results = self._routing_results()
        data = json.loads(format_json(results))
        self.assertEqual(len(data["tasks"]), 3)

    def test_json_task_keys(self):
        results = self._routing_results()
        data = json.loads(format_json(results))
        task = data["tasks"][0]
        for key in ("id", "lane", "confidence", "rationale", "signals"):
            self.assertIn(key, task)

    def test_json_signals_keys(self):
        results = self._routing_results()
        data = json.loads(format_json(results))
        sigs = data["tasks"][0]["signals"]
        for key in ("depth", "volume", "review"):
            self.assertIn(key, sigs)

    def test_json_summary_has_all_lanes(self):
        results = self._routing_results()
        data = json.loads(format_json(results))
        summary = data["summary"]
        for lane_value in ("claude-depth", "codex-volume", "codex-review"):
            self.assertIn(lane_value, summary)

    def test_json_confidence_values_in_range(self):
        results = self._routing_results()
        data = json.loads(format_json(results))
        for task in data["tasks"]:
            conf = task["confidence"]
            self.assertGreaterEqual(conf, 0.0)
            self.assertLessEqual(conf, 1.0)


class TestPlanner(unittest.TestCase):
    """plan_backlog should process a list of task dicts."""

    def test_returns_list(self):
        tasks = [{"id": "P1", "title": "scaffold boilerplate module", "description": ""}]
        results = plan_backlog(tasks)
        self.assertIsInstance(results, list)
        self.assertEqual(len(results), 1)

    def test_id_missing_defaults(self):
        tasks = [{"title": "refactor authentication architecture"}]
        results = plan_backlog(tasks)
        self.assertEqual(len(results), 1)
        self.assertIsInstance(results[0].task_id, str)

    def test_empty_backlog(self):
        results = plan_backlog([])
        self.assertEqual(results, [])


class TestLoadBacklog(unittest.TestCase):
    """io_utils.load_backlog should parse JSON and plain-text inputs."""

    def _write_tmp(self, content: str, suffix: str = ".json") -> str:
        fh = tempfile.NamedTemporaryFile(
            mode="w", suffix=suffix, delete=False, encoding="utf-8"
        )
        fh.write(content)
        fh.close()
        return fh.name

    def test_json_object_format(self):
        path = self._write_tmp('{"tasks": [{"id": "X1", "title": "rename field"}]}')
        try:
            tasks = load_backlog(path)
            self.assertEqual(len(tasks), 1)
            self.assertEqual(tasks[0]["id"], "X1")
        finally:
            os.unlink(path)

    def test_json_array_format(self):
        path = self._write_tmp('[{"id": "Y1", "title": "lint PR"}]')
        try:
            tasks = load_backlog(path)
            self.assertEqual(tasks[0]["title"], "lint PR")
        finally:
            os.unlink(path)

    def test_plain_text_format(self):
        path = self._write_tmp("# comment\nAdd docstrings\nRename everything\n", suffix=".txt")
        try:
            tasks = load_backlog(path)
            self.assertEqual(len(tasks), 2)
            self.assertEqual(tasks[0]["title"], "Add docstrings")
            self.assertEqual(tasks[0]["id"], "T1")
        finally:
            os.unlink(path)

    def test_missing_file_raises_parse_error(self):
        with self.assertRaises(ParseError):
            load_backlog("/tmp/this-file-should-not-exist-abc123.json")

    def test_missing_title_raises_parse_error(self):
        path = self._write_tmp('[{"id": "Z1"}]')
        try:
            with self.assertRaises(ParseError):
                load_backlog(path)
        finally:
            os.unlink(path)


class TestFormatTable(unittest.TestCase):
    """format_table should produce a string with expected landmarks."""

    def test_output_contains_lane_values(self):
        results = plan_backlog([
            {"id": "FT1", "title": "bulk rename codemod", "description": ""},
            {"id": "FT2", "title": "review pull request find bugs", "description": ""},
        ])
        table = format_table(results)
        self.assertIn("codex-volume", table)
        self.assertIn("codex-review", table)

    def test_output_contains_summary_line(self):
        results = plan_backlog([{"id": "FT3", "title": "rename scaffold", "description": ""}])
        table = format_table(results)
        self.assertIn("Summary", table)

    def test_output_contains_task_id(self):
        results = plan_backlog([{"id": "MY-UNIQUE-ID", "title": "add docstrings", "description": ""}])
        table = format_table(results)
        self.assertIn("MY-UNIQUE-ID", table)


class TestNoEmojiInOutput(unittest.TestCase):
    """No output produced by the router should contain emoji code points."""

    def _is_emoji(self, cp: int) -> bool:
        RANGES = [
            (0x1F300, 0x1FAFF),
            (0x1F000, 0x1F0FF),
            (0x2600, 0x27BF),
            (0x2B00, 0x2BFF),
            (0xFE00, 0xFE0F),
            (0x1F1E6, 0x1F1FF),
        ]
        return any(lo <= cp <= hi for lo, hi in RANGES)

    def _has_emoji(self, text: str) -> bool:
        return any(self._is_emoji(ord(c)) for c in text)

    def test_table_output_no_emoji(self):
        results = plan_backlog([
            {"id": "E1", "title": "add boilerplate", "description": ""},
            {"id": "E2", "title": "code review PR", "description": ""},
            {"id": "E3", "title": "refactor architecture", "description": ""},
        ])
        self.assertFalse(self._has_emoji(format_table(results)))

    def test_json_output_no_emoji(self):
        results = plan_backlog([{"id": "E4", "title": "investigate race condition", "description": ""}])
        self.assertFalse(self._has_emoji(format_json(results)))


if __name__ == "__main__":
    unittest.main()
