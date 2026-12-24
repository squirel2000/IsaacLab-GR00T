"""Persistent discussion threads and direction validation."""
import fcntl
import json
import os
import re
import uuid
from .adapter import InvalidDocument
from .proposals import now


def direction_reasons(text, terms=()):
    number = r"[-+−]?(?:\d+(?:\.\d+)?|\.\d+)"
    patterns = {
        "amount": rf"(?<![a-zA-Z0-9_.]){number}\s*(?:km/h|m/s|cm/s|mm/s|mm|cm|km|m|deg(?:rees?)?|rad|ms|s(?:ec(?:onds?)?)?|min(?:utes?)?|hours?|N|newtons?|kgf|kg|g|inch(?:es)?|in|%|％|英吋|公斤|公克|rpm|°|公尺/秒|公分/秒|米/秒|公里/小時|毫米|公釐|厘米|公分|公尺|公里|米|度|弧度|毫秒|秒|分鐘|小時|牛頓)(?![a-zA-Z])",
        "coordinate": rf"\b[xyz]\s*=\s*{number}|[\[(]\s*{number}\s*[,，]\s*{number}(?:\s*[,，]\s*{number})*\s*[\])]",
        "simulator": r"_diag\w*|ground\s+truth|真值|\bGT\b" + "".join("|" + re.escape(t) for t in terms if t),
    }
    return [dict(reason=reason, text=m.group()) for reason, pattern in patterns.items()
            for m in re.finditer(pattern, text, re.IGNORECASE)]


class HeldDirection(ValueError):
    def __init__(self, reasons):
        self.reasons = reasons
        super().__init__("Direction contains restricted details")


def validate_text(text):
    if not isinstance(text, str) or not 1 <= len(text) <= 4000 or not text.strip():
        raise ValueError("Text must contain 1 to 4000 characters")


class CommentStore:
    def __init__(self, directory):
        self.path = directory / "comments.jsonl"

    def _replay(self, stream):
        threads = {}
        stream.seek(0)
        for index, line in enumerate(stream, 1):
            try:
                event = json.loads(line)
                tid = event["thread_id"]
                if not isinstance(tid, str) or not tid:
                    raise ValueError("Invalid thread id")
                kind = event["event"]
                message = {k: event[k] for k in ("id", "time", "author")}
                if not all(isinstance(v,str) for v in message.values()):
                    raise ValueError("Invalid event metadata")
                if kind == "created":
                    validate_text(event["text"])
                    if event["kind"] not in ("comment","direction") or not all(isinstance(event[k],str) for k in ("task_id","stage_id")):
                        raise ValueError("Invalid thread fields")
                    if tid in threads:
                        raise ValueError("Duplicate thread")
                    threads[tid] = {**{k: event[k] for k in ("task_id", "stage_id", "item", "kind", "text", "author", "time")},
                                    "item_label": event.get("item_label"), "id": tid, "status": "open", "messages": [], "proposal_ids": []}
                else:
                    thread = threads[tid]
                    if kind == "replied":
                        validate_text(event["text"])
                        message["text"] = event["text"]
                        if event.get("proposal_id"):
                            thread["proposal_ids"].append(event["proposal_id"])
                    elif kind in ("picked_up", "resolved", "reopened"):
                        thread["status"] = {"picked_up": "picked_up", "resolved": "resolved", "reopened": "open"}[kind]
                    else:
                        raise ValueError("Unknown event")
                    thread["messages"].append({**message, "event": kind})
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                raise InvalidDocument(self.path.name, f"line {index}", str(exc)) from exc
        return threads

    def list(self):
        if not self.path.exists():
            return []
        with self.path.open("rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_SH)
            return list(self._replay(stream).values())

    def append(self, tid, author, events):
        with self.path.open("a+b") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            threads = self._replay(stream)
            if events[0]["event"] != "created" and tid not in threads:
                raise KeyError(tid)
            for event in events:
                if event["event"] == "picked_up" and threads[tid]["status"] != "open":
                    continue
                row = dict(id=uuid.uuid4().hex, thread_id=tid, time=now(), author=author, **event)
                stream.write((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
            return self._replay(stream)[tid]
