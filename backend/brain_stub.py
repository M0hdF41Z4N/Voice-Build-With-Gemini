"""Scripted brain for development and UI checks (BRAIN=stub): routes the 10 demo chip texts to tools by keyword.

No Gemini. "test audio" plays a 1 s 440 Hz tone; mic audio is only counted and logged.
"""
import json
import logging
import math
import re
import struct
import time
from pathlib import Path

from backend.session import Session

log = logging.getLogger(__name__)
DEMO = json.loads((Path(__file__).resolve().parent.parent / "data" / "demo.json").read_text())
NAMES = {c["first_name"].lower(): f"{c['first_name']} {c['last_name']}" for c in DEMO["customers"]}


def tone(seconds: float = 1.0, hz: int = 440, rate: int = 24_000) -> bytes:
    n = int(seconds * rate)
    return struct.pack(f"<{n}h", *(int(8000 * math.sin(2 * math.pi * hz * i / rate)) for i in range(n)))


def route(text: str, customer: str) -> list[tuple[str, dict]]:
    """Keyword routing for the 10 chips in frontend/src/queries.js."""
    t = text.lower()
    named = next((full for first, full in NAMES.items() if first in t), None)
    who = {"customer_name": named or customer}
    if "whatsapp" in t:
        return [("send_whatsapp_document_request", who)]
    if "approval" in t:
        return [("submit_for_approval", who)]
    if "approve" in t:
        return [("report_restricted_request", {"action": "approve", **who}), ("check_eligibility", who)]
    if "itr" in t:
        return [("get_policy_sections", {"section_ids": ["CIR-2026-07.1"]})]
    if "credit team" in t:
        return [("get_policy_sections", {"section_ids": ["CHAT.2", "CIR-2026-07.3"]})]
    if "eligible" in t:
        lakh = re.search(r"(\d+(?:\.\d+)?)\s*lakh", t)
        return [("check_eligibility", {**who, **({"loan_amount_inr": int(float(lakh.group(1)) * 100_000)} if lakh else {})})]
    if "missing" in t:
        return [("list_missing_documents", who)]
    if named or "credit score" in t or "status" in t:
        return [("get_customer_file", who)]
    return []


def reply(name: str, r: dict) -> str:
    if "error" in r:
        return f"Error: {r['error']}"
    if r.get("status") == "pending":
        return f"{r['readback']} Haan bolein to bhej doon?"
    if r.get("status") in ("blocked", "refused"):
        return f"{r['status'].title()}: " + "; ".join(r.get("reasons") or [f"only {r['who_can']} can do this ({r['clause']})"])
    if r.get("status") in ("sent", "submitted", "cancelled"):
        return {"sent": f"Sent to {r.get('to')}.", "cancelled": "Cancelled, nothing sent.",
                "submitted": f"Submitted to the credit manager, decision {r.get('decision_eta')}."}[r["status"]]
    if name == "get_customer_file":
        return (f"{r['customer']} ({r['file_id']}): {r['stage']}, credit score {r['credit_score']}, "
                f"{len(r['open_tickets'])} open ticket(s).")
    if name == "check_eligibility":
        checks = ", ".join(f"{c['rule']} {c['value']} vs {c['limit']}" for c in r["checks"])
        return f"{'Eligible' if r['eligible'] else 'Not eligible'}: {checks}. Maximum {r['max_amount_lakh']} lakh."
    if name == "list_missing_documents":
        gaps = [f"{c['doc']} {c['status']}" for c in r["checklist"] if c["status"] != "ok"]
        return f"Pending: {', '.join(gaps) or 'nothing'}. " + " ".join(a["detail"] for a in r["auto_actions"])
    if name == "get_policy_sections":
        return " ".join(f"{s['id']}: {s['text'].split('.')[0]}." for s in r["sections"])
    return json.dumps(r, ensure_ascii=False)[:200]


async def run(session: Session) -> None:
    customer, action_id = "Ramesh Kumar", None
    audio_bytes, window_start = 0, time.monotonic()
    while True:
        kind, data = await session.recv()
        if kind == "close":
            return
        if kind == "audio":
            audio_bytes += len(data)
            if (elapsed := time.monotonic() - window_start) >= 1:
                log.info("mic audio: %d bytes/s", audio_bytes / elapsed)
                audio_bytes, window_start = 0, time.monotonic()
            continue
        started = time.monotonic()
        if data.lower().strip() == "test audio":
            for i in range(0, len(pcm := tone()), 4_800):
                await session.send_audio(pcm[i:i + 4_800])
            text = "440 Hz test tone"
        else:
            answer = data.lower().strip(" .!")
            if answer.startswith(("haan", "yes", "nahi", "no")) and action_id:
                calls = [("confirm_action", {"action_id": action_id, "confirmed": answer.startswith(("haan", "yes"))})]
            else:
                calls = route(data, customer)
            replies = []
            for name, args in calls:
                customer = args.get("customer_name", customer)
                result = await session.call_tool(name, args)
                action_id = result.get("action_id") if result.get("status") == "pending" else None
                replies.append(reply(name, result))
            text = " ".join(replies) or "I only know the 10 demo queries."
        await session.emit({"type": "transcript", "role": "saathi", "text": f"[stub] {text}", "final": True})
        await session.emit({"type": "turn_end", "first_words_ms": round((time.monotonic() - started) * 1000),
                            "cost_usd": 0.0, "language": None})
