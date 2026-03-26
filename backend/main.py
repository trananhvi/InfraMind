"""
main.py  —  InfraMind FastAPI backend
"""
from __future__ import annotations
import asyncio, json, logging, os
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from core        import config_store
from core.models import bus
from orchestrator.ai import diagnose, correlate, ask_issue, ask_stack

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(name)s  %(message)s")


# ── Agent registry ────────────────────────────────────────────────────────────
def _get_agents():
    from agents.k8s_agent   import k8s_agent
    from agents.mock_agents import sonic_agent, cisco_agent, linux_agent, docker_agent
    return {
        "k8s":    k8s_agent,
        "sonic":  sonic_agent,
        "cisco":  cisco_agent,
        "linux":  linux_agent,
        "docker": docker_agent,
    }

AGENTS: dict = {}

@asynccontextmanager
async def lifespan(app: FastAPI):
    config_store.init_db()
    global AGENTS
    AGENTS = _get_agents()
    # Auto-start agents that already have config saved
    for stack_id, agent in AGENTS.items():
        cfg = config_store.get_config(stack_id)
        if cfg.get("fields") and cfg["fields"].get("host") or stack_id == "k8s":
            try:
                agent.start()
            except Exception as e:
                log.warning(f"Auto-start {stack_id}: {e}")
    yield
    for agent in AGENTS.values():
        try: agent.stop()
        except: pass


app = FastAPI(title="InfraMind API", lifespan=lifespan)

app.add_middleware(CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:5173"],
    allow_methods=["*"], allow_headers=["*"])

STACK_IDS = ["sonic", "cisco", "linux", "k8s", "docker"]


# ── WebSocket — live event stream ─────────────────────────────────────────────
@app.websocket("/ws/events")
async def ws_events(ws: WebSocket):
    await ws.accept()
    q: asyncio.Queue = asyncio.Queue(maxsize=200)
    bus.add_ws_queue(q)
    try:
        while True:
            try:
                payload = await asyncio.wait_for(q.get(), timeout=25)
                await ws.send_text(payload)
            except asyncio.TimeoutError:
                await ws.send_text('{"type":"ping"}')
    except WebSocketDisconnect:
        pass
    finally:
        bus.remove_ws_queue(q)


# ── Stack statuses ────────────────────────────────────────────────────────────
@app.get("/api/stacks/statuses")
def get_statuses():
    out = []
    for sid in STACK_IDS:
        cfg    = config_store.get_config(sid)
        counts = bus.counts(f"stack:{sid}")
        out.append({
            "id":           sid,
            "label":        sid.upper(),
            "conn_status":  cfg.get("status", "disconnected"),
            "issue_count":  counts["issue_count"],
            "warn_count":   counts["warn_count"],
            "last_seen":    None,
        })
    return out


# ── Per-stack dashboard ───────────────────────────────────────────────────────
@app.get("/api/stacks/{stack_id}/dashboard")
def get_dashboard(stack_id: str):
    if stack_id not in AGENTS:
        raise HTTPException(404, "Unknown stack")
    return AGENTS[stack_id].get_dashboard()


# ── Per-stack config ──────────────────────────────────────────────────────────
@app.get("/api/stacks/{stack_id}/config")
def get_config(stack_id: str):
    if stack_id not in STACK_IDS:
        raise HTTPException(404)
    return config_store.get_config(stack_id)


class ConfigBody(BaseModel):
    model_config = {"extra": "allow"}

@app.post("/api/stacks/{stack_id}/config")
def save_config(stack_id: str, body: dict):
    if stack_id not in STACK_IDS:
        raise HTTPException(404)
    config_store.save_config(stack_id, body)
    return {"ok": True, "message": "Configuration saved"}


# ── Test connection ───────────────────────────────────────────────────────────
@app.post("/api/stacks/{stack_id}/test")
def test_connection(stack_id: str):
    if stack_id not in AGENTS:
        raise HTTPException(404)
    ok, msg = AGENTS[stack_id].test_connection()
    return {"ok": ok, "message": msg}


# ── Issue diagnosis (AI) ─────────────────────────────────────────────────────
@app.get("/api/issues/{issue_id}/diagnose")
def get_diagnosis(issue_id: str):
    issue = bus.get_issue(issue_id)
    if not issue:
        raise HTTPException(404, "Issue not found")

    # pass recent correlated events as context
    context = [e.to_dict() for e in bus.recent(20) if e.severity in ("warn","critical")]

    diag, fixes, ai_used = diagnose(
        entity=issue.entity, metric=issue.metric,
        value=issue.value, tags=issue.tags, raw=issue.raw,
        context_events=context,
    )
    # cache back on the issue object
    issue.diagnosis = diag
    issue.fixes     = fixes

    return {
        "issue_id":  issue_id,
        "diagnosis": diag,
        "fixes":     fixes,
        "ai_used":   ai_used,
    }


# ── Approve / execute fix ─────────────────────────────────────────────────────
class ApproveBody(BaseModel):
    fix: str

@app.post("/api/issues/{issue_id}/approve")
def approve_fix(issue_id: str, body: ApproveBody):
    issue = bus.get_issue(issue_id)
    if not issue:
        raise HTTPException(404)
    # In production: actually execute the fix via the relevant agent
    # For now: log and acknowledge
    log.info(f"APPROVED fix '{body.fix}' for issue {issue_id} on {issue.entity}")
    return {"ok": True, "message": f"Fix '{body.fix}' queued for execution"}


# ── Issue follow-up Q&A ──────────────────────────────────────────────────────
class AskIssueBody(BaseModel):
    question: str
    history: list[dict] = []

@app.post("/api/issues/{issue_id}/ask")
def issue_ask(issue_id: str, body: AskIssueBody):
    issue = bus.get_issue(issue_id)
    if not issue:
        raise HTTPException(404, "Issue not found")
    answer, ai_used = ask_issue(
        question=body.question,
        entity=issue.entity,
        metric=issue.metric,
        value=issue.value,
        tags=issue.tags,
        raw=issue.raw,
        diagnosis=getattr(issue, "diagnosis", ""),
        history=body.history,
    )
    return {"answer": answer, "ai_used": ai_used}


# ── Stack-level Q&A ─────────────────────────────────────────────────────────
class AskStackBody(BaseModel):
    question: str
    history: list[dict] = []

@app.post("/api/stacks/{stack_id}/ask")
def stack_ask(stack_id: str, body: AskStackBody):
    if stack_id not in AGENTS:
        raise HTTPException(404, "Unknown stack")
    dashboard = AGENTS[stack_id].get_dashboard()
    answer, ai_used = ask_stack(
        question=body.question,
        stack_id=stack_id,
        metrics=dashboard.get("metrics", {}),
        issues_summary=[
            {"severity": i.get("severity"), "entity": i.get("entity"),
             "metric": i.get("metric"), "value": i.get("value")}
            for i in dashboard.get("issues", [])[:10]
        ],
        history=body.history,
    )
    return {"answer": answer, "ai_used": ai_used}


# ── Global config (AI settings shared across all stacks) ─────────────────────
@app.get("/api/global/config")
def get_global_config():
    return config_store.get_all_global()

@app.post("/api/global/config")
def save_global_config(body: dict):
    for k, v in body.items():
        config_store.set_global(k, v)
    return {"ok": True, "message": "Global settings saved"}


# ── Run agent manually ────────────────────────────────────────────────────────
class AgentRunBody(BaseModel):
    stack: str

@app.post("/api/agent/run")
def run_agent(body: AgentRunBody):
    stack = body.stack
    if stack not in AGENTS:
        raise HTTPException(404)
    agent = AGENTS[stack]
    if not agent._running:
        ok = agent.start()
        return {"ok": ok, "message": "Agent started" if ok else "Failed to start — check config"}
    return {"ok": True, "message": "Agent already running"}


# ── Serve React build (production) ───────────────────────────────────────────
STATIC_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")
if os.path.isdir(STATIC_DIR):
    app.mount("/assets", StaticFiles(directory=os.path.join(STATIC_DIR, "assets")), name="assets")

    @app.get("/")
    @app.get("/{full_path:path}")
    def spa(full_path: str = ""):
        index = os.path.join(STATIC_DIR, "index.html")
        if os.path.isfile(index):
            return FileResponse(index)
        return {"message": "InfraMind API running. Build the frontend to serve the UI."}
else:
    @app.get("/")
    def root():
        return {"message": "InfraMind API running. Build the frontend to serve the UI.", "docs": "/docs"}


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
