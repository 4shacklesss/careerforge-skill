"""Real, bounded observations rather than model-assigned scores."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import unittest

from skills.careerforge.scripts import lab


class LabTests(unittest.TestCase):
    def test_sqlite_visible_rows_do_not_follow_number_of_successful_statements(self):
        short, guard, duplicate, seats = [lab.run_case("batch-" + str(i), 0) for i in range(1, 5)]
        self.assertEqual(short["trace"]["affected"], [1, 1])
        self.assertEqual(short["trace"]["visible_ids"], [1, 2])
        self.assertEqual(short["observed"], 2)
        self.assertFalse(short["matched"])
        self.assertEqual(guard["trace"]["affected"], [1, 1])
        self.assertEqual(guard["trace"]["error"], "ValueError")
        self.assertEqual(duplicate["trace"]["error"], "IntegrityError")
        for rollback in (guard, duplicate):
            self.assertTrue(rollback["matched"])
            self.assertEqual(rollback["trace"]["visible_ids"], [])
        self.assertEqual(seats["trace"]["affected"], [1, 0])
        self.assertEqual(seats["trace"]["visible_ids"], [41])
        self.assertIsNone(seats["trace"]["error"])

    def test_distinct_cache_keys_and_invalidation(self):
        ordinary, removed, changed = [lab.run_case("cache-" + str(i), None) for i in range(1, 4)]
        self.assertEqual(ordinary["trace"]["source_reads"], [15])
        self.assertEqual(removed["trace"]["source_reads"], [15, 23])
        self.assertEqual(changed["trace"]["source_after"], 6)
        self.assertEqual(changed["observed"], 4)
        self.assertIsNone(changed["matched"])

    def test_idempotence_checks_effects_and_keys_individually(self):
        unguarded, guarded, wrong_key = [lab.run_case("retry-" + str(i), 1) for i in range(1, 4)]
        self.assertEqual([x["observed"] for x in (unguarded, guarded, wrong_key)], [2, 1, 2])
        self.assertEqual(unguarded["trace"]["attempts"][1], {"inserted": 0, "key": 7, "queued": True})
        self.assertEqual(guarded["trace"]["attempts"][1], {"inserted": 0, "key": 7, "queued": False})
        self.assertEqual(wrong_key["trace"]["attempts"][1], {"inserted": 1, "key": 32, "queued": True})

    def test_response_order_and_threshold_boundaries(self):
        for case, expected in (("ui-1", [14, 9]), ("ui-2", [14, 14]), ("ui-3", [5, 5])):
            got = lab.run_case(case, expected[-1])
            self.assertEqual([e["displayed"] for e in got["trace"]["steps"]], expected)
            self.assertTrue(got["matched"])
        self.assertEqual(lab.run_case("eval-1", 2)["trace"]["choices"], [1, 1, 0, 0, 1])
        self.assertEqual(lab.run_case("eval-2", 0)["observed"], 0)
        result = lab.run_case("eval-3", 7)
        self.assertTrue(result["matched"])
        self.assertEqual((result["trace"]["false_positives"], result["trace"]["false_negatives"]), (1, 1))

    def test_allowlisted_cases_are_isolated_across_runs(self):
        with ThreadPoolExecutor(4) as pool:
            for name, returned in zip(lab.CASES, pool.map(lambda key: lab.run_case(key, 1), lab.CASES)):
                self.assertEqual(returned, lab.run_case(name, 1))
                self.assertEqual(returned["library"], lab.VERSION)
                self.assertNotIn("observed", lab.describe(name))
                self.assertEqual(lab.read_observation(name, 1, returned), returned)
        for invalid in ("batch-99", "../lab.py", "SELECT 1", "https://example.org", None, []):
            with self.assertRaises(ValueError):
                lab.run_case(invalid, 0)
        for invalid in (True, {}, 3.2, 1_000_001, "1"):
            with self.assertRaises(ValueError):
                lab.run_case("batch-1", invalid)

    def test_cli_separates_question_prediction_and_demo(self):
        script = Path(lab.__file__).resolve()
        def call(*arguments):
            return subprocess.run([sys.executable, "-B", str(script), *arguments],
                                  capture_output=True, timeout=10)
        ask = call("ask", "retry-3")
        self.assertEqual(ask.stdout.decode("utf-8").strip(), lab.question("retry-3"))
        self.assertNotEqual(call("run", "retry-3").returncode, 0)
        self.assertNotEqual(call("run", "retry-3", "--predict", "2", "--demo").returncode, 0)
        self.assertTrue(json.loads(call("run", "retry-3", "--predict", "2").stdout)["matched"])
        self.assertIsNone(json.loads(call("run", "retry-3", "--demo").stdout)["matched"])
