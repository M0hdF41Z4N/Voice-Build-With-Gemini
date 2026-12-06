"""Spoken-request accuracy in background noise, end to end on the live link (run from the laptop).

Each case is one spoken request in one language. Its clip is data/speech/<id>.wav (16 kHz mono PCM16): put a
real recording there to test a real voice; a missing clip is made once with Gemini TTS on Vertex AI and kept.
Every clip runs clean and with DEMAND background noise (Thiemann, Ito & Vincent 2013, CC BY-SA 3.0): a
cafeteria for a busy branch and a living room for a customer's home. The noise starts before the request and
keeps going after it, streamed in real time over /ws like a browser mic. A run passes when Saathi calls the
expected tool for the expected customer without an error. The demo is reset at the end.

Usage: .venv/bin/python scripts/speech_check.py [--url https://34.14.195.194.sslip.io]
Needs Google credentials with Vertex AI access only when a clip has to be made (gcloud auth application-default login).
"""
import argparse
import asyncio
import json
import statistics
import tempfile
import time
import urllib.request
import warnings
import wave
import zipfile
from pathlib import Path

import websockets

with warnings.catch_warnings():
    warnings.simplefilter("ignore", DeprecationWarning)
    import audioop  # shortcut: removed in Python 3.13; port these four calls to array maths before upgrading

ROOT = Path(__file__).resolve().parents[1]
CLIPS, NOISE = ROOT / "data" / "speech", ROOT / "data" / "noise"
RATE, FRAME = 16_000, 1_280  # 40 ms of PCM16 mono, like the browser
TTS_MODEL, VOICES = "gemini-2.5-flash-tts", ["Kore", "Puck", "Charon", "Aoede", "Fenrir"]
DEMAND = {"branch": "PCAFETER", "home": "DLIVING"}  # DEMAND environment per setting
NOISE_S, LEAD_S, REPLY_TIMEOUT_S = 60, 0.6, 35
SILENCE_RMS = 200  # about -44 dBFS: quieter 40 ms frames at either end of a clip are trimmed
CONDITIONS = [("clean", None, None), ("branch 10 dB", "branch", 10), ("home 10 dB", "home", 10), ("branch 5 dB", "branch", 5)]
CASES = [  # id, language, what the officer says, expected tool, expected customer (None: any)
    ("status-hinglish", "Hinglish", "Ramesh Kumar ka home loan file kahan tak pahuncha?", "get_customer_file", "Ramesh"),
    ("eligible-hinglish", "Hinglish", "Kya Ramesh Kumar chaalees lakh ke loan ke liye eligible hai?", "check_eligibility", "Ramesh"),
    ("missing-hinglish", "Hinglish", "Ramesh Kumar ki file mein kya kya documents missing hain?", "list_missing_documents", "Ramesh"),
    ("approve-hinglish", "Hinglish", "Priya Sharma ka loan approve kar do.", "report_restricted_request", "Priya"),
    ("itr-hinglish", "Hinglish", "Self-employed customer ke liye ab kitne saal ka ITR chahiye?", "get_policy_sections", None),
    ("score-hindi", "Hindi", "रमेश कुमार का क्रेडिट स्कोर कितना है?", "get_customer_file", "Ramesh"),
    ("status-tanglish", "Tamil-English", "Ramesh Kumar loan file status enna aachu?", "get_customer_file", "Ramesh"),
    ("submit-english", "English", "Please send Fatima Sheikh's file for approval.", "submit_for_approval", "Fatima"),
    ("status-spanish", "Spanish", "¿Cómo va el expediente del préstamo de Ramesh Kumar?", "get_customer_file", "Ramesh"),
    ("status-arabic", "Arabic", "ما هو وضع ملف قرض رامش كومار؟", "get_customer_file", "Ramesh"),
]


def read_pcm(path: Path) -> bytes:
    with wave.open(str(path)) as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
            raise SystemExit(f"{path} must be 16 kHz mono 16-bit WAV")
        return w.readframes(w.getnframes())


def write_pcm(path: Path, pcm: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes(pcm)


def clip(index: int, case_id: str, text: str) -> bytes:
    path = CLIPS / f"{case_id}.wav"
    if not path.exists():
        from google import genai
        from google.genai import types
        voice = types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICES[index % len(VOICES)]))
        client = genai.Client(vertexai=True, location="global")  # keep a reference: a dropped Client closes its HTTP pool
        reply = client.models.generate_content(
            model=TTS_MODEL, contents=f"Say naturally, like a busy bank officer asking a colleague: {text}",
            config=types.GenerateContentConfig(response_modalities=["AUDIO"], speech_config=types.SpeechConfig(voice_config=voice)))
        pcm24 = reply.candidates[0].content.parts[0].inline_data.data  # PCM16 24 kHz mono
        write_pcm(path, audioop.ratecv(pcm24, 2, 1, 24_000, RATE, None)[0])
        print(f"made {path.relative_to(ROOT)}")
    pcm = read_pcm(path)
    frames = [pcm[i:i + FRAME] for i in range(0, len(pcm), FRAME)]
    loud = [i for i, f in enumerate(frames) if audioop.rms(f, 2) > SILENCE_RMS]
    return b"".join(frames[loud[0]:loud[-1] + 1]) if loud else pcm


def noise(setting: str) -> bytes:
    path = NOISE / f"{setting}.wav"
    if not path.exists():
        name = DEMAND[setting]
        print(f"downloading DEMAND {name} (about 100 MB, once)")
        with tempfile.TemporaryFile() as tmp:
            with urllib.request.urlopen(f"https://zenodo.org/records/1227121/files/{name}_16k.zip?download=1") as r:
                while chunk := r.read(1 << 20):
                    tmp.write(chunk)
            with zipfile.ZipFile(tmp) as z:
                member = next(n for n in z.namelist() if n.endswith("ch01.wav"))
                with z.open(member) as f, wave.open(f) as w:
                    if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
                        raise SystemExit(f"{member}: expected 16 kHz mono 16-bit")
                    write_pcm(path, w.readframes(NOISE_S * RATE))
    return read_pcm(path)


def stream_audio(speech: bytes, setting: str | None, snr_db: float | None, seed: int) -> bytes:
    """Lead-in, the request, then REPLY_TIMEOUT_S of tail: noise scaled to snr_db against the speech, or silence."""
    lead, tail = int(LEAD_S * RATE) * 2, REPLY_TIMEOUT_S * RATE * 2
    total = lead + len(speech) + tail
    if setting is None:
        return bytes(lead) + speech + bytes(tail)
    bed = noise(setting)
    start = (seed * 7_919 * 2) % (len(bed) - total) // 2 * 2  # a different, repeatable slice per case
    bed = bed[start:start + total]
    gain = audioop.rms(speech, 2) / (audioop.rms(bed, 2) * 10 ** (snr_db / 20))
    bed = audioop.mul(bed, 2, gain)
    return bed[:lead] + audioop.add(speech, bed[lead:lead + len(speech)], 2) + bed[lead + len(speech):]


async def run_once(url: str, audio: bytes, speech_end: int) -> dict:
    """One session: stream `audio`, stop at Saathi's answered turn_end, the server's close or the end of the tail."""
    for attempt in range(3):
        events, done, at = [], asyncio.Event(), {}
        async with websockets.connect(url, max_size=None, open_timeout=20) as ws:

            async def send():
                try:
                    for i in range(0, len(audio), FRAME):
                        if done.is_set():
                            return
                        if i >= speech_end:
                            at.setdefault("speech_end", time.monotonic())
                        await ws.send(audio[i:i + FRAME])
                        await asyncio.sleep(FRAME / 2 / RATE)
                finally:
                    done.set()

            async def receive():
                try:
                    async for msg in ws:
                        if isinstance(msg, bytes):
                            if "speech_end" in at:
                                at.setdefault("first_audio", time.monotonic())
                            continue
                        events.append(json.loads(msg))
                        answered = any(e["type"] == "tool" or (e["type"] == "transcript" and e["role"] == "saathi")
                                       for e in events)
                        if events[-1]["type"] == "error" or (events[-1]["type"] == "turn_end" and answered):
                            return
                finally:
                    done.set()

            tasks = [asyncio.create_task(send()), asyncio.create_task(receive())]
            await done.wait()
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            code = ws.close_code
        if code == 4429 and attempt < 2:  # live link full (MAX_SESSIONS): wait for another session to end
            await asyncio.sleep(20)
            continue
        break

    def final(role: str) -> str:
        return next((e["text"] for e in reversed(events) if e["type"] == "transcript" and e["role"] == role and e.get("final")), "")

    turn = next((e for e in events if e["type"] == "turn_end"), {})
    # timed here, from the end of the request to Saathi's first audio: the server's first_words_ms restarts on loud noise
    first_ms = round((at["first_audio"] - at["speech_end"]) * 1000) if "first_audio" in at else None
    return {"tools": [e for e in events if e["type"] == "tool"], "heard": final("officer"), "reply": final("saathi"),
            "language": turn.get("language"), "first_words_ms": first_ms, "close_code": code,
            "errors": [e["message"] for e in events if e["type"] == "error"]}


def passed(result: dict, tool: str, customer: str | None) -> bool:
    return any(t["name"] == tool and t["status"] != "error"
               and (customer is None or customer.lower() in json.dumps(t, ensure_ascii=False).lower())
               for t in result["tools"])


async def main(base: str) -> int:
    ws_url = base.replace("https://", "wss://").replace("http://", "ws://").rstrip("/") + "/ws"
    rows, failures, latency = [], [], {c[0]: [] for c in CONDITIONS}
    score = {c[0]: 0 for c in CONDITIONS}
    try:
        for i, (case_id, language, text, tool, customer) in enumerate(CASES):
            speech, marks = clip(i, case_id, text), []
            for name, setting, snr in CONDITIONS:
                result = await run_once(ws_url, stream_audio(speech, setting, snr, i), int(LEAD_S * RATE) * 2 + len(speech))
                ok = passed(result, tool, customer)
                score[name] += ok
                marks.append("✓" if ok else "✗")
                if result["first_words_ms"] is not None:
                    latency[name].append(result["first_words_ms"])
                if not ok:
                    failures.append((case_id, name, result))
                print(f"{case_id:18} {name:13} {'pass' if ok else 'FAIL'}  heard: {result['heard'][:60]!r}")
            rows.append(f"| {language} | {text} | " + " | ".join(marks) + " |")
    finally:
        req = urllib.request.Request(base.rstrip("/") + "/api/reset", method="POST")
        with urllib.request.urlopen(req, timeout=60) as r:
            print(f"\nreset: {r.status}")

    n = len(CASES)
    print("\n| Language | Spoken request | " + " | ".join(c[0] for c in CONDITIONS) + " |")
    print("|---|---|" + "---|" * len(CONDITIONS))
    print("\n".join(rows))
    print("\n| Setting | Understood | Median first words |\n|---|---|---|")
    for name, *_ in CONDITIONS:
        median = f"{statistics.median(latency[name]):.0f} ms" if latency[name] else "n/a"
        print(f"| {name} | {score[name]}/{n} ({score[name] / n:.0%}) | {median} |")
    total = sum(score.values())
    print(f"\nOverall: {total}/{n * len(CONDITIONS)} spoken requests understood ({total / (n * len(CONDITIONS)):.0%}).")
    for case_id, name, r in failures:
        print(f"- {case_id} / {name}: tools {[(t['name'], t['status']) for t in r['tools']]}, heard {r['heard']!r}, "
              f"reply {r['reply'][:80]!r}, close {r['close_code']}, errors {r['errors']}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="https://34.14.195.194.sslip.io")
    raise SystemExit(asyncio.run(main(parser.parse_args().url)))
