import os
from pathlib import Path

class Workspace:
    def __init__(self, root: Path | None = None):
        override = root or os.environ.get("STUDIO_REPO_ROOT")
        self.root = Path(override).resolve() if override else next(
            p for p in Path(__file__).resolve().parents if (p / "workspace.yaml").is_file())
        self.paths = dict(line.split(":", 1) for line in
                          (self.root / "workspace.yaml").read_text().splitlines()
                          if line.strip() and not line.lstrip().startswith("#"))

    def resolve(self, key: str) -> Path:
        return self.root / self.paths[key].strip()
