import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from .model import Proposal

def now() -> str:
    return datetime.now(timezone.utc).isoformat()

def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()

def atomic_write(path: Path, text: str) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(text.encode())
            stream.flush()
            os.fsync(stream.fileno())
            if path.exists():
                temp.chmod(path.stat().st_mode & 0o777)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)

class ProposalStore:
    def __init__(self, directory: Path):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)

    def save(self, proposal: Proposal) -> None:
        atomic_write(self.directory / (proposal.id + ".json"), json.dumps(proposal.to_dict()))

    def get(self, pid: str) -> Proposal:
        if not pid.isalnum():
            raise KeyError(pid)
        return Proposal(**json.loads((self.directory / (pid + ".json")).read_text()))

    def audit_rows(self) -> list[dict]:
        path = self.directory / "audit.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def list(self) -> list[Proposal]:
        return [self.get(p.stem) for p in sorted(self.directory.glob("*.json"))]

    def audit(self, row: dict) -> None:
        with (self.directory / "audit.jsonl").open("a") as stream:
            stream.write(json.dumps(row) + "\n")
