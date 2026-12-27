"""Durable local history, deterministic restoration, private paths and atomic batches."""

from concurrent.futures import ThreadPoolExecutor
import copy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from skills.careerforge.scripts import journal, lab


START = {"type": "start", "id": "demo", "level": 3, "case": "batch-1"}
ANSWER = {"type": "answer", "id": "demo", "quote": "  It rolls back.\n零行。", "prediction": 0}
HELP = {"type": "help", "id": "demo", "kind": "counterexample", "text": "What raised the exception?"}
CORRECTION = {"type": "correction", "id": "demo", "attempt": 1, "cause": "Assumed a count check",
              "revision": "Explicit guard", "evidence": "batch-1 SELECT returned two rows", "confirmed": True}


class JournalTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.book = self.home / "private #1" / "练习本.sqlite3"
        self.backup = self.home / "private.journal.json"
        self.other = self.home / "other.sqlite3"

    def test_read_only_summary_and_invalid_batch_do_not_create_a_book(self):
        view, records = journal.read_book(self.book)
        self.assertEqual(view.summary()["sessions"], 0)
        self.assertFalse(records)
        with self.assertRaises(ValueError):
            journal.append_events(self.book, [START, dict(ANSWER, prediction=None)])
        self.assertFalse(self.book.parent.exists())
        with self.assertRaises(ValueError):
            journal.export_book(self.book, self.backup)
        self.assertFalse(self.backup.exists())

    def test_atomic_bad_batch_keeps_prior_events(self):
        journal.append_events(self.book, START)
        before = journal.read_book(self.book)[1]
        for events in ([ANSWER, dict(CORRECTION, confirmed=False)], [HELP, START], [], [HELP] * 65):
            with self.assertRaises(ValueError):
                journal.append_events(self.book, events)
            self.assertEqual(journal.read_book(self.book)[1], before)

    def test_private_export_is_exclusive_restore_is_lossless_and_empty_only(self):
        journal.append_events(self.book, [START, ANSWER, HELP, CORRECTION])
        journal.append_events(self.book, dict(ANSWER, prediction=2, quote="Now I understand."))
        before = journal.read_book(self.book)
        self.assertEqual(journal.export_book(self.book, self.backup), {"exported": 5})
        raw = self.backup.read_bytes()
        self.assertNotIn(str(self.book).encode(), raw)
        self.assertEqual(journal.import_book(self.other, self.backup), {"imported": 5})
        after = journal.read_book(self.other)
        self.assertEqual(after[0].summary(), before[0].summary())
        self.assertEqual(after[0].mistakes[0]["original"]["quote"], ANSWER["quote"])
        self.assertEqual(after[1], before[1])
        with self.assertRaises(ValueError):
            journal.export_book(self.other, self.backup)
        with self.assertRaises(ValueError):
            journal.import_book(self.other, self.backup)
        self.assertEqual(self.backup.read_bytes(), raw)
        self.assertEqual(journal.read_book(self.other)[1], after[1])

    def test_first_observation_is_saved_once_reads_never_rerun_labs(self):
        with patch.object(lab, "run_case", wraps=lab.run_case) as run:
            journal.append_events(self.book, [START, ANSWER])
            state, records = journal.read_book(self.book)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(records[0]["proof"], lab.describe("batch-1"))
            self.assertEqual(records[1]["proof"]["observed"], 2)
            self.assertEqual(records[1]["proof"]["trace"]["visible_ids"], [1, 2])
            self.assertEqual(records[1]["proof"]["library"], lab.VERSION)
            self.assertEqual(state.sessions["demo"]["attempts"][0]["experiment"], records[1]["proof"])
            journal.append_events(self.book, HELP)
            journal.export_book(self.book, self.backup)
            self.assertEqual(run.call_count, 1)
            journal.import_book(self.other, self.backup)
            self.assertEqual(run.call_count, 2)
            journal.read_book(self.other)
            self.assertEqual(run.call_count, 2)
        changed = lab.Case("transactions", "inventory", "Modified historical wording")
        with patch.dict(lab.CASES, {"batch-1": changed}), self.assertRaises(ValueError):
            journal.read_book(self.book)
        with patch.object(lab, "VERSION", "unrelated"), self.assertRaises(ValueError):
            journal.read_book(self.book)

    def test_import_rejects_altered_question_or_observation_and_malformed_entries(self):
        journal.append_events(self.book, [START, ANSWER, HELP])
        journal.export_book(self.book, self.backup)
        original = json.loads(self.backup.read_bytes())
        for change in (
            lambda a: a[0].pop("proof"),
            lambda a: a[0]["proof"].update(library="careerforge.lab.v0"),
            lambda a: a[0]["proof"].update(question="Adapted question"),
            lambda a: a[1].pop("proof"),
            lambda a: a[1]["proof"].update(observed=0, matched=True),
            lambda a: a[1]["proof"].update(observed=False),
            lambda a: a[1]["proof"]["trace"].update(visible_ids=[1]),
            lambda a: a[2].update(proof={}),
            lambda a: a[2].update(at="1999-02-29T00:00:00Z"),
            lambda a: a[2]["event"].update(type="script"),
            lambda a: a[2]["event"].update(assisted=False),
        ):
            sample = copy.deepcopy(original)
            change(sample["entries"])
            self.backup.write_text(json.dumps(sample), encoding="utf-8")
            with self.assertRaises(ValueError):
                journal.import_book(self.other, self.backup)
            self.assertFalse(self.other.exists())
        for raw in (b'{"format":1,"format":2}', b'{"entries":[]}', b"\xff", b"[" * 1500):
            self.backup.write_bytes(raw)
            with self.assertRaises(ValueError):
                journal.import_book(self.other, self.backup)
            self.assertFalse(self.other.exists())

    def test_new_user_cannot_supply_lab_trajectory(self):
        with self.assertRaises(ValueError):
            journal.append_events(self.book, [START, dict(ANSWER, experiment={"matched": True})])
        self.assertFalse(self.book.exists())

    def test_order_prediction_survives_export_without_grading_other_observables(self):
        journal.append_events(self.book, [
            dict(START, case="order-1"),
            dict(ANSWER, quote="Two rows in orders.", prediction=2),
            dict(START, case="retry-1", id="notifications"),
        ])
        journal.export_book(self.book, self.backup)
        journal.import_book(self.other, self.backup)
        view, records = journal.read_book(self.other)
        self.assertEqual(records[1]["proof"]["trace"]["metric"], "order_rows")
        self.assertEqual(records[1]["proof"]["trace"]["select_count"], 2)
        self.assertEqual(view.summary()["lab"]["independent"], {"predictions": 1, "matched": 1})
        self.assertEqual(view.summary()["first"]["pending"], 1)
        self.assertEqual(view.sessions["notifications"]["attempts"], [])
        self.assertEqual(view.next_case("demo")["case"], "retry-3")
        with self.assertRaises(ValueError):
            journal.append_events(self.other, dict(START, case="order-2", id="same", transferOf="demo"))

    def test_journal_never_claims_an_existing_unrelated_database(self):
        db = sqlite3.connect(self.other)
        try:
            db.execute("CREATE TABLE unrelated(key INTEGER PRIMARY KEY)")
            db.execute("INSERT INTO unrelated VALUES(13)")
            db.commit()
        finally:
            db.close()
        before = self.other.read_bytes()
        with self.assertRaises(ValueError):
            journal.append_events(self.other, START)
        self.assertEqual(self.other.read_bytes(), before)

    def test_guard_private_destinations_and_links(self):
        repo = self.home / "repo"
        (repo / ".git").mkdir(parents=True)
        for path in (repo / "wrong.sqlite3", self.home / "notes.txt", self.home):
            with self.assertRaises(ValueError):
                journal.append_events(path, START)
        journal.append_events(self.book, START)
        for dest in (repo / "data.journal.json", self.home / "personal.json"):
            with self.assertRaises(ValueError):
                journal.export_book(self.book, dest)
            self.assertFalse(dest.exists())
        try:
            self.other.hardlink_to(self.book)
        except OSError:
            return
        with self.assertRaises(ValueError):
            journal.append_events(self.other, ANSWER)

    def test_concurrent_append_operations_keep_both_events(self):
        journal.append_events(self.book, START)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda i: journal.append_events(self.book, dict(HELP, text=str(i))), (1, 2)))
        self.assertEqual(len(results), 2)
        self.assertEqual({r["text"] for r in journal.read_book(self.book)[0].sessions["demo"]["help"]}, {"1", "2"})

    def test_cli_uses_private_stdin_and_bounded_read_views(self):
        def call(*args, data=None, expect=0):
            command = [sys.executable, "-B", str(Path(journal.__file__)), "--book", str(self.book), *args]
            result = subprocess.run(command, input=data, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, expect, result.stderr)
            return result
        response = call("append", data=json.dumps([START, ANSWER, CORRECTION], ensure_ascii=False).encode())
        self.assertNotIn(ANSWER["quote"].encode(), response.stdout)
        stats = json.loads(call("summary").stdout)
        self.assertEqual(stats["confirmedCorrections"], 1)
        self.assertNotIn("demo", json.dumps(stats))
        next_case = json.loads(call("next", "demo").stdout)
        self.assertNotIn("observed", next_case)
        record = json.loads(call("show", "demo").stdout)["session"]
        self.assertEqual(record["attempts"][0]["quote"], ANSWER["quote"])
        self.assertEqual(json.loads(call("mistakes", "--limit", "1").stdout)[0]["correction"], CORRECTION)
        error = call("append", data=b'{"type":"DO NOT ECHO","id":"demo"}', expect=2)
        self.assertNotIn(b"DO NOT ECHO", error.stderr)
        self.assertFalse(error.stdout)
