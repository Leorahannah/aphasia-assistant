"""
Did fine-tuning actually learn my voice?  Scores models against the HELD-OUT
messages from build_finetune_data.py (never seen in training).

For each test message we give every system the same keywords, take 3 suggestions,
and compare them with what was really written:
  meaning  - embedding similarity to the real message (0-1)
  style    - matches the real message's habits: lowercase start, final period,
             emoji, apostrophes, similar length (0-1)
  echo     - share of suggestions that just repeat the keywords (adding at most one word);
             useless to someone with aphasia even when it scores well on short targets
  copied   - share of suggestions that are near-copies (>= 90% similar) of a sentence
             used in training. Should be ~0: the model must write NEW sentences.
  best-of-3 scores use the closest of the 3 suggestions, like a user picking one.

    .venv/bin/python evaluate_personal.py            # all systems
    .venv/bin/python evaluate_personal.py --n 50     # quicker
Results are saved to profiles/finetune/eval_results.json (numbers only).
"""

import argparse
import difflib
import json
import os
import random
import re
import time

import numpy as np

import rag_backend_server as server
from build_finetune_data import OUT, SYSTEM
from style import EMOJI, analyze

BASE = "mlx-community/Qwen3-4B-4bit"
ADAPTER = os.path.join(OUT, "adapter")


def habits_of(t):
    t = t.strip()
    return (t[:1].islower(), t.endswith("."), bool(EMOJI.search(t)),
            bool(re.search(r"\b(cant|dont|im|wont|didnt)\b", t.lower())), len(t.split()))


def _norm(t):
    return re.sub(r"[^a-z0-9 ]", "", t.lower()).strip()


def training_sentences():
    """Every sentence any personal model was trained on (v1 and v2)."""
    out = set()
    for path in [os.path.join(OUT, "train.jsonl"), os.path.join(OUT + "_robust", "train.jsonl")]:
        if os.path.exists(path):
            out |= {_norm(json.loads(l)["messages"][2]["content"]) for l in open(path, encoding="utf-8")}
    v2 = os.path.join(OUT + "_v2", "train_sentences.json")
    if os.path.exists(v2):
        out |= {_norm(m) for m in json.load(open(v2, encoding="utf-8"))}
    by_len = {}
    for t in out:
        by_len.setdefault(len(t) // 5, []).append(t)
    return by_len


def is_copy(text, by_len):
    t = _norm(text)
    if len(t) < 12:          # very short replies ("ok lol") are naturally repeated, not memorised
        return False
    cands = by_len.get(len(t) // 5, []) + by_len.get(len(t) // 5 - 1, []) + by_len.get(len(t) // 5 + 1, [])
    for c in cands:
        m = difflib.SequenceMatcher(None, t, c)
        if m.real_quick_ratio() >= 0.9 and m.quick_ratio() >= 0.9 and m.ratio() >= 0.9:
            return True
    return False


def is_echo(text, keywords):
    k = set(re.findall(r"[a-z0-9']+", keywords.lower()))
    w = re.findall(r"[a-z0-9']+", text.lower())
    return len([x for x in w if x not in k]) <= 1


def style_score(pred, real):
    p, r = habits_of(pred), habits_of(real)
    checks = [p[0] == r[0], p[1] == r[1], p[2] == r[2], p[3] == r[3], abs(p[4] - r[4]) <= max(3, r[4] * 0.5)]
    return sum(checks) / len(checks)


class MLXSystem:
    def __init__(self, adapter=None):
        from mlx_lm import load
        self.model, self.tok = load(BASE, adapter_path=adapter)

    def __call__(self, keywords, n=3):
        from mlx_lm import generate
        from mlx_lm.sample_utils import make_sampler
        msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"Keywords: {keywords}"}]
        prompt = self.tok.apply_chat_template(msgs, add_generation_prompt=True, enable_thinking=False)
        out = []
        for _ in range(n):
            text = generate(self.model, self.tok, prompt, max_tokens=60, sampler=make_sampler(temp=0.8, top_p=0.9))
            out.append(text.replace("<think>", "").replace("</think>", "").strip().split("\n")[0])
        return out


class PromptSystem:
    """The current app: Qwen 3 8B + style rules + retrieval over the person's OTHER messages."""

    def __init__(self):
        pool = json.load(open(os.path.join(OUT, "pool.json"), encoding="utf-8"))
        random.seed(1)
        sample = random.sample(pool, min(400, len(pool)))
        self.meta = {"name": "Me", "examples": [{"text": m, "source": "imported", "context": ""} for m in sample],
                     "style": analyze(own=sample)}
        self.vecs = server.embed(sample)

    def __call__(self, keywords, n=3):
        return server.suggest(self.meta, self.vecs, keywords, [])["completions"][:n]


def run(name, system, tests, train_by_len=None):
    rows = []
    for i, t in enumerate(tests):
        t0 = time.time()
        sugg = [s for s in system(t["keywords"]) if s] or [""]
        dt = time.time() - t0
        sims = server.embed(sugg + [t["message"]], "document")
        meaning = [float(sims[j] @ sims[-1]) for j in range(len(sugg))]
        style = [style_score(s, t["message"]) for s in sugg]
        rows.append({"meaning": np.mean(meaning), "meaning_best": max(meaning),
                     "style": np.mean(style), "style_best": max(style), "secs": dt,
                     "copied": np.mean([is_copy(s, train_by_len or {}) for s in sugg]),
                     "echo": np.mean([is_echo(s, t["keywords"]) for s in sugg])})
        if i < 3:
            print(f"  [{t['keywords']}] -> {sugg[0]}")
    summary = {k: round(float(np.mean([r[k] for r in rows])), 3) for k in rows[0]}
    print(f"{name}: {summary}", flush=True)
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--systems", default="finetuned,base,app")
    ap.add_argument("--testset", default="heldout", help="heldout (clean keywords) or heldout_errors")
    ap.add_argument("--out", default="eval_results.json")
    ap.add_argument("--min-extra", type=int, default=0,
                    help="only messages at least this many words longer than their keywords")
    args = ap.parse_args()
    tests = [json.loads(l) for l in open(os.path.join(OUT, f"{args.testset}.jsonl"), encoding="utf-8")]
    tests = [t for t in tests if len(t["message"].split()) >= len(t["keywords"].split()) + args.min_extra][: args.n]
    print(f"Scoring on {len(tests)} held-out messages ({args.testset})\n")
    train_sentences = training_sentences()
    results = {}
    for name in args.systems.split(","):
        system = {"finetuned": lambda: MLXSystem(ADAPTER), "base": lambda: MLXSystem(None),
                  "robust": lambda: MLXSystem(OUT + "_robust/adapter"),
                  "v2": lambda: MLXSystem(OUT + "_v2/adapter"), "app": PromptSystem}.get(
            name, lambda: MLXSystem(OUT + "_v2/ckpt" + name.split("_")[-1]))()   # e.g. v2_400 -> checkpoint 400
        results[name] = run(name, system, tests, train_sentences)
        del system
    path = os.path.join(OUT, args.out)
    old = json.load(open(path)) if os.path.exists(path) else {}
    old.setdefault(args.testset, {}).update(results)   # keep earlier runs
    with open(path, "w") as f:
        json.dump(old, f, indent=2)
    print("\n" + json.dumps(results, indent=2))
