"""FastAPI app: GET /healthz, POST /api/reset, WS /ws, and the built frontend."""
import asyncio
import hmac
import importlib
import json
import logging
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from starlette.websockets import WebSocketState

from backend import bank, config, store
from backend.session import Session

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent.parent
DEMO = json.loads((ROOT / "data" / "demo.json").read_text())
brain = importlib.import_module("backend.live" if config.BRAIN == "gemini" else "backend.brain_stub")
active_sessions = 0

app = FastAPI(title="Saathi")


def code_ok(code: str | None) -> bool:
    return hmac.compare_digest((code or "").encode(), config.ACCESS_CODE.encode())


@app.get("/healthz")
async def healthz() -> dict:
    return {"ok": True, "brain": config.BRAIN}


@app.post("/api/reset")
async def reset(x_access_code: str | None = Header(default=None)) -> dict:
    if not code_ok(x_access_code):
        raise HTTPException(401, "Wrong access code")
    try:
        await bank.reset_demo(DEMO["customers"])
        await store.reset()
    except Exception as exc:
        log.exception("reset failed")
        raise HTTPException(502, "Reset failed: the bank system did not answer") from exc
    return {"ok": True}


@app.websocket("/ws")
async def ws(websocket: WebSocket, code: str = "") -> None:
    global active_sessions
    await websocket.accept()  # accept first so the browser sees the close code
    if not code_ok(code):
        await websocket.close(4401, "Wrong access code")
        return
    if active_sessions >= config.MAX_SESSIONS:
        await websocket.close(4429, "Too many sessions")
        return
    active_sessions += 1
    session = Session(websocket)
    log.info("session %s started (%d active, brain=%s)", session.id, active_sessions, config.BRAIN)
    try:
        await asyncio.wait_for(brain.run(session), config.MAX_SESSION_MIN * 60)
        if websocket.client_state == WebSocketState.CONNECTED:
            await websocket.close()
    except WebSocketDisconnect:
        pass
    except TimeoutError:
        await session.emit({"type": "error", "message": f"Session ended after {config.MAX_SESSION_MIN} minutes"})
        await websocket.close(1000, "Session time limit")
    except Exception:
        log.exception("session %s failed", session.id)
        try:
            await websocket.close(1011)
        except Exception:
            pass  # the socket is already gone
    finally:
        active_sessions -= 1
        log.info("session %s ended", session.id)


if (ROOT / "frontend" / "dist").exists():
    app.mount("/", StaticFiles(directory=ROOT / "frontend" / "dist", html=True), name="frontend")
