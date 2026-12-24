import shutil
import tempfile
from pathlib import Path
from studio.workspace import Workspace
from studio.adapters import ADAPTERS
from studio.service import StudioService

def service(test, name, copy=False):
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    ws = Workspace()
    if copy or name == "packing":  # The Packing documents are live; the tests use the frozen ones.
        shutil.copy2(ws.root / "workspace.yaml", root)
        for key in ("skillkit", "commons", "openarm_agentbot"):
            source = ws.resolve(key)
            target = root / source.relative_to(ws.root)
            target.mkdir(parents=True)
            for sub in {"skillkit": ["examples", "tools", "references", "studio/tests/fixtures"],
                        "commons": ["environments", "embodiments", "failures", "sensors"],
                        "openarm_agentbot": ["registry"]}[key]:
                shutil.copytree(source / sub, target / sub)
        shutil.copytree(ws.resolve("skillkit") / "tests/fixtures/pouch_workspace/agents", root / "agents", dirs_exist_ok=True)
        ws = Workspace(root)
    return StudioService(ADAPTERS[name](ws, {}), root / "state", ws.root)
