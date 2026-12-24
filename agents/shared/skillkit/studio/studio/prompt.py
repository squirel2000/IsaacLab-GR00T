import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from .service import Conflict

def run_prompt(service, task_id: str, doc_id: str, instruction: str, annotation=None) -> list:
    config = service.config.get("prompt", {})
    command = config.get("command", [])
    if not command:
        raise Conflict("prompt.command is not set in the Studio config; Claude or Codex cannot draft changes")
    doc = service.read_document(task_id, doc_id)
    before = {p["id"] for p in service.list_proposals()}
    with tempfile.TemporaryDirectory() as directory:
        prompt = Path(directory) / "prompt.txt"
        prompt.write_text(json.dumps({"task": task_id, "doc_id": doc_id, "text": doc["text"],
                                      "instruction": instruction, "annotation": annotation}) +
                          ("\ncall suggest_annotation only; never confirm or write files" if annotation else "\ncall the propose_edit or propose_field_edit tool; never write files"))
        mcp = Path(directory) / "mcp.json"
        args = ["-m", "studio", "mcp", "--adapter", service.adapter.name]
        if service.config.get("config_path"):
            args += ["--config", service.config["config_path"]]
        mcp.write_text(json.dumps({"mcpServers": {"studio": {"command": sys.executable,
            "args": args, "env": {"PYTHONPATH": str(Path(__file__).resolve().parents[1]),
                                "STUDIO_STATE_DIR": str(service.store.directory),
                                "STUDIO_REPO_ROOT": str(service.root)}}}}))
        env = {**os.environ, "STUDIO_STATE_DIR": str(service.store.directory),
               "STUDIO_REPO_ROOT": str(service.root)}
        try:
            subprocess.run([arg.replace("{prompt_file}", str(prompt)).replace("{mcp_config}", str(mcp))
                            for arg in command], cwd=service.root, env=env,
                           timeout=config.get("timeout", 300), check=True, capture_output=True)
        except (subprocess.SubprocessError, OSError) as exc:
            raise Conflict(f"Prompt provider failed: {exc}") from exc
    return [p for p in service.list_proposals(task_id) if p["id"] not in before and p["doc_id"] == doc_id]


def run_annotation_prompt(service, task_id, body):
    from .adapter import InvalidDocument
    view=service.annotations.get(task_id)
    instruction=body.get("instruction","Draft the phase")
    if not isinstance(instruction,str):
        raise InvalidDocument("annotation","instruction","Expected text")
    phase=body.get("phase")
    if phase is not None and not any(p["id"]==phase for p in view["annotation"]["phases"]):
        raise InvalidDocument("annotation","phase","Unknown phase")
    if phase is not None:
        instruction="Draft phase "+phase+". "+instruction
    run_prompt(service,task_id,"task_card",instruction,view)
    return service.annotations.get(task_id)
