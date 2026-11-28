"""
Local, private backend for the Aphasia Chat Assistant.

Everything runs on this machine through Ollama — no text is sent to any
third-party AI service.

  * POST /profile   build a voice profile from the calibration quiz and any
                    pasted past messages. Examples are embedded ONCE here and
                    cached on disk.
  * POST /generate  keywords + the last few chat turns -> 3 suggestions in the
                    user's voice. Only the new query is embedded per request.
  * POST /feedback  the suggestion the user picked is added to their profile
                    (so it keeps adapting) and logged as fine-tuning data.
"""

import difflib
import json
import os
import tempfile
import re
import uuid
from collections import Counter

import numpy as np
import requests
from flask import Flask, jsonify, request
from flask_cors import CORS

import ontology as onto
import sources
import voice_model
from completion import build_vocab, complete, update_vocab
from style import analyze, apply_habits, redact

OLLAMA = os.getenv("OLLAMA_URL", "http://localhost:11434")
CHAT_MODEL = os.getenv("CHAT_MODEL", "qwen3:8b")  # best speed/quality on a 16 GB Mac (see evaluate_models.py)
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
PROFILES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "profiles")
HISTORY_TURNS = 6   # only the most recent turns are sent to the model
TOP_K = 6           # how many of the user's own examples to show the model

os.makedirs(PROFILES_DIR, exist_ok=True)
app = Flask(__name__)
CORS(app, origins=["http://localhost:3000"])


# ---------- Ollama helpers ----------

def embed(texts, kind="document"):
    # nomic-embed-text expects task prefixes for best retrieval quality
    prefix = "search_document: " if kind == "document" else "search_query: "
    out = []
    for i in range(0, len(texts), 32):  # large batches can crash Ollama's embedding runner
        res = requests.post(f"{OLLAMA}/api/embed",
                            json={"model": EMBED_MODEL, "input": [prefix + t for t in texts[i:i + 32]]},
                            timeout=120)
        res.raise_for_status()
        out += res.json()["embeddings"]
    vecs = np.array(out, dtype=np.float32)
    return vecs / (np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-10)


def chat_json(prompt, schema, temperature=0.8, model=None):
    model = model or CHAT_MODEL
    res = requests.post(f"{OLLAMA}/api/chat", json={
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "format": schema,
        "stream": False,
        "keep_alive": "60m",
        "options": {"temperature": temperature, "top_p": 0.9, "repeat_penalty": 1.1},
        # Qwen 3 "thinks" out loud by default; we only want the answer
        **({"think": False} if model.startswith("qwen3") else {}),
    }, timeout=180)
    res.raise_for_status()
    return json.loads(res.json()["message"]["content"])


# ---------- profile storage ----------

def _paths(pid):
    safe = re.sub(r"[^a-f0-9]", "", pid)
    return (os.path.join(PROFILES_DIR, f"{safe}.json"),
            os.path.join(PROFILES_DIR, f"{safe}.npy"),
            os.path.join(PROFILES_DIR, f"{safe}.training.jsonl"))


def load_profile(pid):
    meta_path, vec_path, _ = _paths(pid)
    if not pid or not os.path.exists(meta_path):
        return None, None
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    return meta, np.load(vec_path)


def save_profile(pid, meta, vecs):
    meta_path, vec_path, _ = _paths(pid)
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    np.save(vec_path, vecs)


def restyle(meta):
    """Recompute style traits + rules from everything we know about the person."""
    ex = meta["examples"]
    own = [e["text"] for e in ex if e["source"] in ("scenario", "imported")]
    meta["style"] = analyze(
        own=own,
        picked=[e["text"] for e in ex if e["source"] == "chat"],
        quiz=[e["text"] for e in ex if e["source"] == "quiz"],
    )
    return meta


# Small local models occasionally leak non-English tokens or stray accents.
_JUNK = re.compile(r"[\u0300-\u036f\u3000-\u9fff\uac00-\ud7af\uff00-\uffef]")


def clean(text):
    return re.sub(r"\s{2,}", " ", _JUNK.sub("", text)).strip().strip('"')


def classify_entities(cands):
    """One local-LLM call to label ontology candidates."""
    listing = "\n".join(f"- {c['key']} (mentioned {c['mentions']}x; appears with: {', '.join(c['related'])})"
                         for c in cands)
    prompt = f"""These words come from one person's text messages. For each, decide what it is in their life.
type: person, pet, place, organization, activity, or other (other = slang, common words, typos).
relation: a short label like "sister", "friend", "dog", "university", "city", "workplace" ("" if unknown).
{listing}
"""
    schema = {"type": "object", "properties": {"items": {"type": "array", "items": {
        "type": "object", "properties": {
            "key": {"type": "string"},
            "type": {"type": "string", "enum": ["person", "pet", "place", "organization", "activity", "other"]},
            "relation": {"type": "string"}},
        "required": ["key", "type", "relation"]}}}, "required": ["items"]}
    labels = {i["key"].lower(): i for i in chat_json(prompt, schema, temperature=0.1)["items"]}
    for c in cands:
        lab = labels.get(c["key"], {})
        c["type"], c["relation"] = lab.get("type", "other"), lab.get("relation", "")
    return cands


def refresh_graph(meta, texts=None):
    """Rebuild the graph from messages when we have them; otherwise keep its learned
    connections and just sync nodes with the (edited) ontology."""
    world = meta.get("ontology", [])
    if texts is not None:
        meta["graph"] = onto.build_graph(texts, world, meta["name"])
        return
    old = meta.get("graph") or {"nodes": [], "edges": []}
    keep_edges = [e for e in old["edges"] if e["source"] != "me"]
    fresh = onto.build_graph([], world, meta["name"])
    ids = {n["id"] for n in fresh["nodes"]}
    topics = [n for n in old["nodes"] if n["type"] == "topic"]
    keep_edges = [e for e in keep_edges if e["source"] in ids and (e["target"] in ids or e["target"].startswith("t:"))]
    meta["graph"] = {"nodes": fresh["nodes"] + topics, "edges": fresh["edges"] + keep_edges}


def public_profile(meta):
    counts = Counter(e["source"] for e in meta["examples"])
    return {"id": meta["id"], "name": meta["name"], "traits": meta["style"]["traits"],
            "rules": meta["style"]["rules"], "example_count": len(meta["examples"]),
            "counts": counts, "privacy": meta.get("privacy", {}),
            "ontology": meta.get("ontology", []), "personal_model": voice_model.available(),
            "sources": meta.get("sources", []), "graph": meta.get("graph")}


# ---------- routes ----------

@app.get("/health")
def health():
    return jsonify({"ok": True, "model": CHAT_MODEL})


@app.post("/warmup")
def warmup():
    # loads the model into memory so the first real request is fast
    try:
        requests.post(f"{OLLAMA}/api/generate",
                      json={"model": CHAT_MODEL, "prompt": "", "keep_alive": "60m"}, timeout=120)
        embed(["warmup"], "query")
        if voice_model.available():
            voice_model.suggest("hi", n=1)   # load the personal model now, not on the first real request
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 503


@app.post("/profile")
def create_profile():
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()[:40] or "Me"
    picks = data.get("picks") or []
    scenarios = [s for s in (data.get("scenarios") or []) if (s.get("answer") or "").strip()]
    # Personal details (emails, phone numbers, links, addresses) are removed before anything is stored.
    raw = [s.strip() for s in (data.get("samples") or []) if s.strip()][:2000]
    samples = [redact(s) for s in raw]
    redacted = sum(1 for a, b in zip(raw, samples) if a != b)
    # style_only: learn the style from pasted messages, then throw the messages away
    style_only = bool(data.get("style_only", True))

    examples = (
        [{"text": p["chosen"], "source": "quiz", "context": p.get("situation", "")} for p in picks]
        + [{"text": redact(s["answer"].strip()), "source": "scenario", "context": s.get("scenario", "")}
           for s in scenarios]
        + ([] if style_only else [{"text": s, "source": "imported", "context": ""} for s in samples])
    )
    if not examples:
        return jsonify({"error": "No answers yet"}), 400

    try:
        vecs = embed([e["text"] for e in examples])
    except Exception as e:
        print("Embedding error:", e)
        return jsonify({"error": "The local model isn't running. Start Ollama and try again."}), 503

    pid = uuid.uuid4().hex
    meta = {"id": pid, "name": name, "examples": examples,
            "privacy": {"style_only": style_only, "imported": len(samples), "redacted": redacted}}
    # In style-only mode the pasted messages shape the style analysis once and are never saved.
    meta["style"] = analyze(
        own=[e["text"] for e in examples if e["source"] == "scenario"] + samples,
        quiz=[e["text"] for e in examples if e["source"] == "quiz"],
    )
    if not style_only:
        restyle(meta)
    meta["vocab"] = build_vocab([e["text"] for e in examples] + samples)  # word counts only
    own_texts = [e["text"] for e in examples if e["source"] != "quiz"] + samples
    meta["ontology"] = onto.build(own_texts, classify_entities, exclude={name.lower()})
    refresh_graph(meta, own_texts)
    save_profile(pid, meta, vecs)
    return jsonify(public_profile(meta))


@app.get("/profile/<pid>")
def get_profile(pid):
    meta, _ = load_profile(pid)
    if not meta:
        return jsonify({"error": "not found"}), 404
    return jsonify(public_profile(meta))


def suggest(meta, vecs, keywords, history, model=None):
    """Core logic: keywords + recent history -> suggestions in the person's voice."""
    name = meta["name"]
    convo = "\n".join(f"{name if m.get('role') == 'aphasia' else 'Them'}: {m.get('text', '')}"
                      for m in history) or "(no messages yet)"
    last_them = next((m.get("text", "") for m in reversed(history) if m.get("role") != "aphasia"), "")

    try:
        q = embed([f"{last_them} {keywords}".strip()], "query")[0]
    except Exception as e:
        print("Embedding error:", e)
        raise RuntimeError("The local model isn't running. Start Ollama and try again.") from e

    scores = vecs @ q
    top = [meta["examples"][i] for i in np.argsort(-scores)[:TOP_K]]
    examples_text = "\n".join(f"- {e['text']}" for e in top)
    rules = "\n".join(f"- {r}" for r in meta["style"]["rules"])
    entities = onto.relevant(meta.get("ontology", []), keywords.split() + last_them.split())
    facts = onto.query(meta.get("graph"), meta.get("ontology", []), keywords.split() + last_them.split())["facts"]
    world = "; ".join(facts) or ", ".join(onto.describe(e) for e in entities) or "(none)"

    # Order matters for speed: the fixed instructions come first so Ollama can reuse
    # them from its cache; only the parts that change are re-read on each request.
    prompt = f"""You help a person with aphasia send text messages. They can only type a few keywords. Work out what they mean and write it as natural messages.

Step 1, "meaning": what they most likely mean, as complete, grammatical sentences: first person, correct tense, all the small words filled in, as a direct reply to the last message. Keywords are fragments:
- Question words (who, what, when, where, why, how, which) mean they are ASKING something.
- "thanks"/"sorry" are said to the person they are talking to.
- "yes"/"no" answer the other person's question.
- Keywords may contain aphasia word errors: a misspelling ("dinnr") or a related-but-wrong word ("fork" meaning "spoon", "cat" meaning "dog"). Use the conversation and their life (below) to infer the intended word.
- If a keyword is a relation like "mom" or "dog" and their life includes that person or pet, use the name when natural.
Examples (different conversations):
  Them: "Are you coming to the party?"  keys: "no work late who going"  -> "No, I have to work late. Who's going?"
  Them: "Congrats on the new place!"  keys: "thanks boxes everywhere"  -> "Thank you! There are boxes everywhere."
  Them: "Can you call me?"  keys: "yes after lunch busy now"  -> "Yes, after lunch. I'm busy right now."

Step 2, "mood": happy, sad or neutral: the feeling of the meaning.

Step 3, "suggestions": 3 natural messages that each say the FULL meaning in their tone:
  1. close to the meaning, said naturally
  2. a little shorter
  3. a little warmer or more expressive
Rules:
- Keep every detail of the meaning; never drop or invent information.
- Proper grammar and spelling, complete sentences, no emoji. (Their capitalization, abbreviations and emoji are added automatically afterwards.)
- If the meaning includes a question, keep it as a question.
- English only.

Their name is {name}. Their tone:
{rules}

People and things in {name}'s life that may be relevant: {world}

Messages {name} has written before (for tone and word choice):
{examples_text}

Conversation so far:
{convo}

{name} typed these keywords: "{keywords}"
"""

    # field order matters: the model works out meaning and mood before writing
    schema = {"type": "object",
              "properties": {"meaning": {"type": "string"},
                             "mood": {"type": "string", "enum": ["happy", "sad", "neutral"]},
                             "suggestions": {"type": "array", "items": {"type": "string"},
                                             "minItems": 3, "maxItems": 3}},
              "required": ["meaning", "mood", "suggestions"]}
    try:
        out = chat_json(prompt, schema, temperature=0.6, model=model)
        fluent = [c for c in (clean(s) for s in out.get("suggestions", [])) if c][:3]
    except Exception as e:
        print("Generation error:", e)
        raise RuntimeError("Couldn't reach the local model. Is Ollama running?") from e

    suggestions = apply_habits(fluent, meta["style"].get("habits", {}), out.get("mood", "neutral"))
    return {"completions": suggestions, "meaning": out.get("meaning", ""),
            "examples_used": [e["text"] for e in top[:3]], "entities": entities, "engine": "general"}


def understand(meta, keywords, history):
    """Step 1 of the personal engine: use the general model to read the conversation and
    work out what the keywords mean as a reply. Short output, so it's quick."""
    name = meta["name"]
    convo = "\n".join(f"{name if m.get('role') == 'aphasia' else 'Them'}: {m.get('text', '')}"
                      for m in history[-4:])
    last_them = next((m.get("text", "") for m in reversed(history) if m.get("role") != "aphasia"), "")
    facts = onto.query(meta.get("graph"), meta.get("ontology", []), keywords.split() + last_them.split())["facts"]
    prompt = f"""A person with aphasia typed a few keywords as their reply in a text conversation.
Write what they most likely mean: one or two short, complete, first-person sentences that directly answer the last message.
- Question words (who, what, when, where, why, how) mean they are ASKING something.
- "yes"/"no" answer the other person's question; "thanks"/"sorry" are said to the other person.
- Keywords may contain aphasia word errors (misspellings, or a related-but-wrong word).
- Use details from the conversation when the keywords point to them; don't invent new ones.
People and things in their life: {"; ".join(facts) or "(none)"}

Conversation:
{convo}

Keywords: "{keywords}"
"""
    schema = {"type": "object", "properties": {"meaning": {"type": "string"}}, "required": ["meaning"]}
    return clean(chat_json(prompt, schema, temperature=0.2).get("meaning", ""))


def personal_keywords(typed, meaning, limit=4):
    """Keywords for the fine-tuned model: everything the person typed, plus the most important
    words from the understood meaning, in the order they appear in it (as in training)."""
    from build_finetune_data import STOP
    typed_l = [w.lower() for w in typed]
    meaning_words = re.findall(r"[A-Za-z0-9']+", meaning.lower())
    extra = [w for w in dict.fromkeys(meaning_words) if w not in STOP and len(w) > 2 and w not in typed_l]
    keep = set(typed_l) | set(extra[: max(0, limit - len(typed_l))])
    ordered = [w for w in dict.fromkeys(meaning_words) if w in keep]
    return ordered + [w for w in typed if w.lower() not in ordered]


def suggest_personal(meta, keywords, history):
    """Personal engine: the general model reads the conversation and works out the meaning;
    the fine-tuned model then writes it in the person's own voice. The ontology fills in
    names and repairs garbled ones."""
    words = [w.strip(".,!?;:") for w in keywords.split() if w.strip(".,!?;:")]
    entities = onto.relevant(meta.get("ontology", []), words)
    fixed = []
    for w in words:   # replace, never append: "dog" -> Biscuit, "bisqit" -> Biscuit
        lw = w.lower()
        match = next((e["name"] for e in entities if lw != e["name"].lower() and (
            lw == (e.get("relation") or "").lower()
            or (lw[:1] == e["name"].lower()[:1]
                and onto.difflib.SequenceMatcher(None, lw, e["name"].lower()).ratio() >= 0.8))), None)
        fixed.append(match or w)
    meaning = ""
    if any(m.get("role") != "aphasia" for m in history):
        try:
            meaning = understand(meta, " ".join(fixed), history)
        except Exception as e:
            print("understand failed:", e)
    keys = " ".join(personal_keywords(fixed, meaning)) if meaning else " ".join(fixed)
    return {"completions": voice_model.suggest(keys), "meaning": meaning, "examples_used": [],
            "entities": entities, "engine": "personal", "keywords_used": keys}


@app.post("/generate")
def generate():
    data = request.get_json() or {}
    keywords = (data.get("keywords") or "").strip()
    history = (data.get("history") or [])[-HISTORY_TURNS:]
    meta, vecs = load_profile(data.get("profile_id") or "")

    if not keywords:
        return jsonify({"error": "No keywords provided"}), 400
    if meta is None:
        return jsonify({"error": "Profile not found. Please redo calibration."}), 404

    try:
        if data.get("engine") == "personal" and voice_model.available():
            return jsonify(suggest_personal(meta, keywords, history))
        return jsonify(suggest(meta, vecs, keywords, history))
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 503


WHISPER = os.getenv("WHISPER_MODEL", "mlx-community/whisper-small.en-mlx")


@app.post("/transcribe")
def transcribe():
    """Local speech-to-text (Whisper on Apple MLX). Audio never leaves this computer."""
    audio = request.files.get("audio")
    if not audio:
        return jsonify({"error": "No audio"}), 400
    meta, _ = load_profile(request.form.get("profile_id", ""))
    # Hint Whisper with the names in this person's world so it spells them right.
    names = ", ".join(e["name"] for e in (meta or {}).get("ontology", [])[:20])
    fd, path = tempfile.mkstemp(suffix=".webm")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(audio.read())
        import mlx_whisper
        out = mlx_whisper.transcribe(path, path_or_hf_repo=WHISPER,
                                     initial_prompt=f"Names: {names}." if names else None)
        return jsonify({"text": out.get("text", "").strip()})
    except Exception as e:
        print("Transcribe error:", e)
        return jsonify({"error": "Couldn't transcribe that. Try again?"}), 500
    finally:
        os.remove(path)  # recordings are never kept


@app.post("/sources/import")
def import_sources():
    """Add the person's own writing from uploaded files: texts, WhatsApp, emails, datasets."""
    meta, vecs = load_profile(request.form.get("profile_id", ""))
    if meta is None:
        return jsonify({"error": "Profile not found"}), 404
    keep_examples = request.form.get("keep") == "true"
    report, new = [], []
    for f in request.files.getlist("files"):
        try:
            kind, msgs = sources.parse(f.filename, f.read(), meta["name"])
        except Exception as e:
            report.append({"file": f.filename, "kind": "unreadable", "found": 0, "kept": 0, "redacted": 0})
            print("import error:", e)
            continue
        kept, redacted = sources.clean(msgs)
        report.append({"file": f.filename, "kind": kind, "found": len(msgs), "kept": len(kept),
                       "redacted": redacted, "keep": keep_examples})
        new += kept
    if not new:
        return jsonify({"error": "No messages found in those files.", "report": report}), 400

    ex = meta["examples"]
    own = [e["text"] for e in ex if e["source"] in ("scenario", "imported")] + new
    meta["style"] = analyze(own=own, picked=[e["text"] for e in ex if e["source"] == "chat"],
                            quiz=[e["text"] for e in ex if e["source"] == "quiz"])
    vocab = meta.setdefault("vocab", build_vocab([e["text"] for e in ex]))
    for t in new:
        update_vocab(vocab, t)
    by_hand = [e for e in meta.get("ontology", []) if e.get("added_by_hand")]
    learned = onto.build(own, classify_entities, exclude={meta["name"].lower()})
    meta["ontology"] = by_hand + [e for e in learned if e["key"] not in {h["key"] for h in by_hand}]
    refresh_graph(meta, own)
    if keep_examples:  # store up to 2,000 as searchable examples; the rest only shape style/vocab
        add = new[:2000]
        vecs = np.vstack([vecs] + [embed(add[i:i + 32]) for i in range(0, len(add), 32)])
        ex += [{"text": t, "source": "imported", "context": ""} for t in add]
    priv = meta.setdefault("privacy", {})
    priv["imported"] = priv.get("imported", 0) + len(new)
    priv["redacted"] = priv.get("redacted", 0) + sum(r["redacted"] for r in report)
    meta["sources"] = meta.get("sources", []) + report
    save_profile(meta["id"], meta, vecs)
    return jsonify({"report": report, "profile": public_profile(meta)})


@app.get("/model/status")
def model_status():
    """What the personal voice model was trained on and how it scored."""
    from build_finetune_data import OUT

    def lines(folder, name):
        path = os.path.join(folder, name)
        return sum(1 for _ in open(path, encoding="utf-8")) if os.path.exists(path) else 0

    def load(name):
        path = os.path.join(OUT, name)
        return json.load(open(path)) if os.path.exists(path) else {}
    data_dir = os.path.dirname(voice_model.ADAPTER)     # dataset the active adapter was trained on
    adapter = os.path.join(voice_model.ADAPTER, "adapters.safetensors")
    version = os.path.basename(data_dir).replace("finetune", "v1").replace("v1_", "")
    return jsonify({
        "available": voice_model.available(),
        "base": voice_model.BASE,
        "adapter": version,
        "adapter_mb": round(os.path.getsize(adapter) / 1e6, 1) if os.path.exists(adapter) else 0,
        "train_examples": lines(data_dir, "train.jsonl"),
        "heldout": lines(OUT, "heldout.jsonl"),
        "eval": load("eval_results.json"),
        "eval_longer": load("eval_longer.json").get("heldout", {}),   # messages 3+ words longer than keywords
    })


@app.post("/simplify")
def simplify_text(text, sender="They"):
    """Rewrite a message using aphasia-friendly guidelines, without changing who says what
    and without adding anything. Output is checked in code, not just trusted."""
    prompt = f"""You help a person with aphasia read a text message. Rewrite it so it is very easy to understand.
Rules:
- 1 to 3 very short sentences (at most 8 words each), one idea per sentence. Never repeat an idea.
- Leave out greetings and filler ("hey", "lol", "haha").
- The sender's "I/me/my" becomes their name. "You" still means the reader.
- Every question stays a question. NEVER answer it or guess the answer ("How's Biscuit?" stays "How is Biscuit?").
- A request stays a question ("can you...?"). Never turn it into an order.
- Keep every fact exactly. NEVER add anything that is not in the message (no times, dates, places, names).
- If the message asks something, end with that question.
- key_words: 1-4 important words copied exactly from the message (names, times, places, the main thing). Never "hey", "you", "do".

Example. Message from Sam: "hey!! are you coming to the party tonight? it starts at 9 and jake is bringing pizza lol"
{{"sentences": ["The party is tonight at 9.", "Jake is bringing pizza.", "Are you coming?"], "key_words": ["party", "tonight", "9", "pizza"]}}

Example. Message from Sam: "I'm so sorry I missed your call, work was crazy. can I call you after dinner?"
{{"sentences": ["Sam is sorry they missed your call.", "Sam was busy at work.", "Can Sam call you after dinner?"], "key_words": ["sorry", "call", "dinner"]}}

Example. Message from Sam: "omg how was the trip?? did u end up seeing the eiffel tower or was it too rainy"
{{"sentences": ["How was your trip?", "Did you see the Eiffel Tower?", "Or was it too rainy?"], "key_words": ["trip", "Eiffel Tower", "rainy"]}}

Example. Message from Sam: "wanna grab coffee later?"
{{"sentences": ["Do you want to get coffee later?"], "key_words": ["coffee", "later"]}}

Message from {sender}: {text}
"""
    schema = {"type": "object", "properties": {
        "sentences": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 4},
        "key_words": {"type": "array", "items": {"type": "string"}, "maxItems": 4}},
        "required": ["sentences", "key_words"]}
    source = text.lower()
    nums_in = set(re.findall(r"\d+", text))

    def invented(sentence):   # a number/time the sender never wrote = made up
        return any(n not in nums_in for n in re.findall(r"\d+", sentence))

    for temp in (0.1, 0.0):
        out = chat_json(prompt, schema, temperature=temp)
        sentences = [clean(x) for x in out.get("sentences", []) if x.strip()]
        if sentences and not any(invented(x) for x in sentences):
            break
    sentences = [x for x in sentences if not invented(x)]
    # drop greetings and near-duplicate sentences the model sometimes adds anyway
    kept = []
    for x in sentences:
        if re.match(r"^\w+ (says|said) (hi|hello|hey)\b", x, re.I) or re.fullmatch(r"(hi|hey|hello)[.!]?", x, re.I):
            continue
        if any(difflib.SequenceMatcher(None, x.lower(), k.lower()).ratio() > 0.7 for k in kept):
            continue
        kept.append(x)
    from build_finetune_data import STOP
    keys = [k for k in out.get("key_words", [])
            if k and k.lower() in source and k.lower() not in STOP and k.lower() not in {"hey", "hi", "lol"}]
    return {"sentences": kept or [text], "key_words": keys}


@app.post("/simplify")
def simplify():
    """Rewrite an incoming message using aphasia-friendly communication guidelines."""
    data = request.get_json() or {}
    text = (data.get("text") or "").strip()[:1000]
    if not text:
        return jsonify({"error": "No text"}), 400
    try:
        return jsonify(simplify_text(text, (data.get("sender") or "They").strip()[:40]))
    except Exception as e:
        print("Simplify error:", e)
        return jsonify({"error": "Couldn't reach the local model. Is Ollama running?"}), 503


@app.get("/complete")
def complete_word():
    """Instant personal word completion for the keyword box."""
    meta, _ = load_profile(request.args.get("profile_id", ""))
    if meta is None:
        return jsonify({"words": []})
    vocab = meta.get("vocab") or build_vocab([e["text"] for e in meta["examples"]])
    prefix, prev = request.args.get("prefix", "").lower(), request.args.get("prev", "").lower()
    # names from their world first: "my dog " -> Biscuit, "bis" -> Biscuit
    names = [{"w": e["name"], "personal": True, "entity": e.get("type")} for e in meta.get("ontology", [])
             if (prefix and e["name"].lower().startswith(prefix))
             or (not prefix and prev and prev == (e.get("relation") or "").lower())][:2]
    words = [w for w in complete(vocab, prefix, prev) if w["w"] not in {n["w"].lower() for n in names}]
    return jsonify({"words": (names + words)[:4]})


@app.get("/graph/query")
def graph_query():
    """What does the person's world say about this text? Used for memory cards."""
    meta, _ = load_profile(request.args.get("profile_id", ""))
    if meta is None:
        return jsonify({"facts": [], "nodes": []})
    words = re.findall(r"[A-Za-z']+", request.args.get("q", ""))
    world = [e for e in meta.get("ontology", []) if e["key"] != meta["name"].lower()]
    out = onto.query(meta.get("graph"), world, words)
    by_key = {e["key"]: e for e in meta.get("ontology", [])}
    out["entities"] = [by_key[n] for n in out["nodes"] if n in by_key]
    return jsonify(out)


@app.get("/graph/export.cypher")
def graph_export():
    """Download the graph as Cypher statements, ready to load into Neo4j."""
    meta, _ = load_profile(request.args.get("profile_id", ""))
    if meta is None or not meta.get("graph"):
        return jsonify({"error": "No graph yet"}), 404
    return (onto.to_cypher(meta["graph"], meta["name"]), 200,
            {"Content-Type": "text/plain; charset=utf-8",
             "Content-Disposition": "attachment; filename=my_world.cypher"})


@app.post("/ontology/add")
def ontology_add():
    """Add or update something in the person's world (they or a caregiver can do this)."""
    data = request.get_json() or {}
    meta, vecs = load_profile(data.get("profile_id", ""))
    name = (data.get("name") or "").strip()[:40]
    if meta is None or not name:
        return jsonify({"error": "Missing name"}), 400
    world = [e for e in meta.get("ontology", []) if e["key"] != name.lower()]
    world.insert(0, {"name": name, "key": name.lower(), "type": data.get("type") or "person",
                     "relation": (data.get("relation") or "").strip()[:40],
                     "note": (data.get("note") or "").strip()[:200],
                     "mentions": 0, "related": [], "added_by_hand": True})
    meta["ontology"] = world
    refresh_graph(meta)
    save_profile(meta["id"], meta, vecs)
    return jsonify(public_profile(meta))


@app.post("/ontology/remove")
def ontology_remove():
    """Let the person delete anything from their ontology."""
    data = request.get_json() or {}
    meta, vecs = load_profile(data.get("profile_id", ""))
    if meta is None:
        return jsonify({"error": "not found"}), 404
    meta["ontology"] = [e for e in meta.get("ontology", []) if e["key"] != data.get("key")]
    refresh_graph(meta)
    save_profile(meta["id"], meta, vecs)
    return jsonify(public_profile(meta))


@app.post("/feedback")
def feedback():
    """The chosen suggestion becomes a new example of the user's voice."""
    data = request.get_json() or {}
    pid = data.get("profile_id") or ""
    chosen = (data.get("chosen") or "").strip()
    meta, vecs = load_profile(pid)
    if meta is None or not chosen:
        return jsonify({"ok": False}), 400

    try:
        new_vec = embed([chosen])
    except Exception as e:
        print("Embedding error:", e)
        return jsonify({"ok": False}), 503
    meta["examples"].append({"text": chosen, "source": "chat", "context": data.get("keywords", "")})
    update_vocab(meta.setdefault("vocab", build_vocab([e["text"] for e in meta["examples"]])), chosen)
    if not meta.get("privacy", {}).get("style_only"):
        restyle(meta)  # style keeps adapting (style-only profiles keep their imported analysis)
    save_profile(pid, meta, np.vstack([vecs, new_vec]))

    # keyword -> chosen message pairs, ready for fine-tuning a personal model later
    _, _, train_path = _paths(pid)
    with open(train_path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"keywords": data.get("keywords", ""), "context": data.get("context", ""),
                            "chosen": chosen, "rejected": data.get("rejected", [])},
                           ensure_ascii=False) + "\n")
    return jsonify(public_profile(meta))


if __name__ == "__main__":
    # 5001, not 5000: macOS AirPlay Receiver occupies port 5000
    app.run(debug=True, port=5001)
