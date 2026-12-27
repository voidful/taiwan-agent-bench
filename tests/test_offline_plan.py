import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import benchmark
import preflight_env
from lib_plan import select_tasks
from lib_tasks import TaskLoader


class OfflinePlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.loader = TaskLoader(ROOT / "tasks_tw")
        cls.tasks = cls.loader.load_all_tasks()

    def test_preflight_matches_runner(self):
        for suite, count in (("all", 181), ("tw-only", 38), ("shared", 143),
                             ("automated-only", None), ("coding+research", None)):
            with self.subTest(suite=suite):
                selected = select_tasks(self.tasks, suite, self.loader.category_map)
                self.assertEqual(selected, preflight_env.filter_suite(self.tasks, suite))
                if count:
                    self.assertEqual(len(selected), count)
                if suite == "automated-only":
                    self.assertTrue(all(t.grading_type == "automated" for t in selected))

    def test_core_requires_an_explicit_list(self):
        self.assertEqual(len(select_tasks(self.tasks, "all", core_ids=self.loader.core_tasks)), 20)
        with self.assertRaises(ValueError):
            select_tasks(self.tasks, "all", core_ids=[])

    def test_reject_missing_duplicate_and_empty(self):
        for suite in ("not_real,task_weather", "task_weather,task_weather", "", "task_weather,"):
            with self.subTest(suite=suite), self.assertRaises(ValueError):
                select_tasks(self.tasks, suite)

    def plan(self, *argv):
        with patch.object(sys, "argv", ["benchmark.py", "--plan", "--json", "--region", "TW",
                                        "--trials", "3", *argv]), \
                patch.object(benchmark, "ensure_agent_exists", side_effect=AssertionError), \
                patch.object(benchmark, "validate_openrouter_model", side_effect=AssertionError), \
                patch.object(benchmark, "init_axiom", side_effect=AssertionError), \
                patch.object(benchmark, "set_judge_cache_dir", side_effect=AssertionError), \
                redirect_stdout(StringIO()) as output:
            benchmark.main()
            return json.loads(output.getvalue())

    def test_offline_scores(self):
        path = ROOT / "examples" / "tw_trials.json"
        suite = ",".join(json.loads(path.read_text(encoding="utf-8")))
        plan = self.plan("--suite", suite, "--trial-file", str(path))
        self.assertEqual(plan["language"], "tw")
        self.assertEqual(plan["total_runs"], 9)
        self.assertAlmostEqual(plan["passk"]["pass_at_k_rate"], 2 / 3, places=6)
        self.assertAlmostEqual(plan["passk"]["pass_k_rate"], 1 / 3, places=6)
        tasks = plan["passk"]["per_task"]
        self.assertEqual(tasks["task_subway_navigation"]["pass_flags"], [True, True, False])
        self.assertEqual(tasks["task_ux_interview_thematic_analysis"]["num_passed"], 0)

    def test_orphan_scores_and_ungraded_runs_cannot_pass(self):
        rows = [{"task_id": "a", "status": "success"}, {"task_id": "b", "status": "success"},
                {"task_id": "b", "status": "success"}]
        grades = {"a": {"runs": [{"score": 1}, {"score": 1}]}, "b": {"runs": [{"score": 1}]}}
        actual = benchmark._compute_passk(rows, grades, {}, 0)
        self.assertEqual(actual["pass_k_rate"], 0)
        for task in ("a", "b"):
            self.assertEqual(actual["per_task"][task]["pass_flags"], [True, False])

    def test_invalid_files(self):
        good = {"score": 1.0, "status": "success", "timed_out": False}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "scores.json"
            for bad in ([], [good] * 2, [good, good, {}], [dict(good, score=True)] * 3,
                        [dict(good, timed_out="false")] * 3, [dict(good, score=float("nan"))] * 3):
                path.write_text(json.dumps({"task_weather": bad}), encoding="utf-8")
                with self.subTest(bad=bad), self.assertRaises(SystemExit):
                    self.plan("--suite", "task_weather", "--trial-file", str(path))
