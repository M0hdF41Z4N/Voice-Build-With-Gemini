"""Per-connection state and the brain contract: the only seam between this code and backend/live.py."""
import asyncio
import json
import logging
import secrets
from pathlib import Path

from fastapi import WebSocket

from backend import knowledge, store, tools

log = logging.getLogger(__name__)
PROMPT = Path(__file__).resolve().parent / "prompt.md"
MAX_AUDIO_FRAME = 64_000  # bytes; the browser sends 20–40 ms chunks (~640–1280 bytes)
MAX_TEXT = 500


class Session:
    def __init__(self, ws: WebSocket):
        self.id = secrets.token_hex(6)
        self.ws = ws
        self.pending: dict = {}  # confirm-tier actions of this session only
        self.background: set[asyncio.Task] = set()  # audit writes in flight; held so they aren't garbage-collected
        self.tool_declarations = tools.DECLARATIONS

    @property
    def system_prompt(self) -> str:
        """prompt.md + knowledge table of contents + today's date; read per session so prompt edits need no restart."""
        return (f"{PROMPT.read_text()}\n\n## Knowledge sections (id | document | heading)\n"
                f"{knowledge.table_of_contents()}\n\nToday is {tools.today():%d %B %Y}.")

    async def recv(self) -> tuple[str, bytes | str | None]:
        """Next input: ("audio", PCM16 16 kHz mono), ("text", str) or ("close", None). Typed text is echoed as an officer transcript."""
        while True:
            msg = await self.ws.receive()
            if msg["type"] == "websocket.disconnect":
                return "close", None
            if msg.get("bytes") is not None:
                if 0 < len(msg["bytes"]) <= MAX_AUDIO_FRAME and len(msg["bytes"]) % 2 == 0:
                    return "audio", msg["bytes"]
                continue
            try:
                data = json.loads(msg.get("text") or "")
                text = data["text"].strip() if data.get("type") == "text" and isinstance(data.get("text"), str) else ""
            except (ValueError, AttributeError):
                text = ""
            if not 0 < len(text) <= MAX_TEXT:
                await self.emit({"type": "error", "message": f"Send {{\"type\": \"text\", \"text\": ...}} with 1–{MAX_TEXT} characters"})
                continue
            await self.emit({"type": "transcript", "role": "officer", "text": text, "final": True})
            return "text", text

    async def send_audio(self, pcm: bytes) -> None:
        """PCM16 24 kHz mono to the browser."""
        await self.ws.send_bytes(pcm)

    async def emit(self, event: dict) -> None:
        """JSON event to the browser (masked, KYC-6). Final transcripts (via Cloud DLP) and turn_end also go to audit_log."""
        await self.ws.send_json(tools.mask(event))
        if event.get("type") == "turn_end":
            await self._audit("turn_end", tools.mask(event))
        elif event.get("type") == "transcript" and event.get("final"):
            # off the voice path: a DLP round trip must not delay Saathi's next words
            task = asyncio.create_task(self._audit_transcript(event))
            self.background.add(task)
            task.add_done_callback(self.background.discard)

    async def call_tool(self, name: str, args: dict) -> dict:
        """Validate, run, apply the tier, emit a `tool` event, audit; returns the dict to give back to the model."""
        event = await tools.run(name, args, self.pending)
        await self.ws.send_json({"type": "tool", **event})
        await self._audit("tool", event)
        return event["result"]

    async def _audit_transcript(self, event: dict) -> None:
        await self._audit("transcript", tools.mask({**event, "text": await tools.dlp_deidentify(event["text"])}))

    async def _audit(self, kind: str, payload: dict) -> None:
        try:
            await store.audit(self.id, kind, payload)
        except Exception:
            log.exception("audit write failed (%s)", kind)
