"""Exercise the distribution a learner gets, without a checkout or an existing journal."""

from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from tools import package_skill as package


class PackageTests(unittest.TestCase):
    def test_reproducible_and_selective(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = package.sources(package.SKILL)
            for key, data in files.items():
                path = root / key
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(data.replace(b"\n", b"\r\n"))
            for name in ("private.pdf", "notes.journal.json", "scripts/unreviewed.py",
                         "scripts/__pycache__/unreviewed.pyc", "references/source.jobseeker.json"):
                file = root / name
                file.parent.mkdir(exist_ok=True, parents=True)
                file.write_text("PRIVATE-SENTINEL", encoding="utf-8")
            result = package.build(root)
            self.assertEqual(result, package.build())
            with ZipFile(BytesIO(result[package.BASE + ".zip"])) as zipped:
                self.assertEqual(set(zipped.namelist()), {"careerforge/" + name for name in files})
                for name in files:
                    content = zipped.read("careerforge/" + name)
                    self.assertEqual(content, files[name])
                    self.assertNotIn(b"PRIVATE-SENTINEL", content)
            card = result[package.BASE + ".md"].decode()
            self.assertNotIn("PRIVATE-SENTINEL", card)
            self.assertNotIn("](references/", card)
            self.assertNotIn("scripts/", card)
            self.assertNotIn("def main(", card)
            self.assertNotIn("name: careerforge", card)
            self.assertIn(files["references/coaching.md"].decode().splitlines()[0], card)
            source, notes = files["references/jobseeker.md"].decode().split("<!-- coach-only -->")
            self.assertIn(source.strip(), card)
            evidence = files["references/jobseeker-source.md"].decode().strip()
            self.assertTrue(card.strip().endswith(evidence))
            self.assertNotIn(notes.strip(), card)
            self.assertNotIn("<!-- coach-only -->", card)
            corrupt = dict(files)
            corrupt["references/jobseeker.md"] = files["references/jobseeker.md"].replace(b"<!-- coach-only -->", b"")
            with self.assertRaises(ValueError):
                package.chat_card(corrupt)
            (root / "scripts" / "lab.py").write_text("invalid python!", encoding="utf-8")
            with self.assertRaises(SyntaxError):
                package.build(root)

    def test_verify_and_protect_preexisting_files(self):
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "output"
            result = package.build()
            with self.assertRaises(ValueError):
                package.publish(target, result, check=True)
            self.assertFalse(target.exists())
            package.publish(target, result)
            package.publish(target, result, check=True)
            package.publish(target, result)
            card = target / (package.BASE + ".md")
            card.write_bytes(b"local notes")
            for check in (True, False):
                with self.assertRaises(ValueError):
                    package.publish(target, result, check)
                self.assertEqual(card.read_bytes(), b"local notes")

    def test_extracted_skill_coaches_a_session_in_a_fresh_directory(self):
        # Only extract the in-memory archive built above from fixed, reviewed names.
        with TemporaryDirectory(prefix="careerforge session ") as temp:
            base = Path(temp)
            with ZipFile(BytesIO(package.build()[package.BASE + ".zip"])) as zipped:
                self.assertEqual(zipped.namelist(), ["careerforge/" + p for p in package.RESOURCES])
                zipped.extractall(base)
            skill = base / "careerforge"
            book = base / "practice.sqlite3"

            def invoke(script, *arguments, data=None, raw=False):
                process = subprocess.run(
                    [sys.executable, "-E", "-s", "-B", str(skill / "scripts" / (script + ".py")),
                     *map(str, arguments)], cwd=base, input=data, capture_output=True, timeout=15,
                )
                self.assertEqual(process.returncode, 0, process.stderr.decode(errors="replace"))
                return process.stdout.decode().strip() if raw else json.loads(process.stdout)

            def journal(*args, data=None):
                return invoke("journal", "--book", book, *args, data=data)

            contract = (package.ROOT / "docs" / "INTERVIEW_EXPORT.md").read_text(encoding="utf-8")
            sample = contract.split("```json\n", 1)[1].split("\n```", 1)[0]
            job = base / "sample.jobseeker.json"
            job.write_text(sample, encoding="utf-8")
            self.assertEqual(invoke("handoff", job), json.loads(sample))
            src = base / "sample project"
            src.mkdir()
            (src / "feature.py").write_text("def flag():\n    return True\n", encoding="utf-8")
            excerpt = invoke("excerpt", "--root", src, "--file", "feature.py", "--start", 2, "--end", 2)
            self.assertEqual(excerpt["file"], "feature.py")
            self.assertEqual(excerpt["lines"], [{"number": 2, "text": "    return True"}])
            self.assertNotIn(str(src), json.dumps(excerpt))
            example = invoke("lab", "run", "feed-3", "--predict", 0)
            self.assertTrue(example["matched"])
            self.assertEqual([s["allowed"] for s in example["trace"]["steps"]], [True, False, False])
            question = invoke("lab", "ask", "retry-1", raw=True)
            self.assertIn("?", question)
            # A prediction about rows cannot score a notification experiment.
            for name, rows in [("order-1", 2), ("order-2", 1)]:
                prompt = invoke("lab", "ask", name, raw=True)
                self.assertIn("order", prompt.lower())
                # COUNT(*) returns one result row in both trials. Predict its value.
                self.assertIn("integer", prompt.lower())
                self.assertNotIn("how many rows will select", prompt.lower())
                self.assertNotIn("notifications", prompt.lower())
                result = invoke("lab", "run", name, "--predict", 1)
                self.assertEqual(result["matched"], rows == 1)
                self.assertEqual(result["trace"]["metric"], "order_rows")
                self.assertEqual(result["trace"]["select_count"], rows)
                self.assertEqual(result["observed"], rows)
                self.assertEqual(result["trace"]["order_ids"], [7, 7])
                self.assertEqual(result["trace"]["unique_order_id"], rows == 1)
            for name in ("retry-1", "retry-2"):
                demo = invoke("lab", "run", name, "--demo")
                self.assertIsNone(demo["prediction"])
                self.assertIsNone(demo["matched"])
            self.assertFalse(book.exists())
            self.assertEqual(journal("summary")["sessions"], 0)
            self.assertFalse(book.exists())
            events = [
                {"type": "start", "id": "order", "level": 3, "case": "retry-1"},
                {"type": "answer", "id": "order", "quote": "I expect one notification.",
                 "prediction": 1, "reason": "只看了唯一约束。", "action": "画出两次插入。"},
                {"type": "help", "id": "order", "kind": "counterexample"},
                {"type": "answer", "id": "order", "quote": "Two calls queue two notices.", "prediction": 2},
                {"type": "correction", "id": "order", "attempt": 1, "cause": "我把插入和发通知混为一谈。",
                 "revision": "通知需要自己的去重条件。", "confirmed": True, "evidence": "两次提交、两条通知。"},
            ]
            journal("append", data=json.dumps(events, ensure_ascii=False).encode())
            entry = journal("mistakes")[0]
            self.assertEqual(entry["original"]["quote"], events[1]["quote"])
            self.assertEqual(entry["original"]["reason"], events[1]["reason"])
            self.assertFalse(entry["original"]["experiment"]["matched"])
            self.assertEqual(entry["original"]["experiment"]["observed"], 2)
            unseen = journal("next", "order")
            self.assertNotIn("observed", unseen)
            self.assertNotIn(events[1]["quote"], json.dumps(unseen))
            self.assertEqual(unseen["case"], "retry-3")
            transfer = [{"id": "hook", "level": 4, "type": "start", "case": unseen["case"],
                         "transferOf": "order"},
                        {"id": "hook", "type": "answer", "quote": "Each attempt is distinct.", "prediction": 2}]
            journal("append", data=json.dumps(transfer).encode())
            report = journal("summary")
            self.assertEqual(report["lab"]["independentTransfer"], {"predictions": 1, "matched": 1})
            self.assertEqual(report["confirmedCorrections"], 1)
            self.assertEqual(report["revisions"]["assisted"], 1)
            backup = base / "transfer.journal.json"
            journal("export", backup)
            book = base / "other.sqlite3"
            journal("import", backup)
            self.assertEqual(journal("summary"), report)
            self.assertEqual(journal("mistakes")[0], entry)
            book = base / "order-rows.sqlite3"
            rows = [
                {"type": "start", "id": "rows", "case": "order-1", "level": 2},
                {"type": "answer", "id": "rows", "quote": "一笔订单。", "prediction": 1,
                 "reason": "网页显示一笔。", "action": "我重试了一次。"},
            ]
            journal("append", data=json.dumps(rows, ensure_ascii=False).encode())
            answer = journal("show", "rows")["session"]["attempts"][0]
            self.assertEqual(answer["quote"], rows[1]["quote"])
            self.assertEqual(answer["experiment"]["trace"]["metric"], "order_rows")
            self.assertFalse(answer["experiment"]["matched"])
            self.assertEqual(journal("summary")["confirmedCorrections"], 0)
            # The two order constraints and the notification questions are
            # still one business scenario, and cannot be a new transfer.
            unseen = journal("next", "rows")
            self.assertEqual(unseen["case"], "retry-3")
            self.assertNotIn("order_rows", json.dumps(unseen))
            self.assertNotIn("observed", unseen)
            self.assertEqual({p.relative_to(skill).as_posix() for p in skill.rglob("*") if p.is_file()},
                             set(package.RESOURCES))


if __name__ == "__main__":
    unittest.main()
