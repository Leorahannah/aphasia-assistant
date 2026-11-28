"""
Export ONLY the messages YOU sent, so you can paste them into the voice profile.
Nothing is uploaded anywhere. Other people's messages are never read into the output.

iMessage (Mac with Messages in iCloud):
    .venv/bin/python export_my_messages.py imessage
  Needs Full Disk Access for Terminal (System Settings > Privacy & Security >
  Full Disk Access). You can turn it off again afterwards.

WhatsApp (in the chat: ... > Export chat > Without media, then save the .txt):
    .venv/bin/python export_my_messages.py whatsapp ~/Downloads/_chat.txt --me "Leora"

Options:  --limit 500  (most recent N, default 500)

Output: profiles/my_messages.txt, one message per line, with emails, phone
numbers, links and addresses removed. The profiles/ folder is never committed.
"""

import argparse
import os
import re
import sqlite3
import sys

from style import redact

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "profiles", "my_messages.txt")


def _decode_attributed_body(blob):
    """Newer macOS stores message text in a binary 'attributedBody' field."""
    if not blob:
        return None
    b = bytes(blob)
    i = b.find(b"NSString")
    if i == -1:
        return None
    b = b[i + len("NSString"):]
    i = b.find(b"+")
    if i == -1 or i + 1 >= len(b):
        return None
    b = b[i + 1:]
    length, start = b[0], 1
    if length == 0x81:
        length, start = int.from_bytes(b[1:3], "little"), 3
    elif length == 0x82:
        length, start = int.from_bytes(b[1:4], "little"), 4
    return b[start:start + length].decode("utf-8", errors="ignore")


def from_imessage(limit):
    path = os.path.expanduser("~/Library/Messages/chat.db")
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)   # read-only
        rows = db.execute(
            """SELECT text, attributedBody FROM message
               WHERE is_from_me = 1
                 AND associated_message_type = 0      -- skip reactions like "Loved ..."
                 AND item_type = 0
               ORDER BY date DESC LIMIT ?""", (limit * 3,)).fetchall()
    except sqlite3.OperationalError as e:
        sys.exit(f"Couldn't open Messages ({e}).\nGive Terminal Full Disk Access: System Settings > "
                 "Privacy & Security > Full Disk Access, add Terminal, then reopen Terminal.")
    return [t or _decode_attributed_body(body) or "" for t, body in rows]


# iOS:     [1/5/24, 3:41:12 PM] Name: text
# Android: 1/5/24, 3:41 PM - Name: text
WA_LINE = re.compile(r"^\[?\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4},? [\d:]+(?:\s?[APap]\.?[Mm]\.?)?\]?(?: -)? ([^:]+): (.*)$")


def from_whatsapp(path, me, limit):
    if not me:
        sys.exit('Add --me "Your name as it appears in the chat"')
    mine = []
    with open(os.path.expanduser(path), encoding="utf-8", errors="ignore") as f:
        for line in f:
            m = WA_LINE.match(line.strip().replace("‎", ""))
            if m and m.group(1).strip().lower().startswith(me.lower()):
                mine.append(m.group(2))
    return list(reversed(mine))[: limit * 3]


def keep(text):
    t = text.strip()
    if not t or len(t) > 280 or "\n" in t:
        return False
    if re.fullmatch(r"(https?://\S+|\W+)", t):                          # links / symbols only
        return False
    if t.lower() in {"<media omitted>", "image omitted", "this message was deleted"}:
        return False
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", choices=["imessage", "whatsapp"])
    ap.add_argument("file", nargs="?", help="WhatsApp export .txt")
    ap.add_argument("--me", help="your name in the WhatsApp chat")
    ap.add_argument("--limit", type=int, default=500)
    args = ap.parse_args()

    raw = from_imessage(args.limit) if args.source == "imessage" else from_whatsapp(args.file, args.me, args.limit)
    seen, out = set(), []
    for t in raw:
        t = redact(t.strip())
        if keep(t) and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
        if len(out) >= args.limit:
            break

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    print(f"Saved {len(out)} of your own messages to {OUT}")
    print("Open it, delete anything you don't want used, then paste it into the app.")


if __name__ == "__main__":
    main()
