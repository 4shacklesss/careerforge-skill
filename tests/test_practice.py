"""Behavioural checks using actual learner turns, evidence, assistance and transfer."""

import unittest

from skills.careerforge.scripts.practice import Practice


START = {"type": "start", "mode": "project", "id": "one", "level": 3, "topic": "transactions",
         "scenario": "sync", "source": "sync.py:8", "question": "How do you know the batch is complete?"}
FIRST = {"type": "answer", "id": "one", "quote": "  I trust the transaction.\n就这样。 ",
         "reason": "成功就是完整。", "action": "只看了有没有异常。"}
HELP = {"type": "help", "id": "one", "kind": "counterexample", "text": "What if the input is short?"}
FIX = {"type": "correction", "id": "one", "attempt": 1, "confirmed": True, "cause": "混淆完整性与事务成功",
       "evidence": "batch-1 插入两条后正常提交。", "revision": "提交前校验输入集合。"}


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.p = Practice()

    def test_preserve_own_words_actions_and_confirmed_cause_after_revision(self):
        for event in (START, FIRST, HELP, dict(FIRST, quote="Add a check."), FIX):
            self.p.apply(event)
        note = self.p.mistakes[0]
        self.assertEqual(note["original"]["quote"], FIRST["quote"])
        self.assertEqual(note["original"]["reason"], FIRST["reason"])
        self.assertEqual(note["original"]["action"], FIRST["action"])
        self.assertEqual(note["correction"]["cause"], FIX["cause"])
        self.assertEqual(note["original"]["helpCount"], 0)
        self.assertEqual(self.p.sessions["one"]["attempts"][1]["helpCount"], 1)
        stats = self.p.summary()
        self.assertEqual(stats["first"]["independent"], 1)
        self.assertEqual(stats["revisions"], {"total": 1, "assisted": 1})
        self.assertEqual(stats["confirmedCorrections"], 1)
        self.assertEqual(sum(x["predictions"] for x in stats["lab"].values()), 0)

    def test_independent_self_correction_before_any_help(self):
        self.p.apply(START)
        self.p.apply(FIRST)
        self.p.apply(dict(FIRST, quote="I changed my mind before seeing a hint."))
        self.assertEqual(self.p.summary()["revisions"], {"total": 1, "assisted": 0})

    def test_only_confirmed_revisions_can_reference_existing_attempts(self):
        self.p.apply(START)
        with self.assertRaises(ValueError):
            self.p.apply(FIX)
        self.p.apply(FIRST)
        for invalid in (dict(FIX, confirmed=False), dict(FIX, confirmed=1), dict(FIX, evidence=" "),
                        dict(FIX, attempt=2), dict(FIX, attempt=True), dict(FIX, cause=[]),
                        dict(FIX, application="unknown")):
            with self.assertRaises(ValueError):
                self.p.apply(invalid)
        self.assertFalse(self.p.mistakes)
        self.p.apply(FIX)
        with self.assertRaises(ValueError):
            self.p.apply(FIX)

    def test_assisted_start_repeat_and_level_one_are_never_independent(self):
        for event in (dict(START, level=1), FIRST, dict(START, id="two", mode="star", question="What did you own?"),
                      dict(HELP, id="two", kind="hint"), dict(FIRST, id="two"), dict(START, id="three"),
                      dict(FIRST, id="three"), dict(START, id="waiting", mode="report", question="Which source?")):
            self.p.apply(event)
        self.assertEqual(self.p.summary()["first"], {"independent": 0, "assisted": 2, "repeat": 1, "pending": 1})

    def test_new_scenario_requires_prior_attempt_same_concept_and_unseen_prompt(self):
        self.p.apply(START)
        new = dict(START, id="two", scenario="reservations", question="What about a missing seat?", transferOf="one")
        with self.assertRaises(ValueError):
            self.p.apply(new)
        self.p.apply(FIRST)
        for bad in (dict(new, transferOf="who"), dict(new, topic="idempotency"), dict(new, scenario=" SYNC  "),
                    dict(new, question=START["question"].upper()), dict(new, id="one")):
            with self.assertRaises(ValueError):
                self.p.apply(bad)
        self.p.apply(new)
        self.p.apply(dict(FIRST, id="two"))
        self.assertEqual(self.p.summary()["transferFirst"]["independent"], 1)
        self.assertEqual(self.p.summary()["first"]["independent"], 2)
        with self.assertRaises(ValueError):
            self.p.apply(dict(new, id="three", question="A different question in the same context?"))

    def test_transfer_keeps_first_numeric_prediction_separate_from_retry_and_helps(self):
        self.p.apply({"type": "start", "id": "source", "case": "batch-1", "level": 3})
        self.p.apply({"type": "answer", "id": "source", "quote": "Two", "prediction": 2})
        next_case = self.p.next_case("source")
        self.assertEqual(next_case["case"], "batch-4")
        self.assertEqual(set(next_case), {"case", "question", "transferOf"})
        self.p.apply({"type": "start", "id": "transfer", "case": next_case["case"], "level": 4,
                      "transferOf": "source"})
        self.p.apply({"type": "answer", "id": "transfer", "quote": "None", "prediction": 0})
        self.p.apply({"type": "answer", "id": "transfer", "quote": "One", "prediction": 1})
        self.assertIsNone(self.p.next_case("source")["case"])
        self.assertEqual(self.p.summary()["lab"]["independentTransfer"], {"predictions": 1, "matched": 0})
        self.assertEqual(self.p.summary()["lab"]["revision"], {"predictions": 1, "matched": 1})
        self.assertTrue(self.p.sessions["transfer"]["attempts"][1]["assisted"])

    def test_revisiting_old_explanation_is_assistance_on_a_transfer(self):
        self.p.apply(START)
        self.p.apply(FIRST)
        self.p.apply({"type": "start", "id": "new", "case": "batch-4", "level": 5, "transferOf": "one"})
        self.p.apply({"type": "help", "id": "new", "kind": "review"})
        self.p.apply({"type": "answer", "id": "new", "quote": "One", "prediction": 1})
        self.assertEqual(self.p.summary()["transferFirst"]["assisted"], 1)
        self.assertEqual(self.p.summary()["lab"]["independentTransfer"]["predictions"], 0)

    def test_reject_unearned_scores_and_invalid_metadata(self):
        for bad in (True, [], {}, dict(START, level=False), dict(START, level=0), dict(START, level=6),
                    dict(START, id="../../"), dict(START, mode="apply"), dict(START, topic="\t"),
                    dict(START, question="x\u202ey"), dict(START, question="x" * 5001), FIRST, HELP):
            with self.assertRaises(ValueError):
                self.p.apply(bad)
        self.p.apply(START)
        for bad in (dict(HELP, kind="ignored"), dict(FIRST, matched=True), dict(FIRST, prediction=1),
                    dict(FIRST, stage="independent"), dict(FIRST, assisted=False), dict(FIRST, quote=" ")):
            with self.assertRaises(ValueError):
                self.p.apply(bad)
        self.assertFalse(self.p.sessions["one"]["attempts"])
