"""Human sign-off of the stages that no file or registry can judge."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
from .adapter import InvalidDocument
from .proposals import now


def label(en, zh):
    return dict(en=en, zh=zh)


class Signoffs:
    """Append-only log of sign-offs; the last event of a stage counts."""

    def __init__(self, directory, root):
        self.path, self.root = Path(directory) / "signoffs.jsonl", Path(root)
        self._digests = {}

    def digest(self, name):
        """SHA-256 of an evidence file, or None when it is gone."""
        path = self.root / name
        try:
            stat = path.stat()
            key = (stat.st_mtime_ns, stat.st_size)
            if self._digests.get(name, (None,))[0] != key:
                with path.open("rb") as stream:
                    self._digests[name] = (key, hashlib.file_digest(stream, "sha256").hexdigest())
            return self._digests[name][1]
        except OSError:
            return None

    def evidence(self, names):
        """Checked evidence paths with their digests."""
        if not isinstance(names, list) or not names or not all(isinstance(n, str) and n.strip() for n in names):
            raise InvalidDocument("signoff", "evidence", "At least one evidence file is required")
        rows = {}
        for name in names:
            path = Path(name.strip())
            if path.is_absolute() and path.is_relative_to(self.root):
                path = path.relative_to(self.root)
            if path.is_absolute() or ".." in path.parts:
                raise InvalidDocument(name, "evidence", "Path must be inside the repository")
            digest = self.digest(str(path)) if (self.root / path).is_file() else None
            if digest is None:
                raise InvalidDocument(str(path), "evidence", "File not found")
            rows[str(path)] = dict(path=str(path), sha256=digest)
        return list(rows.values())

    def current(self, task_id):
        """The valid record of each signed stage."""
        if not self.path.exists():
            return {}
        records = {}
        with self.path.open() as stream:
            fcntl.flock(stream, fcntl.LOCK_SH)
            for index, line in enumerate(stream, 1):
                try:
                    row = json.loads(line)
                    if row["event"] not in ("signed", "withdrawn"):
                        raise ValueError("Unknown event")
                    key = (row["task_id"], row["stage_id"])
                    if row["event"] == "withdrawn":
                        records.pop(key, None)
                        continue
                    records[key] = dict(by=row["by"], time=row["time"], note=row["note"],
                                        evidence=[dict(path=e["path"], sha256=e["sha256"]) for e in row["evidence"]])
                except (ValueError, KeyError, TypeError) as exc:
                    raise InvalidDocument(self.path.name, f"line {index}", str(exc)) from exc
        return {stage: record for (task, stage), record in records.items() if task == task_id}

    def append(self, **row):
        with self.path.open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            stream.write(json.dumps(dict(time=now(), **row), ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    def apply(self, task_id, order, signable, states):
        """Set the status of the signable stages; a sign-off holds while all earlier stages pass."""
        records, waits_for = self.current(task_id), None
        for stage_id in order:
            state = states[stage_id]
            if stage_id in signable:
                record = records.get(stage_id)
                changed = [e["path"] for e in record["evidence"] if self.digest(e["path"]) != e["sha256"]] if record else []
                state["signoff"] = dict(waits_for=waits_for, record=record, changed=changed)
                if state["status"] == "failed":
                    pass
                elif waits_for:
                    if record:
                        state.update(status="locked", summary=label(f"Signed off, but {waits_for} is not passed", f"已簽核，但 {waits_for} 尚未通過"))
                elif changed:
                    state.update(status="needs_human", summary=label("Evidence changed after the sign-off: " + ", ".join(changed), "簽核後證據檔案已改變：" + "、".join(changed)))
                elif record:
                    state.update(status="passed", summary=label(f"Signed off by {record['by']}", f"由 {record['by']} 簽核"))
                else:
                    state.update(status="needs_human", summary=label("Waits for your sign-off", "等你簽核"))
            if state["status"] != "passed":
                waits_for = waits_for or stage_id
