import asyncio
import hmac
import json
import ipaddress
import re
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
import yaml
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from .adapter import NotSupported, InvalidDocument, GenerationError
from .service import StudioService, Conflict
from .media import MediaError
from .comments import HeldDirection, direction_reasons, validate_text

def loopback_host(host: str) -> bool:
    match = re.fullmatch(r"(localhost|[0-9.]+|\[[0-9a-fA-F:.]+\])(?::[0-9]+)?", host, re.IGNORECASE)
    if not match:
        return False
    name = match.group(1)
    if name.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(name.strip("[]")).is_loopback
    except ValueError:
        return False

def error_response(message, code, file=None, path=None, headers=None):
    return JSONResponse(dict(error=message, file=file, path=path, status=code), code, headers=headers)


def create_app(service: StudioService, token: str, web_dir: Path) -> FastAPI:
    app = FastAPI()
    @app.middleware("http")
    async def authenticate(request, call_next):
        if not loopback_host(request.headers.get("host", "")):
            return error_response("Invalid host", 400)
        if request.method in ("POST", "PUT", "DELETE") and not hmac.compare_digest(request.headers.get("X-Studio-Token", ""), token):
            return error_response("Invalid studio token", 403)
        response = await call_next(request)
        if not request.url.path.startswith("/api/"):
            # Without this a browser may run old scripts after the Studio was updated.
            response.headers["Cache-Control"] = "no-cache"
        return response

    for error, code in [(ValueError, 400), (TypeError, 400), (yaml.YAMLError, 400), (RequestValidationError, 400), (KeyError, 404),
                        (FileNotFoundError, 404), (NotSupported, 409), (Conflict, 409)]:
        def handler(request, exc, code=code):
            return error_response(str(exc), code)
        app.add_exception_handler(error, handler)

    @app.exception_handler(GenerationError)
    def generation_error(request, exc):
        if hasattr(exc,"reason"):
            return JSONResponse(dict(error=str(exc),file=exc.file,path=exc.path,status=exc.status,reason=exc.reason),exc.status)
        return error_response(str(exc), exc.status, exc.file, exc.path)

    @app.exception_handler(InvalidDocument)
    def invalid_document(request, exc):
        return error_response(str(exc), 422, exc.file, exc.path)

    @app.exception_handler(HTTPException)
    def http_error(request, exc):
        return error_response(str(exc.detail), exc.status_code, headers=exc.headers)

    @app.exception_handler(Exception)
    def unexpected(request, exc):
        return error_response("Internal server error", 500)

    @app.exception_handler(HeldDirection)
    def held_direction(request, exc):
        return JSONResponse(dict(error=str(exc), reasons=exc.reasons, status=422), 422)

    @app.get("/api/tasks/{tid}/values")
    def values(tid: str):
        return service.adapter.physical_values(tid)

    @app.post("/api/tasks/{tid}/values/propose")
    def propose_values(tid: str, body: dict):
        from .annotation import propose_values
        return propose_values(service,tid,body)

    @app.get("/api/tasks/{tid}/annotation")
    def annotation(tid: str):
        return service.annotations.get(tid)

    @app.put("/api/tasks/{tid}/annotation")
    def edit_annotation(tid: str, body: dict):
        return service.annotations.edit(tid, body)

    @app.post("/api/tasks/{tid}/annotation/phases/{pid}/confirm")
    def confirm_annotation(tid: str, pid: str, body: dict):
        return service.annotations.confirm(tid, pid, body.get("version"))

    @app.post("/api/tasks/{tid}/annotation/redraft")
    def redraft_annotation(tid: str, body: dict):
        return service.annotations.redraft(tid,body)

    @app.post("/api/tasks/{tid}/annotation/propose")
    def propose_annotation(tid: str):
        return service.annotations.propose(tid)

    @app.post("/api/tasks/{tid}/annotation/suggest")
    def suggest_annotation(tid: str, body: dict):
        from .prompt import run_annotation_prompt
        return run_annotation_prompt(service,tid,body)

    @app.get("/api/tasks/{tid}/comments")
    def comments(tid: str, stage: str | None = None, status: str | None = None):
        return service.list_comments(tid, status, stage)

    @app.post("/api/tasks/{tid}/comments/check")
    def check_direction(tid: str, body: dict):
        if tid not in {task.id for task in service.adapter.list_tasks()}:
            raise KeyError(tid)
        text = body.get("text")
        validate_text(text)
        return {"reasons": direction_reasons(text, service.adapter.direction_terms())}

    @app.post("/api/tasks/{tid}/comments")
    def create_comment(tid: str, body: dict):
        return service.create_comment(tid, body.get("stage_id"), body.get("item"), body.get("kind"), body.get("text"), body.get("item_label"))

    @app.post("/api/comments/{id}/reply")
    def reply_comment(id: str, body: dict):
        return service.reply_comment(id, body.get("text"))

    @app.post("/api/comments/{id}/resolve")
    def resolve_comment(id: str):
        return service.resolve_comment(id)

    @app.post("/api/comments/{id}/reopen")
    def reopen_comment(id: str):
        return service.reopen_comment(id)

    @app.get("/")
    def index():
        return HTMLResponse((web_dir / "index.html").read_text().replace("STUDIO_TOKEN", token))

    @app.get("/api/info")
    def info(): return service.info()
    @app.get("/api/tasks")
    def tasks():
        return service.list_tasks()
    @app.get("/api/tasks/{tid}")
    def task(tid: str):
        result = service.get_task(tid)
        try:
            service.adapter.validate_documents(tid)
        except InvalidDocument as exc:
            field = " > ".join(part for part in (exc.file, exc.path) if part)
            result["stages"][0]["summary"] = f"{field}: {exc} (422)"
        return result
    @app.get("/api/tasks/{tid}/documents/{doc}")
    def document(tid: str, doc: str):
        return service.read_document(tid, doc)
    @app.post("/api/tasks/{tid}/documents/{doc}/check")
    def check(tid: str, doc: str):
        service.adapter.validate_documents(tid)
        return service.run_check(tid, doc)
    @app.post("/api/tasks/{tid}/documents/{doc}/proposals")
    def propose(tid: str, doc: str, body: dict):
        if "text" in body:
            return service.propose_text(tid, doc, body["text"], "human", body.get("note", ""))
        if "replace" in body:
            replacement = body["replace"]
            if (not isinstance(replacement, dict) or not isinstance(replacement.get("path"), list)
                    or not replacement["path"] or "value" not in replacement):
                file = service.read_document(tid, doc)["ref"]["path"]
                return error_response("Replacement requires path and value", 400, file, "replace")
            return service.propose_replacement(tid, doc, replacement["path"], replacement["value"], "human", body.get("note", ""))
        if "answer" in body:
            return service.answer_question(tid, doc, body["answer"], "human")
        if "edits" in body:
            return service.propose_fields(tid, doc, body["edits"], "human", body.get("note", ""))
        if "path" not in body or "value" not in body:
            raise ValueError("Proposal requires text or both path and value")
        return service.propose_field(tid, doc, body["path"], body["value"], "human", body.get("note", ""))
    @app.post("/api/tasks/{tid}/documents/{doc}/prompt")
    def prompt(tid: str, doc: str, body: dict):
        if "instruction" not in body:
            raise ValueError("Prompt requires instruction")
        return service.prompt_edit(tid, doc, body["instruction"])
    @app.get("/api/tasks/{tid}/readiness")
    def readiness(tid: str):
        service.adapter.validate_documents(tid)
        return service.get_readiness(tid)
    @app.get("/api/tasks/{tid}/stages/{stage}/readiness")
    def stage_readiness(tid: str, stage: str):
        service.adapter.validate_documents(tid)
        return service.stage_readiness(tid, stage)

    @app.post("/api/tasks/{tid}/stages/{stage}/generate")
    def generate(tid: str, stage: str):
        service.adapter.validate_documents(tid)
        return service.generate_stage(tid, stage)

    @app.post("/api/tasks/{tid}/stages/{stage}/signoff")
    def sign_off(tid: str, stage: str, body: dict):
        return service.sign_off(tid, stage, body)

    @app.post("/api/tasks/{tid}/stages/{stage}/signoff/withdraw")
    def withdraw_signoff(tid: str, stage: str, body: dict):
        return service.withdraw_signoff(tid, stage, body)

    @app.get("/api/tasks/{tid}/stages/{stage}/analysis")
    def analysis(tid: str, stage: str, item: str | None = None):
        return service.analysis(tid, stage, item)

    @app.get("/api/tasks/{tid}/stages/{stage}/analysis/media/{mid}")
    def analysis_media(tid: str, stage: str, mid: str):
        try:
            path = service.analysis_media_path(tid, stage, mid)
        except MediaError as exc:
            return error_response(str(exc), 422)
        return FileResponse(path, media_type="image/png" if path.suffix.lower() == ".png" else "image/jpeg")

    @app.get("/api/tasks/{tid}/episodes")
    def episodes(tid: str, text: str = "", task: str = "", outcome: str = "",
                 limit: int = 100, offset: int = 0):
        return service.list_episodes(tid, dict(text=text, task=task, outcome=outcome,
                                               limit=limit, offset=offset))

    @app.get("/api/tasks/{tid}/episodes/{eid}")
    def episode(tid: str, eid: str):
        return service.get_episode(tid, eid)

    @app.get("/api/tasks/{tid}/episodes/{eid}/media/{mid}")
    def media(tid: str, eid: str, mid: str, request: Request):
        path = service.media_path(tid, eid, mid)
        try:
            path = service.media_cache.prepare(path)
        except MediaError as exc:
            return error_response(str(exc), 415, "media", mid)
        media_type = "video/webm" if path.suffix.lower() == ".webm" else "video/mp4"
        size = path.stat().st_size
        headers = {"Accept-Ranges": "bytes"}
        raw = request.headers.get("range")
        if raw is None:
            return FileResponse(path, media_type=media_type, headers=headers)
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", raw)
        start, end = size, -1
        if match and any(match.groups()):
            first, last = match.groups()
            if first:
                start, end = int(first), min(int(last), size-1) if last else size-1
            elif int(last):
                start, end = max(0, size-int(last)), size-1
        if not 0 <= start <= end < size:
            return error_response("Invalid media range", 416,
                                  headers={**headers, "Content-Range": f"bytes */{size}"})
        def chunks():
            with path.open("rb") as stream:
                stream.seek(start)
                remaining = end-start+1
                while remaining:
                    chunk = stream.read(min(remaining, 65536))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk
        headers.update({"Content-Range": f"bytes {start}-{end}/{size}",
                        "Content-Length": str(end-start+1)})
        return StreamingResponse(chunks(), status_code=206, media_type=media_type, headers=headers)

    @app.get("/api/tasks/{tid}/results")
    def results(tid: str): return service.results(tid)
    @app.get("/api/tasks/{tid}/runs")
    def runs(tid: str): return service.runs(tid)
    @app.post("/api/tasks/{tid}/runs")
    def launch(tid: str, body: dict):
        if not isinstance(body.get("stage_id"), str) or not isinstance(body.get("spec", {}), dict):
            raise ValueError("Launch requires stage_id and an object spec")
        return service.launch(tid, body["stage_id"], body.get("spec", {}))
    @app.post("/api/runs/{rid}/stop")
    def stop(rid: str): return service.stop(rid)
    @app.get("/api/runs/{rid}/events")
    def events(rid: str, after: int = 0): return service.run_events(rid, after)
    @app.get("/api/runs/{rid}/stream")
    def stream(rid: str):
        service.run_info(rid)
        async def generate():
            after = 0
            while True:
                run = await asyncio.to_thread(service.run_info, rid)
                for event in await asyncio.to_thread(service.run_events, rid, after):
                    after = event["seq"]
                    yield "data: " + json.dumps(event) + "\n\n"
                if run["state"] not in ("running", "queued"):
                    yield "event: end\ndata: " + json.dumps(run) + "\n\n"
                    break
                await asyncio.sleep(.1)
        return StreamingResponse(generate(), media_type="text/event-stream")
    @app.get("/api/proposals")
    def proposals(task: str | None = None, status: str | None = None):
        return service.list_proposals(task, status)
    @app.get("/api/proposals/{pid}")
    def proposal(pid: str): return service.get_proposal(pid)
    @app.post("/api/proposals/{pid}/apply")
    def apply(pid: str, body: dict): return service.apply_proposal(pid, body.get("approved_by", ""))
    @app.post("/api/proposals/{pid}/reject")
    def reject(pid: str, body: dict): return service.reject_proposal(pid, body.get("by", "human"), body.get("reason", ""))
    app.mount("/", StaticFiles(directory=web_dir), name="web")
    return app
