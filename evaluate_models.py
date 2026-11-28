"""
Compare local models on the suggestion task using two FICTIONAL personas.

    .venv/bin/python evaluate_models.py qwen2.5:7b qwen3:8b gemma3:12b

Automatic checks per suggestion:
  style   - follows the persona's measurable habits (capitalization, end punctuation,
            length, emoji, slang)
  keywords- share of the typed keywords whose meaning-bearing stem appears
  valid   - returned 3 usable suggestions
  speed   - seconds per request (model already loaded)
All outputs are also printed so meaning can be judged by a human.
"""

import json
import re
import sys
import time

import numpy as np

import rag_backend_server as server
from style import EMOJI, SHORTHAND, analyze

PERSONAS = {
    "Sam (casual)": [
        "omg yesss cant wait 😊", "lol same", "ugh mondays 😩", "im so tired rn",
        "see u tmrw!!", "haha no way", "cant rn, busy til lunch 😩 can we go to the park like 2ish?",
        "went fine! just sooo tired lol", "running late sorry!! 10 min", "love u, gn",
    ],
    "Dana (formal)": [
        "Thank you so much, that was very thoughtful.", "I'm running about ten minutes late. Sorry about that.",
        "Could you please pick up some milk on your way home?", "Goodnight! Talk to you tomorrow.",
        "That sounds lovely. I would be happy to join.", "The appointment went well, thank you for asking.",
        "I'm afraid I can't make it tonight. Could we reschedule?", "Congratulations, that is wonderful news.",
    ],
}

CASES = [
    ("How was your weekend? Do anything fun?", "sick weekend dog"),
    ("Want to get dinner Friday?", "yes friday 7 pizza"),
    ("How did the doctor appointment go?", "fine tired home now"),
    ("Can you come to the meeting tomorrow?", "no dentist morning sorry"),
    ("Happy birthday!! What are you doing today?", "thanks family dinner cake"),
    ("Did you see the game last night?", "no asleep early who won"),
]


def build(name, messages):
    examples = [{"text": m, "source": "scenario", "context": ""} for m in messages]
    meta = {"id": "eval", "name": name.split()[0], "examples": examples,
            "style": analyze(own=messages)}
    return meta, server.embed(messages)


def style_ok(text, casual):
    t = text.strip()
    words = len(t.split())
    has_slang = any(tok in SHORTHAND for tok in re.findall(r"[a-z/']+", t.lower()))
    if casual:
        checks = [t[:1].islower() or not t[:1].isalpha(), not t.endswith("."), words <= 14]
    else:
        checks = [t[:1].isupper(), t[-1:] in ".!?", not EMOJI.search(t),
                  not has_slang or t.lower().startswith(("yes", "okay", "ok")), words <= 22]
    return sum(checks) / len(checks)


def keyword_cover(text, keywords):
    low = text.lower()
    keys = [k for k in keywords.lower().split() if len(k) > 2 or k.isdigit()]
    return sum(1 for k in keys if k[:4] in low) / max(len(keys), 1)


def run(model):
    server.chat_json("Say ok.", {"type": "object", "properties": {"ok": {"type": "string"}}}, model=model)
    rows, transcript = [], []
    for persona, msgs in PERSONAS.items():
        meta, vecs = build(persona, msgs)
        casual = "casual" in persona
        for them, kw in CASES:
            t0 = time.time()
            try:
                out = server.suggest(meta, vecs, kw, [{"role": "them", "text": them}], model=model)
                sugg = out["completions"]
            except Exception as e:
                out, sugg = {"meaning": f"ERROR {e}"}, []
            dt = time.time() - t0
            rows.append({
                "valid": len(sugg) == 3,
                "style": np.mean([style_ok(s, casual) for s in sugg]) if sugg else 0,
                "keywords": np.mean([keyword_cover(s, kw) for s in sugg]) if sugg else 0,
                "secs": dt,
            })
            transcript.append(f"[{persona}] {them} | keys: {kw}\n   meaning: {out.get('meaning')}\n"
                              + "\n".join(f"   - {s}" for s in sugg))
    summary = {k: round(float(np.mean([r[k] for r in rows])), 2) for k in rows[0]}
    return summary, transcript


if __name__ == "__main__":
    models = sys.argv[1:] or [server.CHAT_MODEL]
    results = {}
    for m in models:
        print(f"\n===== {m} =====", flush=True)
        summary, transcript = run(m)
        results[m] = summary
        print("\n".join(transcript))
        print("summary:", summary, flush=True)
    print("\n" + json.dumps(results, indent=2))
