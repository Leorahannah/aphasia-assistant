"""
Version 2 training data: learn HOW you write, not WHAT you wrote.

For each of your sentences we make several "keyword dropout" exercises: keep a small
subset of its words (mostly 2, sometimes 1-4; mostly content words, sometimes any word),
throw the rest away, and train the model to rebuild the full sentence in your voice.

Design choices that fight memorisation:
  * many DIFFERENT sentences (up to 8,000) rather than many copies of the same one
  * near-duplicate sentences removed ("ok see u soon" / "ok see you soon!")
  * the 150 held-out test messages from v1 are excluded, so scores stay comparable
  * ~1/3 of exercises get simulated aphasia word errors (see paraphasia.py)
  * every target sentence is at least 2 words longer than its keywords, so the model
    always has to ADD words - it never learns that echoing the keywords is an answer

    .venv/bin/python build_finetune_v2.py ~/Desktop/RAG_ATTEMPT/leora_training_data.jsonl
Output: profiles/finetune_v2/  (never committed)
"""

import json
import os
import random
import re
import sys

from build_finetune_data import OUT, STOP, example
from paraphasia import corrupt
from style import redact

V2 = OUT + "_v2"
rng = random.Random(23)


def norm(t):
    return re.sub(r"[^a-z0-9 ]", "", t.lower().replace("you", "u")).strip()


def subset(message):
    words = re.findall(r"[A-Za-z0-9']+", message.lower())
    content = [w for w in words if w not in STOP and len(w) > 1]
    pool = content if (content and rng.random() < 0.85) else words   # mostly content words
    if len(pool) < 1:
        return None
    k = min(len(pool), rng.choices([1, 2, 3, 4], weights=[1, 6, 2, 1])[0])
    idx = sorted(rng.sample(range(len(pool)), k))                      # keep typed order
    return " ".join(pool[i] for i in idx)


def main(path, n_sentences=8000, per_sentence=2, error_rate=0.33):
    held = {json.loads(l)["message"] for l in open(os.path.join(OUT, "heldout.jsonl"), encoding="utf-8")}
    msgs, seen = [], set()
    for line in open(os.path.expanduser(path), encoding="utf-8"):
        if not line.strip():
            continue
        m = redact(json.loads(line)["output"].strip())
        key = norm(m)
        if 5 <= len(m.split()) <= 40 and "http" not in m and m not in held and key not in seen:
            seen.add(key)
            msgs.append(m)
    rng.shuffle(msgs)
    valid_msgs, train_msgs = msgs[:200], msgs[200:200 + n_sentences]

    nb_path = os.path.join(OUT + "_robust", "neighbors.json")
    neighbors = json.load(open(nb_path)) if os.path.exists(nb_path) else {}

    def exercises(sentences, reps):
        out = []
        for m in sentences:
            for _ in range(reps):
                k = subset(m)
                if not k or len(m.split()) < len(k.split()) + 2:
                    continue
                if rng.random() < error_rate:
                    k = corrupt(k, neighbors, rng)
                out.append(example(k, m))
        rng.shuffle(out)
        return out

    os.makedirs(V2, exist_ok=True)
    for name, rows in [("train", exercises(train_msgs, per_sentence)), ("valid", exercises(valid_msgs, 1))]:
        with open(os.path.join(V2, f"{name}.jsonl"), "w", encoding="utf-8") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
        print(f"{name}: {len(rows)} exercises")
    # every training sentence, for the memorisation check
    with open(os.path.join(V2, "train_sentences.json"), "w", encoding="utf-8") as f:
        json.dump(train_msgs, f, ensure_ascii=False)
    print(f"{len(msgs)} unique sentences after removing near-duplicates and held-out ones; "
          f"training on {len(train_msgs)}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "~/Desktop/RAG_ATTEMPT/leora_training_data.jsonl")
