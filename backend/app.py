"""FastAPI app: GET /healthz, GET /api/customers, POST /api/reset, WS /ws, and the built frontend."""
import asyncio
import importlib
import json
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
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


@app.get("/healthz")
async def healthz() -> dict:
    return {"ok": True, "brain": config.BRAIN}


@app.get("/api/customers")
async def customers() -> list[dict]:
    """The officer's loan files for the sidebar, read live as saathi_officer so the stage matches what tools see."""
    try:
        rows = [c for c in await bank.clients() if c["file_id"]]
        files = await asyncio.gather(*(bank.get_file(c["client_id"]) for c in rows))
    except bank.FineractError as exc:
        raise HTTPException(502, "The bank system did not answer") from exc
    # no mobile or KYC fields here: the sidebar needs only what identifies the file
    return [{"name": c["name"], "file_id": f["file_id"], "stage": f["stage"], "requested_amount_inr": f["requested_amount"]}
            for c, f in zip(rows, files)]


@app.post("/api/reset")
async def reset() -> dict:
    try:
        await bank.reset_demo(DEMO["customers"])
        await store.reset()
    except Exception as exc:
        log.exception("reset failed")
        raise HTTPException(502, "Reset failed: the bank system did not answer") from exc
    return {"ok": True}


@app.websocket("/ws")
async def ws(websocket: WebSocket) -> None:
    # no access code (judges open the link directly): MAX_SESSIONS and MAX_SESSION_MIN are what cap Gemini spend
    global active_sessions
    await websocket.accept()  # accept first so the browser sees the close code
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
