"""Check that a new skill release can read a trusted earlier release's records.

Usage: python -B tests/contract_journal.py --previous PATH_TO_OLD_CAREERFORGE_DIR
Only synthetic events in a newly created temporary directory are used.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def check(condition, issue):
    if not condition:
        raise AssertionError(issue)


def invoke(skill, folder, script, *args, payload=None, raw=False, invalid=False):
    source = skill / "scripts" / (script + ".py")
    if not (skill / "SKILL.md").is_file() or not source.is_file():
        raise ValueError("Select a trusted directory containing SKILL.md and scripts")
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode()
    result = subprocess.run(
        [sys.executable, "-E", "-s", "-B", str(source), *map(str, args)],
        cwd=folder, input=data, capture_output=True, timeout=45,
    )
    if invalid:
        check(result.returncode != 0 and result.stdout == b"", "invalid batch accepted")
        return
    check(result.returncode == 0, f"{script} failed ({result.returncode})")
    return result.stdout.decode() if raw else json.loads(result.stdout)


def events_for(cases):
    events = []
    for idx, case in enumerate(cases):
        key = f"demo_{idx}"
        events.append({"type": "start", "id": key, "case": case, "level": 1 + idx % 5})
        if idx % 4 == 2:
            events.append({"id": key, "type": "help", "kind": "hint"})
        # Use both permissible predictions for the binary feed questions.
        prediction = idx % 2 if case.startswith("feed-") else idx
        events.append({"id": key, "type": "answer", "quote": "我的原话 🧭\n  假设不变。",
                       "prediction": prediction, "action": "先对照两次执行。", "reason": "需要区分状态与事件。"})
    events.extend([
        {"id": "story", "type": "start", "mode": "star", "level": 3,
         "topic": "collaboration", "scenario": "rollout", "question": "Which change did you own?"},
        {"id": "story", "type": "answer", "quote": "I reviewed the rollout."},
        {"id": "story", "type": "help", "kind": "feedback"},
        {"id": "story", "type": "correction", "attempt": 1, "cause": "我没有说清我的具体改动。",
         "confirmed": True, "evidence": "示例审查记录", "revision": "I changed the rollback check."},
        {"id": "story", "type": "answer", "quote": "I changed the rollback check."},
        {"id": "newstory", "type": "start", "mode": "star", "level": 4, "transferOf": "story",
         "topic": "collaboration", "scenario": "incident", "question": "What did you do when the incident began?"},
        {"id": "newstory", "type": "answer", "quote": "I handled the handoff."},
    ])
    return events


def compare(previous, current, tmp):
    def call(release, book, *args, **opts):
        return invoke(release, tmp, "journal", "--book", book, *args, **opts)

    old = tmp / "模拟 旧版.sqlite3"
    restored = tmp / "restore.sqlite3"
    backup = tmp / "first.journal.json"
    baseline = tmp / "second.journal.json"
    rows = invoke(previous, tmp, "lab", "list", raw=True).strip().splitlines()
    cases = [row.split()[0] for row in rows]
    check(cases and len(set(cases)) == len(cases), "missing historical case")
    updated = invoke(current, tmp, "lab", "list", raw=True).strip().splitlines()
    check(set(rows).issubset(updated), "topic, scenario or case changed")
    for case in cases:
        for args, raw in [(("ask", case), True), (("run", case, "--demo"), False)]:
            before = invoke(previous, tmp, "lab", *args, raw=raw)
            after = invoke(current, tmp, "lab", *args, raw=raw)
            check(before == after, f"changed question or observation for {case}")
    events = events_for(cases)
    for offset in range(0, len(events), 50):
        call(previous, old, "append", payload=events[offset:offset + 50])
    first = call(previous, old, "summary")
    check(first["transferFirst"]["independent"] == 1, "unseen transfer was not recorded")
    check(first["lab"]["assisted"]["predictions"] > 0, "missing assisted first attempt")
    check(first["lab"]["independent"]["predictions"] > 0, "missing independent first attempt")
    mistakes = call(previous, old, "mistakes")
    call(previous, old, "export", backup)
    original_bytes = old.read_bytes()
    check(call(current, old, "summary") == first, "counts changed on upgrade")
    check(call(current, old, "mistakes") == mistakes, "private explanation changed")
    call(current, old, "export", baseline)
    check(baseline.read_bytes() == backup.read_bytes(), "history changed on read")
    check(old.read_bytes() == original_bytes, "reading the old book modified it")

    call(current, restored, "import", backup)
    check(call(current, restored, "summary") == first, "summary changed on restore")
    call(current, restored, "import", backup, invalid=True)
    check(call(current, restored, "mistakes") == mistakes, "failed restore damaged old answers")
    attempt = call(current, restored, "show", "demo_0")["session"]["attempts"][0]
    check(attempt["quote"] == events[1]["quote"], "first quote was normalized")
    call(current, restored, "append", payload={
        "type": "answer", "id": "demo_0", "quote": "I changed my prediction.", "prediction": 1})
    session = call(current, restored, "show", "demo_0")["session"]
    check(session["attempts"][0] == attempt, "revision overwrote earlier evidence")
    check(session["attempts"][-1]["stage"] == "revision", "revision counted as first attempt")
    check(old.read_bytes() == original_bytes, "working with the restored book changed the source")
    print(f"{len(cases)} original experiments, {len(events)} events. Read, export, restore and new answer passed.")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--previous", required=True, type=Path, help="Earlier trusted skill directory")
    cli.add_argument("--current", type=Path, default=Path(__file__).resolve().parents[1] / "skills" / "careerforge")
    args = cli.parse_args()
    with TemporaryDirectory(prefix="skill-upgrade-") as tmp:
        compare(args.previous.resolve(strict=True), args.current.resolve(strict=True), Path(tmp))


if __name__ == "__main__":
    main()
