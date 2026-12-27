"""Opt-in local journal. Commands never send data or use text from records as code."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys

if __package__:
    from . import lab
    from .practice import Practice, require
else:
    import lab
    from practice import Practice, require


FORMAT = "careerforge.journal.v1"
_DEFAULT = Path.home() / ".careerforge" / "interviews.sqlite3"
_SKILL = Path(__file__).resolve().parents[1]
_APP_ID = 0x43464A31
_TABLE = "CREATE TABLE journal(seq INTEGER PRIMARY KEY, payload TEXT NOT NULL)"
_MAX_EVENTS = 5_000
_MAX_BYTES = 8 * 1024 * 1024
_MAX_BATCH = 256 * 1024
_MAX_ENTRY = 128 * 1024


def _file(path, private=False):
    source = Path(path).expanduser()
    require(not str(source).startswith(("\\\\", "//")), "请选择本地文件")
    require(not source.is_symlink(), "请直接选择文件，勿用链接")
    if source.exists():
        info = source.stat()
        require(stat.S_ISREG(info.st_mode), "请选择普通文件")
        if private:
            require(info.st_nlink == 1, "私人数据不能写入硬链接")
    target = source.resolve()
    if private:
        require(not target.is_relative_to(_SKILL) and not any((p / ".git").exists() for p in target.parents),
                "请选择技能和 Git 仓库以外的私人目录")
    return target


def _object(pairs):
    output = dict(pairs)
    require(len(pairs) == len(output), "JSON 含重复字段")
    return output


def _parse(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
    except (UnicodeError, json.JSONDecodeError, RecursionError, OverflowError, ValueError):
        raise ValueError("请检查 UTF-8 JSON 内容，避免重复字段") from None


def _read(path, limit):
    if path is None:
        raw = sys.stdin.buffer.read(limit + 1)
    else:
        with _file(path).open("rb") as stream:
            raw = stream.read(limit + 1)
    require(0 < len(raw) <= limit, "输入为空或超过容量限制")
    return _parse(raw)


def _encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _entry(state, record, *, capture=False, verify=False):
    require(isinstance(record, dict) and {"at", "event"} <= record.keys() <= {"at", "event", "proof"},
            "备份记录字段有误")
    stamp = record["at"]
    require(isinstance(stamp, str) and len(stamp) == 20, "日期无效")
    try:
        parsed = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
        require(parsed.isoformat() + "Z" == stamp)
    except ValueError:
        raise ValueError("记录时间应为 UTC 秒级时间戳") from None
    if capture:
        result = state.apply(record["event"])
        if "exercise" in result or "experiment" in result:
            record["proof"] = result.get("exercise") or result["experiment"]
    else:
        result = state.apply(record["event"], proof=record.get("proof"))
        require(("proof" in record) == ("exercise" in result or "experiment" in result), "备份证据字段有误")
        if verify and "experiment" in result:
            original = result["experiment"]
            comparison = lab.run_case(original["case"], original["prediction"])
            require(json.dumps(original, sort_keys=True) == json.dumps(comparison, sort_keys=True),
                    "备份中的实验观测与当前版本不一致")
    require(len(_encode(record)) <= _MAX_ENTRY, "单条记录过长")
    return result


def _load(db):
    require(db.execute("PRAGMA application_id").fetchone() == (_APP_ID,), "文件并非 CareerForge 练习本")
    require(db.execute("SELECT sql FROM sqlite_master").fetchmany(2) == [(_TABLE,)], "练习本结构异常")
    state, records, size = Practice(), [], 0
    for seq, text in db.execute("SELECT seq, payload FROM journal ORDER BY seq LIMIT ?", (_MAX_EVENTS + 1,)):
        require(seq == len(records) + 1 and seq <= _MAX_EVENTS and isinstance(text, str), "练习本记录异常")
        raw = text.encode("utf-8")
        size += len(raw)
        require(size <= _MAX_BYTES and len(raw) <= _MAX_ENTRY, "练习本记录过大")
        entry = _parse(raw)
        _entry(state, entry)
        records.append(entry)
    return state, records


def _connect(path, mode):
    db = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, timeout=5, isolation_level=None)
    db.execute("PRAGMA trusted_schema=OFF")
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, _MAX_ENTRY + 1024)
    return db


def _book(path):
    target = _file(path, private=True)
    require(target.suffix == ".sqlite3", "练习本文件需以 .sqlite3 结尾")
    return target


def _backup(records):
    raw = _encode({"format": FORMAT, "entries": records})
    require(len(records) <= _MAX_EVENTS and len(raw) <= _MAX_BYTES,
            "练习本已达上限，请导出备份并启用新练习本")
    return raw


def read_book(path):
    target = _book(path)
    if not target.exists():
        return Practice(), []
    with closing(_connect(target, "ro")) as db:
        db.execute("BEGIN")
        return _load(db)


def _exclusive(path):
    return os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)


def _append(path, records, restoring=False):
    target = _book(path)
    new = not target.exists()
    if new:
        # Reject an invalid initial batch before creating any private file.
        initial = Practice()
        results = [_entry(initial, item, capture=not restoring, verify=restoring) for item in records]
        _backup(records)
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.close(_exclusive(target))
    with closing(_connect(target, "rw")) as db:
        db.execute("BEGIN IMMEDIATE")
        if new:
            db.execute(f"PRAGMA application_id={_APP_ID}")
            db.execute(_TABLE)
        state, previous = _load(db)
        require(not restoring or not previous, "导入只接受空白练习本，请另选文件")
        if not new:
            results = [_entry(state, item, capture=not restoring, verify=restoring) for item in records]
        _backup(previous + records)
        db.executemany("INSERT INTO journal(payload) VALUES(?)",
                       ((_encode(item).decode("utf-8"),) for item in records))
        db.commit()
    return results


def append_events(path, events):
    batch = events if isinstance(events, list) else [events]
    require(1 <= len(batch) <= 64, "单次提交应为 1 至 64 条练习事件")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return _append(path, [{"at": now, "event": e} for e in batch])


def export_book(path, target):
    _, records = read_book(path)
    require(records, "练习本尚无记录")
    dest = _file(target, private=True)
    require(dest.name.endswith(".journal.json"), "请将备份命名为 *.journal.json")
    require(not dest.exists(), "备份已存在，请换一个文件名")
    raw = _backup(records)
    with os.fdopen(_exclusive(dest), "wb") as stream:
        stream.write(raw)
    return {"exported": len(records)}


def import_book(path, source):
    payload = _read(source, _MAX_BYTES)
    require(isinstance(payload, dict) and payload.keys() == {"format", "entries"}
            and payload["format"] == FORMAT, "备份格式不匹配")
    records = payload["entries"]
    require(isinstance(records, list) and 0 < len(records) <= _MAX_EVENTS, "备份条数异常")
    _append(path, records, restoring=True)
    return {"imported": len(records)}


def _execute(args):
    if args.action == "append":
        return append_events(args.book, _read(args.input, _MAX_BATCH))
    if args.action == "export":
        return export_book(args.book, args.file)
    if args.action == "import":
        return import_book(args.book, args.file)
    state, records = read_book(args.book)
    if args.action == "summary":
        return state.summary()
    if args.action == "next":
        return state.next_case(args.id)
    if args.action == "show":
        require(args.id in state.sessions, "该题没有记录")
        return {"session": state.sessions[args.id],
                "times": [entry["at"] for entry in records if entry["event"]["id"] == args.id]}
    if args.action == "mistakes":
        require(1 <= args.limit <= 20, "请选择 1 至 20 条错因")
        return state.mistakes[-args.limit:]
    raise ValueError("未知操作")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--book", default=_DEFAULT, help="Private .sqlite3 file outside the skill and Git")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("summary", help="Counts only. No file is created")
    write = sub.add_parser("append", help="Append one JSON event or an atomic array of events")
    write.add_argument("--input", help="UTF-8 JSON event file, or read from stdin if omitted")
    sub.add_parser("show", help="Read one private exercise").add_argument("id")
    sub.add_parser("next", help="Suggest an unseen scenario without prior answers").add_argument("id")
    sub.add_parser("mistakes", help="Read confirmed corrections with original attempts").add_argument(
        "--limit", type=int, default=3)
    sub.add_parser("export", help="Write a new, private plaintext backup").add_argument("file")
    sub.add_parser("import", help="Restore a backup to an empty journal").add_argument("file")
    args = parser.parse_args()
    try:
        data = _execute(args)
    except (OSError, UnicodeError, sqlite3.Error, RuntimeError):
        parser.error("无法读写本地练习本，请核对目录、文件权限和备份，原记录请保留。")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
