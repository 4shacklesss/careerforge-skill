"""Replay a learning journal. Keep first answers, assistance and later edits separate."""

import re
import unicodedata

if __package__:
    from . import lab
else:
    import lab


_KINDS = {"lesson", "hint", "counterexample", "demo", "answer", "review", "feedback"}
_NEW = object()
_FORBIDDEN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e\u2066-\u2069]")


def require(test, message="练习记录不符合格式"):
    if not test:
        raise ValueError(message)


def _fields(obj, required, optional=()):
    keys = set(required) | {"type", "id"}
    require(keys <= obj.keys() <= keys.union(optional), "练习记录字段不全或含未知字段")


def _text(obj, key, size=5000):
    raw = obj[key]
    require(isinstance(raw, str) and raw.strip() and len(raw) <= size and not _FORBIDDEN.search(raw),
            "文字为空、过长或含有控制字符")
    return raw


def _key(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _counts():
    return {"independent": 0, "assisted": 0, "repeat": 0, "pending": 0}


class Practice:
    """Build a view from events without trusting user-supplied scores or status flags."""

    def __init__(self):
        self.sessions = {}
        self.scenarios = set()
        self.prompts = set()
        self.mistakes = []

    def apply(self, event, *, proof=_NEW):
        require(isinstance(event, dict))
        sid, action = event.get("id"), event.get("type")
        require(isinstance(sid, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", sid),
                "练习 ID 需为简短字母数字标识")
        if action == "start":
            result = {"id": sid, "event": action}
            self._start(event, proof, result)
            return result

        session = self.sessions.get(sid)
        require(session is not None, "请先记录当前题目")
        if action == "help":
            _fields(event, {"kind"}, {"text"})
            require(_text(event, "kind", 24) in _KINDS, "未知的帮助类型")
            if "text" in event:
                _text(event, "text")
            session["help"].append(dict(event))
        elif action == "answer":
            return self._answer(session, event, proof)
        elif action == "correction":
            self._correct(session, event)
        else:
            raise ValueError("未知的练习事件")
        return {"id": sid, "event": action}

    def _start(self, event, proof, result):
        sid = event["id"]
        require(sid not in self.sessions, "请使用未占用的练习 ID")
        session = dict(event, help=[], attempts=[], corrections=[])
        if "case" in event:
            _fields(event, {"case", "level"}, {"transferOf"})
            name = _text(event, "case", 24)
            exercise = lab.describe(name)
            if proof is not _NEW:
                require(proof == exercise, "历史题目缺失或版本冲突，请保留原始备份")
                exercise = proof
            session.update(mode="lab", **exercise)
            result["exercise"] = exercise
        else:
            _fields(event, {"mode", "topic", "scenario", "question", "level"}, {"source", "transferOf"})
            require(_text(event, "mode", 16) in {"project", "star", "report"})
            _text(event, "question")
            _text(event, "topic", 128)
            _text(event, "scenario", 256)
            if "source" in event:
                _text(event, "source", 600)
        require(type(event["level"]) is int and 1 <= event["level"] <= 5, "起点须为 1 到 5")
        scene = (_key(session["topic"]), _key(session["scenario"]))
        prompt = _key(session["question"])
        session["repeat"] = prompt in self.prompts

        if "transferOf" in event:
            parent = self.sessions.get(_text(event, "transferOf", 64))
            require(parent and parent["attempts"], "换题前请先保留上一题的回答")
            require(scene[0] == _key(parent["topic"]), "迁移题应检验同一概念")
            require(scene not in self.scenarios and not session["repeat"], "旧题或同场景不能算新迁移")
        self.prompts.add(prompt)
        self.scenarios.add(scene)
        self.sessions[sid] = session

    def _answer(self, session, event, proof):
        measured = session["mode"] == "lab"
        _fields(event, {"quote", "prediction"} if measured else {"quote"}, {"reason", "action"})
        for field in ("quote", "reason", "action"):
            if field in event:
                _text(event, field)
        number = len(session["attempts"]) + 1
        helped = session["level"] == 1 or bool(session["help"] or session["corrections"])
        # A previous run has already shown the numeric observation for this prompt.
        helped = helped or (measured and number > 1)
        if number > 1:
            stage = "revision"
        elif session["repeat"]:
            stage = "repeat"
        else:
            stage = "assisted" if helped else "independent"
        result = {"id": event["id"], "event": "answer", "attempt": number,
                  "stage": stage, "assisted": helped, "helpCount": len(session["help"])}
        if measured:
            require(type(event["prediction"]) is int, "实验题需保留本人作答的整数预测")
            if proof is _NEW:
                result["experiment"] = lab.run_case(session["case"], event["prediction"])
            else:
                result["experiment"] = lab.read_observation(session["case"], event["prediction"], proof)
        session["attempts"].append({**event, **result})
        return result

    def _correct(self, session, event):
        _fields(event, {"attempt", "cause", "revision", "evidence", "confirmed"}, {"reason", "action"})
        require(event["confirmed"] is True, "只有本人核对过的错因才能入册")
        number = event["attempt"]
        require(type(number) is int and 1 <= number <= len(session["attempts"]), "请关联已保存的原答序号")
        for field in ("cause", "revision", "evidence", "reason", "action"):
            if field in event:
                _text(event, field)
        require(event not in session["corrections"], "这条修正已保留")
        session["corrections"].append(dict(event))
        self.mistakes.append({"id": session["id"], "topic": session["topic"], "question": session["question"],
                              "original": session["attempts"][number - 1], "correction": dict(event)})

    def next_case(self, sid):
        """Return only the new question. The previous explanation stays out of the prompt."""
        parent = self.sessions.get(sid)
        require(parent and parent["attempts"], "需先提供一次练习的 ID 和首答")
        topic = _key(parent["topic"])
        for name, case in lab.CASES.items():
            if (_key(case.topic) == topic and (topic, _key(case.scenario)) not in self.scenarios
                    and _key(case.question) not in self.prompts):
                return {"transferOf": sid, "case": name, "question": case.question}
        return {"transferOf": sid, "case": None, "topic": parent["topic"]}

    def summary(self):
        """Return denominators and raw counts only, never certify mastery."""
        first, transfer = _counts(), _counts()
        revisions = {"total": 0, "assisted": 0}
        counts = {kind: {"predictions": 0, "matched": 0}
                  for kind in ("independent", "assisted", "repeat", "revision", "independentTransfer")}
        for session in self.sessions.values():
            attempts = session["attempts"]
            bucket = attempts[0]["stage"] if attempts else "pending"
            first[bucket] += 1
            if "transferOf" in session:
                transfer[bucket] += 1
            for attempt in attempts:
                stage = attempt["stage"]
                if stage == "revision":
                    revisions["total"] += 1
                    revisions["assisted"] += int(attempt["assisted"])
                if "experiment" in attempt:
                    keys = [stage]
                    if "transferOf" in session and stage == "independent":
                        keys.append("independentTransfer")
                    for key in keys:
                        counts[key]["predictions"] += 1
                        counts[key]["matched"] += int(attempt["experiment"]["matched"])
        return {"sessions": len(self.sessions), "first": first, "transferFirst": transfer,
                "revisions": revisions, "confirmedCorrections": len(self.mistakes), "lab": counts}
