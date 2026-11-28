"""
Read a person's own writing out of the files they upload.

Supported: plain text (one message per line), WhatsApp chat exports (only the
person's own lines), JSONL datasets ({"output": ...} or {"text": ...}), CSV
(a "text"/"message" column), and emails (.eml: the body, without quoted replies).
"""

import csv
import email
import io
import json
import re
from email import policy

from export_my_messages import WA_LINE, keep
from style import redact


def _email_body(raw):
    msg = email.message_from_bytes(raw, policy=policy.default)
    part = msg.get_body(preferencelist=("plain",))
    text = part.get_content() if part else ""
    lines = []
    for line in text.splitlines():
        if line.startswith(">") or re.match(r"^On .+ wrote:$", line.strip()):
            break  # stop at the quoted reply
        lines.append(line)
    # emails become sentence-sized pieces so they look like messages
    body = " ".join(" ".join(lines).split())
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if s.strip()]


def parse(filename, raw, me=""):
    """Returns (kind, list of the person's messages)."""
    name = filename.lower()
    if name.endswith(".eml"):
        return "email", _email_body(raw)
    text = raw.decode("utf-8", errors="ignore")
    if name.endswith(".jsonl"):
        out = []
        for line in text.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            out.append(row.get("output") or row.get("text") or row.get("message") or "")
        return "dataset", out
    if name.endswith(".json"):
        data = json.loads(text)
        return "dataset", [d if isinstance(d, str) else d.get("text", "") for d in data]
    if name.endswith(".csv"):
        rows = list(csv.DictReader(io.StringIO(text)))
        col = next((c for c in (rows[0].keys() if rows else []) if c.lower() in ("text", "message", "body")), None)
        return "spreadsheet", [r.get(col, "") for r in rows] if col else []
    lines = [l.strip().replace("‎", "") for l in text.splitlines()]
    wa = [WA_LINE.match(l) for l in lines]
    if sum(1 for m in wa if m) > len(lines) * 0.3:           # looks like a WhatsApp export
        first = (me or "").lower().split()[0] if me else ""
        return "whatsapp", [m.group(2) for m in wa if m and first and m.group(1).lower().startswith(first)]
    return "text", lines


def clean(messages, limit=30000):
    """Redact personal details, drop junk and duplicates. Returns (kept, redacted_count)."""
    seen, out, redacted = set(), [], 0
    for m in messages:
        r = redact((m or "").strip())
        if r != (m or "").strip():
            redacted += 1
        if keep(r) and r.lower() not in seen:
            seen.add(r.lower())
            out.append(r)
        if len(out) >= limit:
            break
    return out, redacted
