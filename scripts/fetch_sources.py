"""Download the official RBI sources in data/sources.json and write knowledge/rbi-*.md word for word.

Exits 1, writing nothing, when a source can't be fetched or an anchor is missing:
the regulator text changed and a person must check it.
"""
import hashlib
import json
import sys
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

import httpx2

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "data" / "sources.json"
LOCK = ROOT / "data" / "sources.lock.json"
BREAKS = {"p", "li", "tr", "div", "br", "table", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6"}


class Blocks(HTMLParser):
    """Splits a page into text blocks: one per paragraph or list item, one per table row (cells joined by ' | ')."""

    def __init__(self) -> None:
        super().__init__()
        self.blocks: list[str] = []
        self.buf: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in BREAKS:
            self.flush()
        elif tag == "td" and "".join(self.buf).strip():
            self.buf.append(" | ")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip -= 1
        elif tag in BREAKS:
            self.flush()

    def handle_data(self, data):
        if not self.skip:
            self.buf.append(data)

    def flush(self) -> None:
        text = " ".join("".join(self.buf).split())
        if text:
            self.blocks.append(text)
        self.buf = []


def extract(page: str, anchors: list[str]) -> tuple[list[str], list[str]]:
    """Blocks holding each anchor, searched in order so a table row is taken from the table after its intro."""
    parser = Blocks()
    parser.feed(page)
    parser.flush()
    found, missing, start = [], [], 0
    for anchor in anchors:
        want = " ".join(anchor.split())
        hit = next((i for i in range(start, len(parser.blocks)) if want in parser.blocks[i]), None)
        if hit is None:
            missing.append(anchor)
            continue
        if parser.blocks[hit] not in found:
            found.append(parser.blocks[hit])
        start = hit
    return found, missing


def check_entry(src: dict) -> None:
    url = urlparse(src["url"])
    if url.scheme != "https" or url.hostname not in ("rbi.org.in", "www.rbi.org.in"):
        sys.exit(f"{src['id']}: url must be https on rbi.org.in")
    if not (src["out"].startswith("knowledge/rbi-") and src["out"].endswith(".md")):
        sys.exit(f"{src['id']}: out must be knowledge/rbi-*.md")


def main() -> int:
    sources = json.loads(SOURCES.read_text())
    lock = json.loads(LOCK.read_text()) if LOCK.exists() else {}
    outputs, failed = {}, False
    with httpx2.Client(timeout=60, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (compatible; source-check)"}) as http:
        for src in sources:
            check_entry(src)
            try:
                resp = http.get(src["url"])
                resp.raise_for_status()
            except httpx2.HTTPError as exc:
                print(f"FAIL {src['id']}: {exc}")
                failed = True
                continue
            blocks, missing = extract(resp.text, src["anchors"])
            for anchor in missing:
                print(f"FAIL {src['id']}: anchor not found: {anchor!r}")
            failed |= bool(missing)
            body = "\n\n".join(blocks)
            outputs[src["id"]] = (src, f"# {src['title']}\nsource: {src['url']}\n\n## {src['section']}\n{body}\n")
    if failed:
        print("Nothing written: check the sources above by hand before updating data/sources.json.")
        return 1
    new_lock = {}
    for sid, (src, text) in outputs.items():
        digest = hashlib.sha256(text.encode()).hexdigest()
        old = lock.get(sid, {})
        # The raw page embeds per-request state, so hash the extract; fetched_at moves only when it changes.
        fetched_at = old["fetched_at"] if old.get("sha256") == digest else datetime.now(timezone.utc).isoformat(timespec="seconds")
        new_lock[sid] = {"url": src["url"], "sha256": digest, "fetched_at": fetched_at}
        (ROOT / src["out"]).write_text(text)
        print(f"ok {sid} -> {src['out']} ({'unchanged' if fetched_at == old.get('fetched_at') else 'updated'})")
    LOCK.write_text(json.dumps(new_lock, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
