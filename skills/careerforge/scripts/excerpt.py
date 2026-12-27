"""Read a learner-selected local source interval. Never import, evaluate or search the project."""

import argparse
import json
import os
from pathlib import Path
import re
import stat
import sys


_MAX_BYTES = 128 * 1024
_MAX_LINES = 48
_MAX_TEXT = 3600
_MAX_LINE = 320
_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rs", ".cs", ".kt",
             ".swift", ".rb", ".c", ".h", ".cpp", ".hpp"}
_EXCLUDE = {"node_modules", "__pycache__", "venv", "target", "dist", "build", "vendor",
            "coverage", "generated", "out", "logs", "backups"}
_PRIVATE_NAME = re.compile(
    r"(?:^|[._ -])(?:config(?:uration)?s?|settings?|env(?:ironment)?|passwd|passwords?|credentials?|"
    r"secrets?|keys?|tokens?|certificates?|private|personal|resum[eé]|profiles?|contacts?|id_rsa|"
    r"cookies?|sessions?|keystore|auth|id[-_]ed25519|local)(?:[._ -]|$)|"
    r"api[-_]?key|access[-_]?token|client[-_]?secret|private[-_]?key|(?:service|cloud)[-_]?account|"
    r"\.min\.(?:js|ts)$", re.I)
_DEVICE = re.compile(r"(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(?:\.|$)", re.I)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]")
# Conservative tripwires, not a guarantee of redaction. Reject the file rather than
# modifying a line that could be used as evidence about a condition.
_PRIVATE_TEXT = re.compile(
    r"-----BEGIN [A-Z0-9 ]{0,48}PRIVATE KEY-----|"
    r"\b(?:sk-[\w-]{8,}|gh[pousr]_[\w]{12,}|github_pat_\w{10,}|(?:AKIA|ASIA)[A-Z0-9]{16})|"
    r"\b(?:bearer|basic)\s+[A-Za-z0-9._~+/-]{8,}|"
    r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}|"
    r"""(?:api[-_ ]?key|password|passwd|passphrase|secret[-_ ]?key|access[-_ ]?token|private[-_ ]?key)["']?\s*[:=]|"""
    r"(?:password|passwd|passphrase|secret|api[-_ ]?key|access[-_ ]?key|token|private[-_ ]?key|"
    r"authorization|connection[-_ ]?string|database[-_ ]?url|phone|ssn|email|address|full[-_ ]?name)"
    r"""["']?\s*[:=]\s*(?:[rubf]{0,2}["']|[A-Za-z0-9_/-]{8,}\s*(?:[,;#\r\n]|$))|"""
    r"[\w.+-]{1,80}@[\w.-]{1,128}\.[a-z]{2,24}\b|"
    r"""[a-z]{1,20}://[^/\s'"]{1,100}:[^/\s'"]{1,100}@|"""
    r"\b\d{3}-\d{2}-\d{4}\b|(?<!\d)(?:\+?1[-. ]?)?(?:\(\d{3}\)|\d{3})[-. ]\d{3}[-. ]\d{4}(?!\d)|"
    r"(?:[a-z]:[\\/]+users[\\/]+|/(?:users|home)/)[^/\\\s]+", re.I)


def _require(ok, message="仅支持明确选定的本机项目和相对源码路径。"):
    if not ok:
        raise ValueError(message)


def _local(root, relative):
    raw = os.fspath(root)
    name = os.fspath(relative)
    _require(isinstance(raw, str) and isinstance(name, str))
    _require(raw and not raw.replace("\\", "/").startswith("//") and not _CONTROL.search(raw))
    root = Path(raw)
    _require(root.is_absolute() and root.parent != root and ":" not in raw[len(root.anchor):])
    if os.name == "nt":
        # Block mapped network drives before any filesystem inspection.
        import ctypes
        _require(ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(root.anchor)) in (2, 3, 6))
    _require(all(not part.startswith(".") for part in root.parts[1:]))
    name = name.replace("\\", "/")
    parts = name.split("/")
    _require(len(name) <= 512 and len(parts) <= 16)
    for part in parts:
        _require(re.fullmatch(r"\w[\w .+()-]{0,119}", part)
                 and not part.endswith((" ", ".")) and not _DEVICE.match(part)
                 and not _PRIVATE_NAME.search(part) and part.casefold() not in _EXCLUDE)
    file = root.joinpath(*parts)
    _require(file.suffix.lower() in _SUFFIXES, "请选一个可分享的源码文件。")
    return root, file


def _plain(info, selected=True):
    attributes = getattr(info, "st_file_attributes", 0)
    if selected and attributes & getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 2):
        return False
    return not stat.S_ISLNK(info.st_mode) and not (attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024))


def _read(root, path):
    # Check every component. Resolving first would hide directory links.
    for parent in reversed(path.parents):
        info = parent.lstat()
        _require(_plain(info, parent.is_relative_to(root)) and stat.S_ISDIR(info.st_mode))
    before = path.lstat()
    _require(_plain(before) and stat.S_ISREG(before.st_mode) and before.st_nlink == 1)
    _require(path.resolve(strict=True).is_relative_to(root.resolve(strict=True)))
    _require(0 < before.st_size <= _MAX_BYTES, "请选择 128 KiB 以内的非空 UTF-8 源文件。")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as source:
        opened = os.fstat(source.fileno())
        _require(os.path.samestat(before, opened) and stat.S_ISREG(opened.st_mode) and opened.st_nlink == 1)
        raw = source.read(_MAX_BYTES + 1)
        after = os.fstat(source.fileno())
        _require(len(raw) == opened.st_size == after.st_size <= _MAX_BYTES
                 and opened.st_mtime_ns == after.st_mtime_ns, "文件已变化，请重新选择。")
    text = raw.decode("utf-8-sig")
    _require(not _CONTROL.search(text) and not _PRIVATE_TEXT.search(text),
             "该文件含疑似敏感或不可见内容。请改用自行脱敏的片段。")
    return text.splitlines()


def read_excerpt(root, file, start, end):
    """Return real, inclusive line numbers and plain text from just the selected file."""
    _require(type(start) is int and type(end) is int and 1 <= start <= end and end - start < _MAX_LINES,
             "请给出首尾行号，范围为 1 至 48 行。")
    try:
        base, path = _local(root, file)
        lines = _read(base, path)
    except (OSError, TypeError, RuntimeError, UnicodeError):
        raise ValueError("无法安全读取该文件，请改用脱敏片段。") from None
    _require(end <= len(lines), "行号超出了文件范围。")
    selected = lines[start - 1:end]
    sample = "\n".join(selected)
    _require(sample.strip() and len(sample) <= _MAX_TEXT and max(map(len, selected)) <= _MAX_LINE,
             "请选择非空、单行最多 320 字且合计最多 3600 字的片段。")
    return {"file": path.relative_to(base).as_posix(), "start": start, "end": end,
            "lines": [{"number": i, "text": line} for i, line in enumerate(selected, start)],
            "scope": "静态源码片段。未执行该项目，调用者、实际输入与运行结果需另行核对。"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="Absolute local project directory")
    parser.add_argument("--file", required=True, help="Relative source file selected by the learner")
    parser.add_argument("--start", required=True, type=int, help="First line, one-based")
    parser.add_argument("--end", required=True, type=int, help="Last line, inclusive")
    args = parser.parse_args()
    try:
        result = read_excerpt(args.root, args.file, args.start, args.end)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
