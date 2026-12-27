"""The frozen judgment has a narrow contract. Other sync effects require separate evidence."""

from contextlib import closing
from datetime import date
import hashlib
import inspect
import sqlite3
import unittest

from skills.careerforge.scripts import lab, volume
from skills.careerforge.scripts.practice import Practice


class VolumeTests(unittest.TestCase):
    def test_frozen_source_matches_reviewed_function(self):
        # LF-normalized lines 77 through 98 of forge/changes.py at the pinned revision.
        self.assertEqual(volume.REVISION, "064758f9d5ed407a84142ed8877da932cb3c973f")
        self.assertEqual(volume.SOURCE, "forge/changes.py:77-98")
        block = inspect.getsource(volume.check).replace("\r\n", "\n").encode()
        self.assertEqual(hashlib.sha256(block).hexdigest(),
                         "5d569c187fb28555f57010869256715f4eb43d700788f7b6e600ab85aec9d229")

    def test_threshold_is_inclusive_and_uses_distinct_count(self):
        forbidden, permitted = [lab.run_case(case, 1) for case in ("feed-1", "feed-2")]
        a, b = (result["trace"]["steps"] for result in (forbidden, permitted))
        self.assertEqual(a[0], b[0])
        self.assertEqual(a[-1], {"day": "2026-12-08", "seen": 5, "allowed": False, "reference": 20})
        self.assertEqual(b[-1], {"day": "2026-12-08", "seen": 6, "allowed": True, "reference": None})
        self.assertFalse(forbidden["matched"])
        self.assertTrue(permitted["matched"])
        for result in (forbidden, permitted):
            self.assertEqual(result["trace"]["revision"], volume.REVISION)
            self.assertEqual(result["trace"]["source"], volume.SOURCE)

    def test_same_day_retry_and_later_day_have_different_bases(self):
        same, later = (volume.observe(name)[1]["steps"] for name in ("feed-3", "feed-4"))
        self.assertEqual(same[:2], later[:2])
        self.assertEqual([date.fromisoformat(step["day"]).weekday() for step in same], [0, 1, 1])
        self.assertEqual([date.fromisoformat(step["day"]).weekday() for step in later], [0, 1, 2])
        self.assertEqual([x["allowed"] for x in same], [True, False, False])
        self.assertEqual([x["allowed"] for x in later], [True, False, True])
        self.assertEqual([x["reference"] for x in same], [None, 20, 20])
        self.assertEqual([x["reference"] for x in later], [None, 20, None])

    def test_fixed_run_error_and_other_board_do_not_supply_a_baseline(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(volume._SCHEMA)
            db.executemany("INSERT INTO runs VALUES(?,?)", [(i, "2026-12-08") for i in range(1, 5)])
            self.assertTrue(volume.check(db, None, "test", count=1))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM checks").fetchone()[0], 0)
            self.assertTrue(volume.check(db, 1, "test", count=20, matches=1))
            self.assertTrue(volume.check(db, 2, "other", count=3))
            self.assertFalse(volume.check(db, 3, "test", count=0, error="TimeoutError"))
            self.assertFalse(volume.check(db, 4, "test", count=5, matches=5))
            self.assertEqual(db.execute("SELECT * FROM volume_drops").fetchall(), [(4, "test", 20)])

    def test_transfer_changes_business_context_and_active_threshold(self):
        practice = Practice()
        practice.apply({"type": "start", "id": "sync", "level": 4, "mode": "project",
                        "topic": "absence-evidence", "scenario": "job listings",
                        "question": "How can this scan change the two records?"})
        practice.apply({"type": "answer", "id": "sync", "quote": "Look at each new ID first."})
        fresh = practice.next_case("sync")
        self.assertEqual(fresh["case"], "feed-5")
        self.assertNotIn("observed", fresh)
        self.assertEqual(volume.observe("feed-5")[0], 1)
        self.assertEqual([step["seen"] for step in volume.observe("feed-5")[1]["steps"]], [19, 4])
        practice.apply({"type": "start", "id": "warehouse", "case": fresh["case"], "level": 4,
                        "transferOf": fresh["transferOf"]})
        practice.apply({"type": "answer", "id": "warehouse", "quote": "Yes, below 20.", "prediction": 1})
        self.assertEqual(practice.summary()["lab"]["independentTransfer"], {"matched": 1, "predictions": 1})

    def test_only_reviewed_fixture_names_are_accepted(self):
        for value in ("20", "../other", "feed-0", "feed-6", {}, None, False):
            with self.assertRaises(ValueError):
                volume.observe(value)
        for value in (-1, 2, 15, True):
            with self.assertRaises(ValueError):
                lab.run_case("feed-1", value)
