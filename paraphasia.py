"""
Simulated paraphasias: the word errors people with aphasia make.

  semantic  - a related but wrong word   ("dog" -> "cat", "fork" -> "spoon")
  phonemic  - sound/letter slips          ("table" -> "tagle", "dinner" -> "dinnr")

Used to augment training data so the voice model learns to recover the intended
message even when the keywords contain errors, and to build a harder test set.

    .venv/bin/python paraphasia.py     # builds profiles/finetune_robust/ from profiles/finetune/
"""

import json
import os
import random

import numpy as np

SIMILAR = ["bp", "dt", "gk", "mn", "fv", "sz", "aeiou", "lr"]
_SOUND = {c: grp for grp in SIMILAR for c in grp}


def phonemic(word, rng):
    if len(word) < 4:
        return word
    w = list(word)
    i = rng.randrange(1, len(w) - 1)
    op = rng.choice(["swap", "sub", "drop"])
    if op == "swap":
        w[i], w[i + 1 if i + 1 < len(w) else i - 1] = w[i + 1 if i + 1 < len(w) else i - 1], w[i]
    elif op == "sub" and w[i] in _SOUND:
        w[i] = rng.choice([c for c in _SOUND[w[i]] if c != w[i]] or [w[i]])
    else:
        del w[i]
    out = "".join(w)
    return out if out != word else word[:-1]


def build_neighbors(words, embed, k=5, min_sim=0.55):
    """Semantic neighbours of each word using the same local embedding model."""
    words = sorted(set(words))
    vecs = np.vstack([embed(words[i:i + 32]) for i in range(0, len(words), 32)])
    sims = vecs @ vecs.T
    out = {}
    for i, w in enumerate(words):
        order = np.argsort(-sims[i])[1:k * 4]
        near = [words[j] for j in order
                if sims[i, j] >= min_sim and words[j][:4] != w[:4] and len(words[j]) > 2][:k]
        if near:
            out[w] = near
    return out


def corrupt(keywords, neighbors, rng, rate=0.5):
    """Introduce at least one paraphasic error into a keyword string."""
    words = keywords.split()
    idx = [i for i in range(len(words)) if len(words[i]) > 2] or [0]
    targets = [i for i in idx if rng.random() < rate] or [rng.choice(idx)]
    for i in targets:
        w = words[i]
        if w in neighbors and rng.random() < 0.45:
            words[i] = rng.choice(neighbors[w])
        else:
            words[i] = phonemic(w, rng)
    if len(words) > 2 and rng.random() < 0.2:
        rng.shuffle(words)
    return " ".join(words)


def main():
    import rag_backend_server as server
    from build_finetune_data import OUT

    rng = random.Random(11)
    robust = OUT + "_robust"
    os.makedirs(robust, exist_ok=True)
    load = lambda f: [json.loads(l) for l in open(os.path.join(OUT, f), encoding="utf-8")]
    train, valid, held = load("train.jsonl"), load("valid.jsonl"), load("heldout.jsonl")

    kw = lambda ex: ex["messages"][1]["content"].split("Keywords: ", 1)[1]
    vocab = {w for ex in train + valid for w in kw(ex).split()} | {w for h in held for w in h["keywords"].split()}
    print(f"finding semantic neighbours for {len(vocab)} words…")
    neighbors = build_neighbors(vocab, lambda ws: server.embed(ws, "query"))
    json.dump(neighbors, open(os.path.join(robust, "neighbors.json"), "w"))

    def with_errors(ex):
        ex = json.loads(json.dumps(ex))
        ex["messages"][1]["content"] = "Keywords: " + corrupt(kw(ex), neighbors, rng)
        return ex

    # Same total size as the clean set (fair comparison): half clean, half with errors.
    for name, split in [("train", train), ("valid", valid)]:
        mixed = [with_errors(ex) if i % 2 else ex for i, ex in enumerate(split)]
        with open(os.path.join(robust, f"{name}.jsonl"), "w", encoding="utf-8") as f:
            f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in mixed)
    # Harder test set: the same held-out messages, keywords with errors.
    with open(os.path.join(OUT, "heldout_errors.jsonl"), "w", encoding="utf-8") as f:
        for h in held:
            f.write(json.dumps({"keywords": corrupt(h["keywords"], neighbors, rng), "message": h["message"]},
                               ensure_ascii=False) + "\n")
    print(f"robust train {len(train)}, valid {len(valid)}; heldout_errors {len(held)}")
    for h in held[:3]:
        print("  example:", h["keywords"], "->", corrupt(h["keywords"], neighbors, random.Random(3)))


if __name__ == "__main__":
    main()
