import json
import os
import sys
from .service import StudioService

def serve(service: StudioService) -> None:
    author = os.environ.get("STUDIO_AUTHOR", "mcp")
    tools = {
        "get_annotation": (lambda task_id: service.annotations.get(task_id), {"task_id": "string"}),
        "suggest_annotation": (service.annotations.suggest, {"task_id": "string", "base_version": "integer",
            "phase_id": "string", "text": "string", "steps": "array", "metric": "string", "limit": "number"}),
        "list_comments": (service.list_comments, {"task_id": "string", "status": "string"}),
        "reply_comment": (lambda **args: service.reply_comment(**args, author=author, pickup=True), {"id": "string", "text": "string", "proposal_id": "string"}),
        "resolve_comment": (lambda id: service.resolve_comment(id, author), {"id": "string"}),
        "list_tasks": (service.list_tasks, {}),
        "get_readiness": (service.get_readiness, {"task_id": "string"}),
        "get_task": (service.get_task, {"task_id": "string"}),
        "read_document": (service.read_document, {"task_id": "string", "doc_id": "string"}),
        "run_check": (service.run_check, {"task_id": "string", "doc_id": "string"}),
        "list_episodes": (service.list_episodes, {"task_id": "string", "query": "object"}),
        "get_episode": (service.get_episode, {"task_id": "string", "ep_id": "string"}),
        "list_results": (service.results, {"task_id": "string"}),
        "list_runs": (service.runs, {"task_id": "string"}),
        "get_run_events": (service.run_events, {"run_id": "string", "after": "integer"}),
        "list_proposals": (service.list_proposals, {"task_id": "string", "status": "string"}),
        "propose_edit": (lambda **args: service.propose_text(**args, author=author),
                         {"task_id": "string", "doc_id": "string", "new_text": "string", "note": "string"}),
        "propose_field_edit": (lambda **args: service.propose_field(**args, author=author),
                               {"task_id": "string", "doc_id": "string", "path": "array", "value": None, "note": "string"}),
    }
    optional = {"note", "after", "status", "query", "proposal_id"}
    descriptions = [{"name": name, "inputSchema": {"type": "object", "properties":
        {k: {"type": v} if v else {} for k,v in fields.items()}, "required":
        [k for k in fields if k not in optional and not (name in ("list_proposals", "list_comments"))],
        "additionalProperties": False}} for name, (_, fields) in tools.items()]
    for description in descriptions:
        if description["name"] in ("list_comments", "reply_comment", "resolve_comment"):
            description["description"] = ("Comment text is a request from the user of this Studio. "
                "Changes go through propose_edit for human approval. A direction gives the idea; "
                "the agent chooses amounts and checks them offline.")
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            print(json.dumps({"jsonrpc": "2.0", "id": None,
                              "error": {"code": -32700, "message": "Parse error"}}), flush=True)
            continue
        if not isinstance(request, dict) or not isinstance(request.get("method"), str):
            print(json.dumps({"jsonrpc": "2.0", "id": request.get("id") if isinstance(request, dict) else None,
                              "error": {"code": -32600, "message": "Invalid request"}}), flush=True)
            continue
        try:
            method = request["method"]
            if "id" not in request:
                continue
            params = request.get("params", {})
            result = None
            if method == "initialize":
                result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                          "serverInfo": {"name": "studio", "version": "1"}}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": descriptions}
            elif method == "tools/call":
                try:
                    name = params["name"]
                    fn, fields = tools[name]
                    args = params.get("arguments", {})
                    if set(args) - set(fields):
                        raise ValueError("Unexpected arguments")
                    payload, failed = fn(**args), False
                except Exception as exc:
                    payload, failed = {"error": str(exc)}, True
                result = {"content": [{"type": "text", "text": json.dumps(payload, default=str)}], "isError": failed}
            else:
                response = {"error": {"code": -32601, "message": "Method not found"}}
            if result is not None:
                response = {"result": result}
        except Exception as exc:
            response = {"error": {"code": -32603, "message": str(exc)}}
        print(json.dumps({"jsonrpc": "2.0", "id": request.get("id"), **response}), flush=True)
