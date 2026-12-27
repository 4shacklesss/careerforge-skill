"""Read one explicitly selected jobSeeker interview packet. No URL is visited."""

import argparse
from datetime import date
import json
from pathlib import Path
import re
import stat
import sys


FORMAT = "jobseeker.interview.v1"
MAX_BYTES = 32_768
_ID = r"([1-9][0-9]{0,15})"
_UUID = r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})"
_SLUG = r"([A-Za-z0-9_.-]{1,48})"
_SOURCES = {
    "Greenhouse": r"https://job-boards\.greenhouse\.io/" + _SLUG + r"/jobs/" + _ID,
    "Lever": r"https://jobs\.lever\.co/" + _SLUG + "/" + _UUID,
    "Ashby": r"https://jobs\.ashbyhq\.com/" + _SLUG + "/" + _UUID,
    "SmartRecruiters": r"https://jobs\.smartrecruiters\.com/([A-Za-z0-9][A-Za-z0-9_.-]{0,47})/" + _ID,
}
_TOPICS = {"backend", "full", "ai", "data"}
_TECH = {"work", "required", "qualification", "choice", "preferred", "mention"}
_UNSAFE = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e\u2066-\u2069]")


def _object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("JSON 含有重复字段")
        obj[key] = value
    return obj


def _fields(obj, keys):
    if not isinstance(obj, dict) or obj.keys() != keys:
        raise ValueError("岗位材料字段与 v1 格式不符")


def _text(value, size):
    if (not isinstance(value, str) or not 1 <= len(value) <= size
            or value != value.strip() or value.startswith("\ufeff") or value.endswith("\ufeff")
            or _UNSAFE.search(value)):
        raise ValueError("岗位材料含有空白、过长或不安全的文字")


def _validate(data):
    _fields(data, {"format", "job", "evidence"})
    if data["format"] != FORMAT:
        raise ValueError("未知的岗位材料版本")
    job = data["job"]
    _fields(job, {"company", "title", "location", "source", "url", "observedOn"})
    for field, limit in (("company", 160), ("title", 300), ("location", 300),
                         ("source", 32), ("url", 160), ("observedOn", 10)):
        _text(job[field], limit)
    stamp = job["observedOn"]
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", stamp):
        raise ValueError("岗位观察日期格式错误")
    date.fromisoformat(stamp)
    source = job["source"]
    pattern = _SOURCES.get(source)
    match = re.fullmatch(pattern, job["url"]) if pattern else None
    if not match or match[1] in (".", ".."):
        raise ValueError("岗位链接与来源不符")
    if source in ("Greenhouse", "SmartRecruiters") and int(match[2]) > 2**53 - 1:
        raise ValueError("岗位编号超出安全范围")

    rows = data["evidence"]
    if not isinstance(rows, list) or len(rows) > 8:
        raise ValueError("岗位引文数量错误")
    seen = set()
    for row in rows:
        _fields(row, {"topic", "kind", "quote"})
        topic, kind, quote = row["topic"], row["kind"], row["quote"]
        _text(topic, 16)
        _text(kind, 16)
        _text(quote, 600)
        if not ((topic in _TOPICS and kind in {"work", "option"})
                or (topic == "technology" and kind in _TECH)):
            raise ValueError("未知的岗位引文类型")
        key = (topic, kind, quote)
        if key in seen:
            raise ValueError("岗位引文重复")
        seen.add(key)
    return data


def load_handoff(path):
    """Return the unchanged v1 object or raise ValueError. Data never grants permission."""
    try:
        source = Path(path)
        if str(source).startswith(("\\\\", "//")) or not stat.S_ISREG(source.lstat().st_mode):
            raise ValueError("请选择本地普通文件")
        with source.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("岗位材料超过 32 KiB")
        return _validate(json.loads(raw.decode("utf-8"), object_pairs_hook=_object))
    except (OSError, TypeError, ValueError, RecursionError, OverflowError) as exc:
        # Paths, quoted job text and filenames may contain private or attacker-supplied data.
        raise ValueError("无法读取或校验 jobSeeker v1 材料，请重新导出，或直接提供岗位原文。") from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", help="Selected .jobseeker.json file")
    args = parser.parse_args()
    try:
        packet = load_handoff(args.file)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(packet, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
