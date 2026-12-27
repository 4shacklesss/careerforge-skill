"""Small repeatable experiments. The learner selects an ID, never code, SQL or an endpoint."""

import argparse
from contextlib import closing
from dataclasses import dataclass
import json
import sqlite3
import sys

if __package__:
    from . import volume
else:
    import volume


# This version pins both the prompts and the experiment implementations. Add a
# versioned reader if the semantics change. Never reuse an existing case ID.
VERSION = "careerforge.lab.v1"


@dataclass(frozen=True)
class Case:
    topic: str
    scenario: str
    question: str


_COUNT_ORDERS = "SELECT COUNT(*) FROM orders"
_ORDER_PROMPT = (
    "A client sends order 7, loses the reply, and sends the same order again. The SQLite orders table "
    "starts empty. Its only column is order_id INTEGER NOT NULL{constraint}. Each request uses "
    "INSERT OR IGNORE and commits separately. There is no other deduplication. "
    "What integer value will " + _COUNT_ORDERS + " report after both commits?"
)


CASES = {
    "batch-1": Case("transactions", "inventory",
        "An empty SQLite table should receive products 1, 2, 3. One transaction inserts only 1 and 2 "
        "and exits normally with no count check. How many rows can a subsequent SELECT see?"),
    "batch-2": Case("transactions", "inventory",
        "One transaction inserts products 1 and 2 into an empty SQLite table. Before leaving the "
        "transaction it raises on a count below 3. The caller catches the error outside the "
        "transaction. How many rows remain?"),
    "batch-3": Case("transactions", "inventory",
        "An empty SQLite table has a primary key. One transaction inserts keys 1, 2, 2. The duplicate "
        "error escapes the transaction before the caller catches it. How many rows remain?"),
    "batch-4": Case("transactions", "reservations",
        "Only seat 41 exists, initially free. In one SQLite transaction, UPDATE sets seat 41 and "
        "then seat 42 to booked by ID. No affected-row count is checked. How many booked seats "
        "are visible after the transaction exits normally?"),
    "cache-1": Case("cache", "catalog",
        "A price lookup caches the value 15 under key 7. The database price becomes 23. "
        "On a hit the loader never checks the database. With no expiry or invalidation, "
        "what value will another lookup of key 7 return?"),
    "cache-2": Case("cache", "catalog",
        "A price lookup caches the value 15 under key 7. The database price becomes 23. "
        "The writer removes key 7 before another read. On a miss the loader reads the database. "
        "What value will another lookup of key 7 return?"),
    "cache-3": Case("cache", "recommendations",
        "A cache of recommendation counts uses the key (account, region). It holds (9, west) = 4. "
        "The source count for (9, west) changes to 6. An invalidator removes the scalar key 9 if present. "
        "The loader reads the source only on a miss. What count does the next west lookup return?"),
    "retry-1": Case("idempotency", "orders",
        "A client retries one order after losing the first response. Each request has the same "
        "order ID. A handler inserts the ID with INSERT OR IGNORE into a unique table and appends "
        "a notification on every call. How many notifications are queued after both commits?"),
    "retry-2": Case("idempotency", "orders",
        "The same order ID arrives twice after a lost response. Both transactions commit. Each inserts "
        "the ID into a unique table with INSERT OR IGNORE and queues one notification only if a new row "
        "was inserted. How many notifications enter the initially empty queue?"),
    "retry-3": Case("idempotency", "webhooks",
        "One logical webhook event arrives in attempts 31 and 32. The handler deduplicates by attempt ID, "
        "not by event ID, and queues one job for every newly inserted attempt. Starting empty, "
        "how many jobs are queued after both commits?"),
    "ui-1": Case("response-order", "search",
        "Search requests 1 and 2 start in order. Request 2 returns 14 hits, then request 1 returns 9. "
        "Every successful response replaces the visible count. What count appears at the end?"),
    "ui-2": Case("response-order", "search",
        "Two searches start in order. Request 2 returns 14 hits followed by 9 from request 1. "
        "Only responses matching the most recently issued request ID may update the view. "
        "What count appears at the end?"),
    "ui-3": Case("response-order", "dashboard",
        "A dashboard shows 5 orders. Refreshes 1 and 2 start in order. Refresh 2 fails and keeps "
        "the current count. Then refresh 1 succeeds with 11. A successful update is accepted only "
        "if its request ID equals the latest issued ID, even after failure. What count is displayed?"),
    "eval-1": Case("evaluation", "routing",
        "Gold labels are [1, 0, 0, 1, 0] and model scores are [90, 80, 40, 55, 70]. "
        "A score of at least 70 is routed as positive. How many false positives occur?"),
    "eval-2": Case("evaluation", "routing",
        "Gold labels are [1, 0, 0, 1, 0] and model scores are [90, 80, 40, 55, 70]. "
        "A score of at least 85 is routed as positive. How many false positives occur?"),
    "eval-3": Case("evaluation", "document review",
        "For four documents the gold labels are [0, 1, 1, 0] and model scores are [75, 65, 45, 25]. "
        "A score of at least 60 counts as positive. A false negative costs 5 units and a false positive "
        "costs 2. Correct decisions cost zero. What is the total error cost?"),
    "feed-1": Case("absence-evidence", "job listings",
        "In jobSeeker v0.46 a board with a recorded 20 postings returns 5 distinct postings the next day. "
        "The response passes validation. Does check permit the omissions to count as evidence of absence "
        "(1 for yes, 0 for no)?"),
    "feed-2": Case("absence-evidence", "job listings",
        "In jobSeeker v0.46 a board with a recorded 20 postings returns 6 distinct postings the next day. "
        "The response passes validation. Does check permit the omissions to count as evidence of absence "
        "(1 for yes, 0 for no)?"),
    "feed-3": Case("absence-evidence", "job listings",
        "In jobSeeker v0.46 a board has valid counts of 20 on Monday, 5 on Tuesday morning and 5 on Tuesday "
        "afternoon. Can that last response count as evidence of absence (1 for yes, 0 for no)?"),
    "feed-4": Case("absence-evidence", "job listings",
        "In jobSeeker v0.46 a board has valid counts of 20 on Monday, 5 on Tuesday and 5 on Wednesday. "
        "Can that last response count as evidence of absence (1 for yes, 0 for no)?"),
    "feed-5": Case("absence-evidence", "warehouse stock",
        "A warehouse reuses the jobSeeker v0.46 check function unchanged for inventory. A shelf showed "
        "19 distinct products on its first scan and 4 on the next day. Both reports are valid. Can omissions "
        "from the second report count as evidence of absence (1 for yes, 0 for no)?"),
    "order-1": Case("idempotency", "orders", _ORDER_PROMPT.format(constraint="")),
    "order-2": Case("idempotency", "orders", _ORDER_PROMPT.format(constraint=" UNIQUE")),
}


def _batch(case):
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE items(id INTEGER PRIMARY KEY, booked INTEGER DEFAULT 0)")
        affected = []
        error = None
        if case == "batch-4":
            with db:
                db.execute("INSERT INTO items(id) VALUES(41)")
        try:
            with db:
                if case == "batch-4":
                    for seat in (41, 42):
                        affected.append(db.execute("UPDATE items SET booked=1 WHERE id=?", (seat,)).rowcount)
                else:
                    keys = (1, 2, 2) if case == "batch-3" else (1, 2)
                    for key in keys:
                        affected.append(db.execute("INSERT INTO items(id) VALUES(?)", (key,)).rowcount)
                    if case == "batch-2" and db.execute("SELECT COUNT(*) FROM items").fetchone()[0] < 3:
                        raise ValueError("short batch")
        except (sqlite3.IntegrityError, ValueError) as exc:
            error = type(exc).__name__
        sql = "SELECT id FROM items WHERE booked=1" if case == "batch-4" else "SELECT id FROM items"
        ids = [row[0] for row in db.execute(sql + " ORDER BY id")]
        return len(ids), dict(affected=affected, error=error, visible_ids=ids), "只测同一进程的 SQLite 事务和行数。"


def _cache(case):
    key, initial, updated = ((9, "west"), 4, 6) if case == "cache-3" else (7, 15, 23)
    source = {key: initial}
    cache = {}
    reads = []

    def read():
        if key not in cache:
            cache[key] = source[key]
            reads.append(source[key])
        return cache[key]

    before = read()
    source[key] = updated
    if case == "cache-2":
        cache.pop(key, None)
    elif case == "cache-3":
        cache.pop(9, None)
    after = read()
    return after, dict(before=before, source_reads=reads, source_after=source[key]), "只测字典缓存，不模拟并发或过期。"


def _order(case):
    """Vary only the uniqueness constraint. Measure orders directly, without a queue."""
    unique = case == "order-2"
    order_ids, inserted = [7, 7], []
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE orders(order_id INTEGER NOT NULL UNIQUE)" if unique else
                   "CREATE TABLE orders(order_id INTEGER NOT NULL)")
        for order_id in order_ids:
            with db:
                inserted.append(db.execute("INSERT OR IGNORE INTO orders(order_id) VALUES(?)", (order_id,)).rowcount)
        rows = db.execute(_COUNT_ORDERS).fetchone()[0]
    trace = dict(metric="order_rows", unique_order_id=unique, order_ids=order_ids, inserted=inserted,
                 query=_COUNT_ORDERS, select_count=rows)
    return rows, trace, "只测两次提交后 SQLite 订单表的行数。未创建通知、发货任务或真实订单。"


def _retry(case):
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE seen(id INTEGER PRIMARY KEY)")
        db.execute("CREATE TABLE queue(event INTEGER)")
        attempts = []
        for attempt in (31, 32):
            key = attempt if case == "retry-3" else 7
            with db:
                added = db.execute("INSERT OR IGNORE INTO seen VALUES(?)", (key,)).rowcount
                enqueue = bool(added) or case == "retry-1"
                if enqueue:
                    db.execute("INSERT INTO queue VALUES(7)")
                attempts.append(dict(key=key, inserted=added, queued=enqueue))
        jobs = db.execute("SELECT COUNT(*) FROM queue").fetchone()[0]
        return jobs, dict(attempts=attempts), "重复递交由脚本模拟，只数同一数据库内的排队记录，未发送消息。"


def _ui(case):
    latest = 2
    current, responses = (5, [(2, None), (1, 11)]) if case == "ui-3" else (0, [(2, 14), (1, 9)])
    steps = []
    for request, value in responses:
        if value is not None and (case == "ui-1" or request == latest):
            current = value
        steps.append(dict(request=request, value=value, displayed=current))
    return current, dict(steps=steps), "只重放给定顺序的状态更新，未运行真实浏览器或网络请求。"


def _eval(case):
    if case == "eval-3":
        labels, scores, threshold = [0, 1, 1, 0], [75, 65, 45, 25], 60
    else:
        labels, scores = [1, 0, 0, 1, 0], [90, 80, 40, 55, 70]
        threshold = 70 if case == "eval-1" else 85
    choices = [int(score >= threshold) for score in scores]
    fp = sum(y == 0 and x == 1 for y, x in zip(labels, choices))
    fn = sum(y == 1 and x == 0 for y, x in zip(labels, choices))
    value = 2 * fp + 5 * fn if case == "eval-3" else fp
    return value, dict(choices=choices, false_positives=fp, false_negatives=fn), "仅为固定合成样本，不代表真实模型效果。"


_EXPERIMENTS = {"batch": _batch, "cache": _cache, "retry": _retry, "order": _order, "ui": _ui, "eval": _eval,
                "feed": volume.observe}


def question(case):
    if not isinstance(case, str) or case not in CASES:
        raise ValueError("未知的实验编号")
    return CASES[case].question


def describe(case):
    prompt = question(case)
    return dict(library=VERSION, case=case, topic=CASES[case].topic,
                scenario=CASES[case].scenario, question=prompt)


def validate_prediction(prediction, case=None):
    if type(prediction) is not int or abs(prediction) > 1_000_000:
        raise ValueError("请使用 -1000000 到 1000000 之间的整数预测")
    if case and case.startswith("feed-") and prediction not in (0, 1):
        raise ValueError("请先确认预测的是允许判断缺失（1）还是不允许（0）")


def read_observation(case, prediction, saved):
    """Ordinary reads use the saved evidence. Only an explicit import reruns a comparison."""
    validate_prediction(prediction, case)
    keys = {"library", "case", "prediction", "observed", "matched", "trace", "scope"}
    if (not isinstance(saved, dict) or saved.keys() != keys or saved["library"] != VERSION
            or saved["case"] != case or type(saved["prediction"]) is not int
            or saved["prediction"] != prediction or type(saved["observed"]) is not int
            or saved["matched"] is not (prediction == saved["observed"])
            or not isinstance(saved["trace"], dict) or not isinstance(saved["scope"], str)):
        raise ValueError("历史实验记录缺失或版本冲突，请保留原始备份")
    if case in ("order-1", "order-2"):
        trace = saved["trace"]
        if (trace.get("metric") != "order_rows" or trace.get("query") != _COUNT_ORDERS
                or trace.get("unique_order_id") is not (case == "order-2")
                or trace.get("order_ids") != [7, 7]
                or type(trace.get("select_count")) is not int or trace["select_count"] != saved["observed"]):
            raise ValueError("预测对象、约束或订单表实测行数不符，请保留原始备份")
    return saved


def run_case(case, prediction):
    """None explicitly selects a demonstration. A match tests only the predicted number."""
    question(case)
    if prediction is not None:
        validate_prediction(prediction, case)
    observed, trace, scope = _EXPERIMENTS[case.split("-")[0]](case)
    matched = None if prediction is None else prediction == observed
    return dict(library=VERSION, case=case, prediction=prediction, observed=observed,
                matched=matched, trace=trace, scope=scope)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list", help="Show available IDs and concepts")
    ask = sub.add_parser("ask", help="Read one prompt without running the experiment")
    ask.add_argument("case", choices=CASES)
    run = sub.add_parser("run", help="Compare one prediction or request a demonstration")
    run.add_argument("case", choices=CASES)
    choice = run.add_mutually_exclusive_group(required=True)
    choice.add_argument("--predict", type=int, help="Your prediction before seeing the observation")
    choice.add_argument("--demo", action="store_true", help="Show the observation without scoring a guess")
    args = parser.parse_args()
    if args.action == "list":
        for name, item in CASES.items():
            print(name, item.topic, item.scenario, sep="\t")
    elif args.action == "ask":
        print(question(args.case))
    else:
        try:
            result = run_case(args.case, args.predict)
        except ValueError as exc:
            parser.error(str(exc))
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
