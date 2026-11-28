"""
Personal ontology: the people, pets, places and groups in someone's life,
extracted from their own messages.

Why it matters for aphasia: names and proper nouns are among the hardest words to
retrieve. If someone types "dog park", the assistant can say "taking Biscuit to the
park"; if they type a garbled name ("bisqit"), it can still find Biscuit.

Pipeline:
  1. distinctive terms - words this person uses far more than general English does
  2. relations         - "my mom", "my dog", "my sister"... and what co-occurs with them
  3. classification    - one local-LLM call labels each candidate (person/pet/place/...)
"""

import difflib
import re
from collections import Counter

from wordfreq import word_frequency

RELATIONS = {
    "mom", "mum", "dad", "sister", "brother", "sis", "bro", "grandma", "grandpa", "aunt", "uncle",
    "cousin", "boyfriend", "bf", "girlfriend", "gf", "husband", "wife", "partner", "roommate",
    "boss", "friend", "bestie", "dog", "cat", "puppy", "son", "daughter", "prof", "professor",
    "therapist", "doctor", "coworker", "team", "class", "school", "work", "office", "apartment",
}
STOP = set("""the and for that this with have just like what your you are was but not all can get
out its it's i'm dont don't cant can't too lol omg haha yeah yes okay really about when how
will would there they them then than been were his her she him our got going gonna wanna know""".split())
TOKEN = re.compile(r"[A-Za-z][A-Za-z'’]+")


def _content(text):
    return [w.lower() for w in TOKEN.findall(text) if w.lower() not in STOP and len(w) > 2]


def _terms(text, phrases=()):
    """Content words in a message, with known multi-word names ("mount royal") kept whole."""
    words = set(_content(text))
    low = " " + " ".join(TOKEN.findall(text.lower())) + " "
    for p in phrases:
        if f" {p} " in low:
            words -= set(p.split())
            words.add(p)
    return words


PET_WORDS = {"dog", "cat", "puppy", "kitten", "pet", "bird", "hamster", "rabbit", "bunny", "fish", "horse"}


def candidates(texts, top=40):
    total, caps, mid_caps, pairs = Counter(), Counter(), Counter(), Counter()
    for t in texts:
        toks = TOKEN.findall(t)
        low = [w.lower() for w in toks]
        for a, b in zip(low, low[1:]):
            if a not in STOP and b not in STOP and len(a) > 2 and len(b) > 2:
                pairs[(a, b)] += 1
        for i, w in enumerate(toks):
            lw = w.lower()
            total[lw] += 1
            if w[0].isupper():
                caps[lw] += 1
                if i > 0:
                    mid_caps[lw] += 1
    n = sum(total.values()) or 1
    min_count = max(2, len(texts) // 2000)
    scored = []
    for w, c in total.items():
        if c < min_count or len(w) < 3 or w in STOP:
            continue
        general = word_frequency(w, "en")
        distinct = (c / n) / (general + 1e-6)
        # Names are rare in general English but repeated by this person. Capitals help
        # when present, but casual texters write everything lowercase, so they're optional.
        looks_named = general < 3e-5 or mid_caps[w] >= max(1, 0.3 * c)
        if w in RELATIONS or (looks_named and distinct > 50):
            scored.append((w, c, distinct))
    # Two-word names ("mount royal", "noa smith"): a pair that accounts for most uses of
    # its rarer word becomes one entity, and its parts stop being separate candidates.
    absorbed = set()
    for (a, b), c in pairs.items():
        if c < min_count:
            continue
        rarer = min(total[a], total[b])
        if c >= 0.6 * rarer and min(word_frequency(a, "en"), word_frequency(b, "en")) < 3e-5:
            scored.append((f"{a} {b}", c, 1e4))
            if total[a] <= c * 1.3:
                absorbed.add(a)
            if total[b] <= c * 1.3:
                absorbed.add(b)
    scored = [x for x in scored if x[0] not in absorbed]
    scored.sort(key=lambda x: -(x[1] * min(x[2], 1e4)))
    best_case = lambda w: " ".join(p.capitalize() for p in w.split()) if all(caps[p] >= total[p] * 0.3 for p in w.split()) else w
    return [{"name": best_case(w), "key": w, "mentions": c} for w, c, _ in scored[:top]]


def cooccurrence(texts, keys, k=5):
    co = {key: Counter() for key in keys}
    phrases = [key for key in keys if " " in key]
    for t in texts:
        words = _terms(t, phrases)
        for key in keys & words:
            co[key].update(words - {key})
    return {key: [w for w, _ in c.most_common(k)] for key, c in co.items()}


def build(texts, classify=None, exclude=()):
    """texts: the person's messages. classify: fn(list[dict]) -> list[dict] with type/relation."""
    cands = [c for c in candidates(texts) if c["key"] not in exclude]   # never the person themselves
    if not cands:
        return []
    related = cooccurrence(texts, {c["key"] for c in cands})
    for c in cands:
        c["related"] = related.get(c["key"], [])
    if classify:
        try:
            cands = classify(cands)
        except Exception as e:  # classification is a bonus; keep raw candidates
            print("ontology classify failed:", e)
    named = {"person", "pet", "place", "organization"}
    for c in cands:
        if (c.get("relation") or "").lower() in PET_WORDS:
            c["type"] = "pet"                     # "relation: dog" is a pet, whatever the label said
        if c.get("type") in named and c["name"].islower():
            c["name"] = " ".join(p.capitalize() for p in c["name"].split())   # "mount royal" -> "Mount Royal"
    return [c for c in cands if c.get("type", "other") != "other"][:25]


def relevant(ontology, words, limit=3):
    """Entities that match typed words: by relation, by name (even misspelled), or by context."""
    words = [w.lower() for w in words if len(w) > 1]
    hits = []
    for e in ontology:
        name, rel = e["name"].lower(), (e.get("relation") or "").lower()
        score = 0
        for w in words:
            if w == name or w == rel:
                score += 3
            elif (len(w) >= 4 and w[0] == name[0] and abs(len(w) - len(name)) <= 2
                  and difflib.SequenceMatcher(None, w, name).ratio() >= (0.75 if len(name) <= 5 else 0.8)):
                score += 2          # garbled name, e.g. "bisqit" -> Biscuit (not "later" -> Leora)
            elif " " in name and len(w) >= 4 and w in name.split():
                score += 2          # part of a two-word name: "royal" -> Mount Royal
            elif w in e.get("related", []):
                score += 1
        if score:
            hits.append((score, e))
    hits.sort(key=lambda x: -x[0])
    return [e for _, e in hits[:limit]]


def describe(e):
    bits = [b for b in (e.get("relation") or e.get("type"), e.get("note")) if b]
    return f"{e['name']} ({'; '.join(bits)})" if bits else e["name"]


# ---------------- graph: typed connections with evidence ----------------
#
# Nodes: "me", the entities above, and small topic nodes (words often mentioned with them).
# Edges carry a label and a weight = how many of the person's messages support them.
# Only counts are stored, never messages, so this also works in "forget my messages" mode.

def _mentions(texts, keys):
    """For each message, which keys it mentions."""
    phrases = [k for k in keys if " " in k]
    for t in texts:
        words = _terms(t, phrases)
        hit = keys & words
        if hit:
            yield hit, words


def _is_topic(w):
    """A real thing worth a node (sushi, exam, library), not filler (tmrw, over, tonight)."""
    from style import SHORTHAND
    return (len(w) > 3 and " " not in w and w not in RELATIONS and w not in SHORTHAND
            and w not in STOP and word_frequency(w, "en") < 1e-4)


def build_graph(texts, entities, me="me", min_edge=2, topics_per_entity=2):
    keys = {e["key"] for e in entities}
    pair, topic = Counter(), Counter()
    for hit, words in _mentions(texts, keys):
        hit = sorted(hit)
        for i, a in enumerate(hit):
            for b in hit[i + 1:]:
                pair[(a, b)] += 1
            for w in words - keys:
                if _is_topic(w):
                    topic[(a, w)] += 1

    nodes = [{"id": "me", "label": me, "type": "me"}]
    nodes += [{"id": e["key"], "label": e["name"], "type": e.get("type", "person"),
               "mentions": e.get("mentions", 0), "relation": e.get("relation", ""), "note": e.get("note", "")}
              for e in entities]
    edges = [{"source": "me", "target": e["key"], "label": e.get("relation") or e.get("type", ""),
              "weight": e.get("mentions", 0)} for e in entities]
    edges += [{"source": a, "target": b, "label": "mentioned together", "weight": n}
              for (a, b), n in pair.items() if n >= min_edge]
    topic_nodes = {}
    for key in keys:
        best = sorted(((w, n) for (k, w), n in topic.items() if k == key and n >= min_edge), key=lambda x: -x[1])
        for w, n in best[:topics_per_entity]:
            topic_nodes[w] = topic_nodes.get(w, 0) + n
            edges.append({"source": key, "target": f"t:{w}", "label": "often with", "weight": n})
    nodes += [{"id": f"t:{w}", "label": w, "type": "topic", "mentions": n} for w, n in topic_nodes.items()]
    return {"nodes": nodes, "edges": edges}


def query(graph, ontology, words, limit=3):
    """Find what the conversation is about in the graph and return short facts for the AI."""
    if not graph:
        return {"facts": [], "nodes": []}
    matched = {e["key"] for e in relevant(ontology, words, limit)}
    lowered = {w.lower().strip("?!.,") for w in words}
    matched |= {n["id"] for n in graph["nodes"] if n["type"] == "topic" and n["label"] in lowered}
    by_id = {n["id"]: n for n in graph["nodes"]}
    facts, touched = [], set(matched)
    for nid in matched:
        node = by_id.get(nid)
        if not node or node["type"] == "me":
            continue
        links = sorted((e for e in graph["edges"] if nid in (e["source"], e["target"]) and e["source"] != "me"),
                       key=lambda e: -e["weight"])[:4]
        others = []
        for e in links:
            other = by_id.get(e["target"] if e["source"] == nid else e["source"])
            if other and other["type"] != "me":
                others.append(f"{other['label']} ({e['weight']})")
                touched.add(other["id"])
        who = node.get("relation") or node["type"]
        text = f"{node['label']}: {who}" if node["type"] != "topic" else f"{node['label']}"
        if node.get("note"):
            text += f"; {node['note']}"
        if others:
            text += f"; often mentioned with {', '.join(others)}"
        facts.append(text)
    return {"facts": facts[:limit + 2], "nodes": sorted(touched)}


def to_cypher(graph, owner="Me"):
    """Export the graph as Cypher statements for Neo4j."""
    esc = lambda s: str(s).replace("\\", "\\\\").replace("'", "\\'")
    label = {"me": "Me", "person": "Person", "pet": "Pet", "place": "Place",
             "organization": "Organization", "activity": "Activity", "topic": "Topic"}
    lines = [f"// Personal ontology exported from Aphasia Chat for {esc(owner)}"]
    for n in graph["nodes"]:
        name = owner if n["type"] == "me" else n["label"]
        lines.append(f"MERGE (:{label.get(n['type'], 'Thing')} {{id: '{esc(n['id'])}', name: '{esc(name)}'}});")
    for e in graph["edges"]:
        rel = re.sub(r"[^A-Z_]", "", e["label"].upper().replace(" ", "_")) or "RELATED_TO"
        lines.append(f"MATCH (a {{id: '{esc(e['source'])}'}}), (b {{id: '{esc(e['target'])}'}}) "
                     f"MERGE (a)-[:{rel} {{evidence: {e['weight']}}}]->(b);")
    return "\n".join(lines) + "\n"
