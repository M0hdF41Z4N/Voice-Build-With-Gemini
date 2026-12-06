"""Knowledge sections from knowledge/*.md: `# ` is the document title, each `## ` one section."""
import re
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "knowledge"
ID_TOKEN = re.compile(r"^[A-Z]+-[0-9.]+$")
# Files whose headings carry no id get <PREFIX>.<n>, counted from 1.
PREFIXES = {
    "circular-2026-07.md": "CIR-2026-07",
    "chat-credit-team.md": "CHAT",
    "rbi-kyc.md": "RBI-KYC",
    "rbi-ltv.md": "RBI-LTV",
}


def parse(path: Path) -> list[dict]:
    doc, source_url, sections = "", None, []
    for line in path.read_text().splitlines():
        if line.startswith("## "):
            heading = line[3:].strip()
            first, _, rest = heading.partition(" ")
            if ID_TOKEN.match(first):
                sid, title = first, rest
            else:
                sid, title = f"{PREFIXES[path.name]}.{len(sections) + 1}", heading
            section = {"id": sid, "doc": doc, "title": title, "text": ""}
            if source_url:
                section["source_url"] = source_url
            sections.append(section)
        elif line.startswith("# "):
            doc = line[2:].strip()
        elif line.startswith("source: ") and not sections:
            source_url = line[len("source: "):].strip()
        elif sections:
            sections[-1]["text"] += line + "\n"
    for s in sections:
        s["text"] = s["text"].strip()
    return sections


def load(folder: Path = FOLDER) -> dict[str, dict]:
    sections = {}
    for path in sorted(folder.glob("*.md")):
        for s in parse(path):
            if s["id"] in sections:
                raise ValueError(f"duplicate section id {s['id']} in {path.name}")
            sections[s["id"]] = s
    return sections


SECTIONS = load()


def get_sections(ids: list[str]) -> dict:
    return {
        "sections": [SECTIONS[i] for i in ids if i in SECTIONS],
        "unknown": [i for i in ids if i not in SECTIONS],
    }


def table_of_contents() -> str:
    """One line per section for the system prompt; full text only via get_policy_sections."""
    return "\n".join(f"{s['id']} | {s['doc']} | {s['title']}" for s in SECTIONS.values())
