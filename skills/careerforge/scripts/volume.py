"""A reviewed, frozen jobSeeker function with a synthetic SQLite harness."""

from contextlib import closing
import sqlite3


REVISION = "064758f9d5ed407a84142ed8877da932cb3c973f"
SOURCE = "forge/changes.py:77-98"


# Exact excerpt from 4shacklesss/jobSeeker at REVISION. Do not load a checkout at run time.
def check(db, run, board, count=0, matches=0, duplicates=0, error=None):
    """Return whether a successful response can be used as evidence of absence."""
    if run is None:
        return True
    db.execute("INSERT INTO checks VALUES(?,?,?,?,?,?)",
               (run,board,count,matches,duplicates,error))
    if error is not None:
        return False
    # Even a well-formed feed can lose a page. Keep a same-day retry or a
    # resumed run from turning the suspect count into a new baseline.
    last=db.execute("""SELECT c.seen, d.reference, prev.day=cur.day
        FROM checks c JOIN runs prev ON prev.id=c.run JOIN runs cur ON cur.id=?
        LEFT JOIN volume_drops d ON d.run=c.run AND d.board=c.board
        WHERE c.board=? AND c.run<? AND c.error IS NULL
        ORDER BY c.run DESC LIMIT 1""",(run,board,run)).fetchone()
    if last:
        seen,reference,same_day=last
        base=reference if same_day and reference else seen
        if base>=20 and count*4<=base:
            db.execute("INSERT INTO volume_drops VALUES(?,?,?)",(run,board,base))
            return False
    return True


# Only the three tables touched by check. All counts and dates are hypothetical.
_SCHEMA = """
CREATE TABLE runs(id INTEGER PRIMARY KEY, day TEXT NOT NULL);
CREATE TABLE checks(run INTEGER, board TEXT, seen INTEGER, matches INTEGER,
                    duplicates INTEGER, error TEXT, PRIMARY KEY(run,board));
CREATE TABLE volume_drops(run INTEGER, board TEXT, reference INTEGER, PRIMARY KEY(run,board));
"""
_SEQUENCES = {
    "feed-1": [(7, 20), (8, 5)],
    "feed-2": [(7, 20), (8, 6)],
    "feed-3": [(7, 20), (8, 5), (8, 5)],
    "feed-4": [(7, 20), (8, 5), (9, 5)],
    "feed-5": [(7, 19), (8, 4)],
}


def observe(case):
    """Return the last check decision, with the actual persisted reference on each step."""
    if not isinstance(case, str) or case not in _SEQUENCES:
        raise ValueError("未知的公开代码实验")
    board = "warehouse" if case == "feed-5" else "board"
    steps = []
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(_SCHEMA)
        for run, (day, count) in enumerate(_SEQUENCES[case], start=1):
            stamp = f"2026-12-{day:02d}"
            with db:
                db.execute("INSERT INTO runs VALUES(?,?)", (run, stamp))
                allowed = check(db, run, board, count)
            row = db.execute("SELECT reference FROM volume_drops WHERE run=? AND board=?", (run, board)).fetchone()
            steps.append(dict(day=stamp, seen=count, allowed=allowed, reference=row[0] if row else None))
    return (int(steps[-1]["allowed"]), dict(revision=REVISION, source=SOURCE, steps=steps),
            "只执行 jobSeeker v0.46 的 check 和内存测试。1 表示允许用本轮缺席判断缺失，0 表示不允许。"
            "未运行网络请求、整轮写入或职位下架逻辑。")
