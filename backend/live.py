"""Gemini Live brain (BRAIN=gemini): mic audio and typed text in; voice, transcripts, tool calls and turn metrics out."""
import array
import asyncio
import logging
import time

from google import genai
from google.genai import errors, types

from backend import config
from backend.session import Session

log = logging.getLogger(__name__)
MIC_MIME = "audio/pcm;rate=16000"
SPEECH_PEAK = 1_000  # PCM16 peak (about -30 dBFS); quieter frames count as silence for first_words_ms
PRICES = {  # USD per 1M tokens, keyed by (side, is_audio)
    ("in", True): config.PRICE_IN_AUDIO, ("in", False): config.PRICE_IN_TEXT,
    ("out", True): config.PRICE_OUT_AUDIO, ("out", False): config.PRICE_OUT_TEXT,
}


def cost_usd(usage: types.UsageMetadata) -> float:
    """One usage report × PRICE_*: audio tokens at the audio price; text, tool results and thinking at the text price."""
    # shortcut: ignores implicit-cache discounts, so it slightly overestimates long sessions; fine for a per-turn readout
    total = ((usage.tool_use_prompt_token_count or 0) * PRICES["in", False]
             + (usage.thoughts_token_count or 0) * PRICES["out", False])
    for side, details in (("in", usage.prompt_tokens_details), ("out", usage.response_tokens_details)):
        for d in details or []:
            total += (d.token_count or 0) * PRICES[side, d.modality == types.MediaModality.AUDIO]
    return total / 1_000_000


def live_config(session: Session) -> types.LiveConnectConfig:
    # BLOCKING: gemini-4-live runs calls NON_BLOCKING by default, and Saathi must not answer before a lookup returns (G2)
    declarations = [types.FunctionDeclaration(name=d["name"], description=d["description"],
                                              parameters_json_schema=d["parameters"], behavior=types.Behavior.BLOCKING)
                    for d in session.tool_declarations]
    return types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=session.system_prompt,
        tools=[types.Tool(function_declarations=declarations)],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )


async def forward(session: Session, live, heard: dict) -> None:
    """Browser → Gemini until the browser closes."""
    while True:
        kind, data = await session.recv()
        if kind == "close":
            return
        if kind == "audio":
            # the browser streams silence too, so "last audio" means the last frame loud enough to be speech
            # shortcut: a fixed peak threshold counts loud background noise as speech; use VAD signals if that skews numbers
            if max(map(abs, array.array("h", data))) > SPEECH_PEAK:
                heard["at"] = time.monotonic()
            await live.send_realtime_input(audio=types.Blob(data=data, mime_type=MIC_MIME))
        else:
            heard["at"] = time.monotonic()
            await live.send_realtime_input(text=data)


async def answer(session: Session, live, heard: dict) -> None:
    """Gemini → browser: audio, transcripts (whole bubble so far), tool calls, interruptions and turn_end."""
    officer = saathi = ""
    first_ms = cost = language = None

    async def close_bubble(role: str, text: str) -> str:
        if text:
            await session.emit({"type": "transcript", "role": role, "text": text, "final": True})
        return ""

    while True:
        got_any = False
        async for msg in live.receive():  # yields one model turn, then stops
            got_any = True
            if msg.usage_metadata:
                cost = (cost or 0) + cost_usd(msg.usage_metadata)
            if msg.tool_call:
                officer = await close_bubble("officer", officer)
                responses = [types.FunctionResponse(id=fc.id, name=fc.name,
                                                    response=await session.call_tool(fc.name, fc.args or {}))
                             for fc in msg.tool_call.function_calls or []]
                await live.send_tool_response(function_responses=responses)
            sc = msg.server_content
            if sc is None:
                continue
            if sc.input_transcription and sc.input_transcription.text:
                officer += sc.input_transcription.text
                language = sc.input_transcription.language_code or language
                await session.emit({"type": "transcript", "role": "officer", "text": officer, "final": False})
            for part in (sc.model_turn.parts or []) if sc.model_turn else []:
                if part.inline_data and part.inline_data.data:
                    officer = await close_bubble("officer", officer)
                    if first_ms is None and heard.get("at"):
                        first_ms = round((time.monotonic() - heard["at"]) * 1000)
                    await session.send_audio(part.inline_data.data)
            if sc.output_transcription and sc.output_transcription.text:
                officer = await close_bubble("officer", officer)
                saathi += sc.output_transcription.text
                await session.emit({"type": "transcript", "role": "saathi", "text": saathi, "final": False})
            if sc.interrupted:
                saathi = await close_bubble("saathi", saathi)
                await session.emit({"type": "interrupted"})
        if not got_any:  # the server closed the stream
            await session.emit({"type": "error", "message": "Gemini ended the voice session. Reconnect to continue."})
            return
        officer = await close_bubble("officer", officer)
        saathi = await close_bubble("saathi", saathi)
        await session.emit({"type": "turn_end", "first_words_ms": first_ms,
                            "cost_usd": None if cost is None else round(cost, 6), "language": language})
        first_ms = cost = None


async def run(session: Session) -> None:
    if config.GEMINI_API_KEY:  # Gemini API; v1beta because google-genai 3.x defaults to v1, where Live answers 404
        client = genai.Client(api_key=config.GEMINI_API_KEY, http_options=types.HttpOptions(api_version="v1beta"))
    else:  # Vertex AI as the VM's service account (needs roles/aiplatform.user and the cloud-platform scope)
        client = genai.Client(vertexai=True, project=config.GOOGLE_CLOUD_PROJECT, location=config.GOOGLE_CLOUD_LOCATION)
    heard: dict = {}  # when the officer last spoke or typed, for first_words_ms
    try:
        async with client.aio.live.connect(model=config.GEMINI_LIVE_MODEL, config=live_config(session)) as live:
            tasks = {asyncio.create_task(forward(session, live, heard)), asyncio.create_task(answer(session, live, heard))}
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()  # re-raise a failure from either side
            finally:
                for task in tasks:
                    task.cancel()
    except errors.APIError as exc:
        log.warning("session %s: Gemini Live error %s %s", session.id, exc.code, exc.message)
        await session.emit({"type": "error", "message": f"Gemini Live error {exc.code}. Reconnect to try again."})
