"""
Build a fine-tuning dataset that teaches a model YOUR texting voice.

Self-supervised: each message you wrote becomes a training example
    keywords (content words only, like aphasic "telegraphic" speech) -> your real message
so no manual labelling is needed.

    .venv/bin/python build_finetune_data.py ~/Desktop/RAG_ATTEMPT/leora_training_data.jsonl

Splits by MESSAGE (not by row), so no message in the test set was ever seen in
training. Output goes to profiles/finetune/ (never committed).
"""

import json
import os
import random
import re
import sys

from style import redact

random.seed(7)
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "profiles", "finetune")
SYSTEM = "You turn a few keywords from a person with aphasia into the full text message they mean, in their own voice."

STOP = set("""a an the and or but so to of in on at for with from by is am are was were be been being
i im i'm me my you your u ur we us our it its it's this that these those he she they them his her
do does did doing have has had having will would can could should just not no yes yeah ya like
really very too also then than there here what when where who why how if as up out about get got""".split())


def keywords_for(message):
    words = re.findall(r"[A-Za-z0-9']+", message.lower())
    content = [w for w in words if w not in STOP and len(w) > 1]
    if len(content) < 2:
        return None
    k = min(len(content), random.randint(2, 4))
    picked = sorted(random.sample(range(len(content)), k))  # keep original order, like real typing
    return " ".join(content[i] for i in picked)


def example(keys, message, them=None):
    user = (f"Them: {them}\n" if them else "") + f"Keywords: {keys}"
    return {"messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": user},
                         {"role": "assistant", "content": message}]}


def main(path, max_train=3000):
    msgs = []
    with open(os.path.expanduser(path), encoding="utf-8") as f:
        for line in f:
            if line.strip():   # .jsonl rows ({"output": ...}) or plain text, one message per line
                msgs.append(json.loads(line)["output"].strip() if path.endswith(".jsonl") else line.strip())
    # one copy of each message, reasonable length, personal details removed
    uniq = list(dict.fromkeys(redact(m) for m in msgs if 3 <= len(m.split()) <= 40 and "http" not in m))
    random.shuffle(uniq)
    n = len(uniq)
    test, valid, train = uniq[:150], uniq[150:300], uniq[300:300 + max_train]

    os.makedirs(OUT, exist_ok=True)
    for name, split in [("train", train), ("valid", valid)]:
        with open(os.path.join(OUT, f"{name}.jsonl"), "w", encoding="utf-8") as f:
            for m in split:
                k = keywords_for(m)
                if k:
                    f.write(json.dumps(example(k, m), ensure_ascii=False) + "\n")
    # test set: fixed keywords so every model is scored on identical inputs
    with open(os.path.join(OUT, "heldout.jsonl"), "w", encoding="utf-8") as f:
        for m in test:
            k = keywords_for(m)
            if k:
                f.write(json.dumps({"keywords": k, "message": m}, ensure_ascii=False) + "\n")
    # everything not in the test set may be used as retrieval examples by the baseline
    with open(os.path.join(OUT, "pool.json"), "w", encoding="utf-8") as f:
        json.dump(uniq[150:], f, ensure_ascii=False)
    print(f"{n} unique messages -> train {len(train)}, valid {len(valid)}, test {len(test)} (held out)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "~/Desktop/RAG_ATTEMPT/leora_training_data.jsonl")
