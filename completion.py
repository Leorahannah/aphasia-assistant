"""
Personal word completion — helps with word-finding, the core difficulty in aphasia.

Ranks candidate words by:
  1. how often THIS person uses the word right after the previous word (bigrams)
  2. how often they use the word at all
  3. general English frequency (fallback for words they haven't used yet)

Only word counts are stored (no messages), so this works in "forget my messages" mode too.
Runs instantly with no AI model.
"""

import re
from collections import Counter

from wordfreq import top_n_list

ENGLISH = top_n_list("en", 30000)
WORD = re.compile(r"[a-z][a-z']*")


def tokens(text):
    return WORD.findall(text.lower())


def build_vocab(texts):
    words, nxt = Counter(), {}
    for t in texts:
        toks = tokens(t)
        words.update(toks)
        for a, b in zip(toks, toks[1:]):
            nxt.setdefault(a, Counter())[b] += 1
    return {"words": dict(words.most_common(6000)),
            "next": {a: dict(c.most_common(8)) for a, c in nxt.items() if a in words}}


def update_vocab(vocab, text):
    toks = tokens(text)
    for w in toks:
        vocab["words"][w] = vocab["words"].get(w, 0) + 1
    for a, b in zip(toks, toks[1:]):
        vocab["next"].setdefault(a, {})
        vocab["next"][a][b] = vocab["next"][a].get(b, 0) + 1
    return vocab


def complete(vocab, prefix, prev="", n=4):
    prefix, prev = prefix.lower().strip(), prev.lower().strip()
    words, after = vocab.get("words", {}), vocab.get("next", {}).get(prev, {})
    scored = {}
    for w, c in words.items():
        if w.startswith(prefix) and w != prefix and len(w) > 1:
            scored[w] = c + 20 * after.get(w, 0)
    if not prefix:                       # predicting the next word
        scored = {w: c * 20 + words.get(w, 0) for w, c in after.items()}
    ranked = [{"w": w, "personal": True} for w, _ in sorted(scored.items(), key=lambda x: -x[1])[:n]]
    if prefix and len(ranked) < n:       # fill with common English
        seen = {r["w"] for r in ranked}
        for w in ENGLISH:
            if w.startswith(prefix) and w != prefix and w not in seen and len(w) > 1:
                ranked.append({"w": w, "personal": False})
                if len(ranked) == n:
                    break
    return ranked
