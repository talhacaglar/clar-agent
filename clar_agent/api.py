import os
from datetime import date
from pathlib import Path
from threading import RLock
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import agent, model, proposals
from . import planner as pl
from . import workspace as ws

PORT = int(os.getenv("CLAR_PORT", "8765"))
BASE = f"127.0.0.1:{PORT}"
STATIC = Path(__file__).with_name("static")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
lock = RLock()


@app.middleware("http")
async def local(request: Request, call_next):
    h = request.headers
    if h.get("host") != BASE or h.get("origin", f"http://{BASE}") != f"http://{BASE}":
        return JSONResponse({"error": "Yerel adres gerekli."}, 403)
    if request.method != "GET" and (
        h.get("x-clar") != "1" or h.get("content-type", "").split(";")[0] != "application/json"
    ):
        return JSONResponse({"error": "Geçersiz istek."}, 403)
    r = await call_next(request)
    r.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'",
        }
    )
    return r


@app.exception_handler(ValueError)
def invalid(request, exc):
    return JSONResponse({"error": str(exc)}, 400)


@app.exception_handler(OSError)
def unavailable(request, exc):
    return JSONResponse({"error": "Yerel uygulama veya dosya açılamadı."}, 503)


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/api/state")
def state():
    with lock:
        key, name = model.config()
        return dict(**pl.state(), projects=ws.projects(), configured=bool(key), model_name=name)


class Plan(BaseModel):
    q: str = Field(default="", max_length=320)
    minutes: int = Field(default=45, ge=1, le=240)
    task: int | None = Field(default=None, gt=0)
    project: str = ""
    skip: list[str] = Field(default_factory=list, max_length=300)


@app.post("/api/plan")
def plan(req: Plan):
    with lock:
        return pl.plan(**req.model_dump())


class Add(BaseModel):
    title: str = Field(min_length=1, max_length=180)
    priority: Literal["high", "medium", "low"] = "medium"
    estimate: int | None = Field(default=None, ge=1, le=240)
    due: date | None = None
    project: str = ""


@app.post("/api/tasks")
def add(req: Add):
    with lock:
        return {"id": pl.add_task(**req.model_dump())}


class Note(BaseModel):
    project: str = ""
    task: int | None = Field(default=None, gt=0)
    text: str = Field(min_length=1, max_length=1200)


@app.post("/api/note")
def note(req: Note):
    ws.remember(req.project, req.task, req.text)
    return {"ok": True}


class Search(BaseModel):
    project: str
    q: str = Field(default="", max_length=320)


@app.post("/api/context")
def context(req: Search):
    return ws.context(req.project, req.q)


class Open(BaseModel):
    project: str
    kind: Literal["folder", "editor", "note"]


@app.post("/api/open")
def desktop(req: Open):
    ws.open_project(req.project, req.kind)
    return {"ok": True}


class Change(BaseModel):
    action: Literal["start", "stop", "pause", "resume", "done", "skip", "bind"]
    task: int | None = Field(default=None, gt=0)
    minutes: int = Field(default=45, ge=1, le=240)
    project: str = ""
    started: int | None = None


@app.post("/api/action")
def action(req: Change):
    with lock:
        current = pl.state()
        t = next((t for t in current["tasks"] if t["id"] == req.task), None)
        timer = current["timer"]
        if req.task is not None and not t and req.action in ("done", "bind", "start"):
            raise ValueError("Bu görev artık açık değil.")
        if req.action == "start":
            if timer["phase"] != "idle" or current["pending_break"]:
                raise ValueError("Mevcut oturumu veya molayı önce bitir.")
            args = ["start", "--minutes", req.minutes, "--no-focus", "--no-strict"]
            if t:
                args.extend(["--task-id", req.task])
            pl.focus(*args)
        elif req.action == "done" and t:
            if timer["phase"] != "idle" and timer["task_id"] == req.task:
                raise ValueError("Önce sayacı durdur.")
            pl.focus("tasks", "done", req.task)
        elif req.action == "bind" and t and req.project in ws.registry():
            known = ws.registry()
            tags = [
                tag
                for tag in t["tags"]
                if tag.removeprefix("clar-") not in known or not tag.startswith("clar-")
            ]
            pl.focus("tasks", "edit", req.task, "--tags", ",".join(tags + ["clar-" + req.project]))
        elif req.action == "skip" and current["pending_break"]:
            pl.focus("break", "skip")
        elif (
            req.action in ("pause", "resume", "stop")
            and timer["phase"] in ("running", "paused")
            and req.started is not None
            and req.started == timer["started_at_ms"]
        ):
            pl.focus(req.action)
        else:
            raise ValueError("Sayaç veya görev değişmiş. Yenileyip tekrar dene.")
        return {"ok": True}


@app.post("/api/chat")
def chat(req: agent.Chat):
    result, actions = agent.respond(req)
    if actions:
        with lock:
            try:
                result["proposal"] = proposals.propose(actions, agent.effective_minutes(req))
            except ValueError as exc:
                result["proposal_error"] = str(exc)
    return result


class Confirmation(BaseModel, extra="forbid"):
    token: str = Field(min_length=20, max_length=64)


@app.post("/api/confirm")
def confirm(req: Confirmation):
    with lock:
        return proposals.confirm(req.token, lambda **kw: action(Change(**kw)))


@app.post("/api/cancel")
def cancel(req: Confirmation):
    with lock:
        proposals.pending.pop(req.token, None)
    return {"ok": True}


app.mount("/static", StaticFiles(directory=STATIC), name="static")
