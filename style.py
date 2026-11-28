"""
Style analysis: turns a person's writing into
  * human-readable trait chips (shown in the UI), and
  * concrete writing rules (given to the model).

Evidence comes from three places, weighted by how much it reflects the
person's real writing:
  own writing (scenario answers, pasted messages)  weight 2
  suggestions they picked in chat                  weight 1
  quiz phrasings they tapped                       weight 1
"""

import re
from collections import Counter

EMOJI = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF❤♥]"
)
WORD = re.compile(r"[A-Za-z']+")
STRETCHED = re.compile(r"\b\w*([a-z])\1{2,}\w*\b", re.I)          # sooo, yesss
NO_APOSTROPHE = re.compile(r"\b(cant|dont|wont|im|ive|didnt|isnt|thats|youre|doesnt|wasnt|ill|id)\b", re.I)
WITH_APOSTROPHE = re.compile(r"\b(can't|don't|won't|i'm|i've|didn't|isn't|that's|you're|doesn't|wasn't|i'll|i'd)\b", re.I)

SHORTHAND = {
    "u", "ur", "rn", "tmrw", "tmr", "lol", "omg", "idk", "btw", "gonna", "wanna", "ya", "yeah",
    "yea", "tho", "thx", "ty", "pls", "plz", "k", "kk", "gn", "ily", "bc", "cuz", "lmao", "haha",
    "hehe", "ugh", "kinda", "sorta", "ngl", "tbh", "omw", "np", "jk", "w/", "nvm", "yep", "nope",
    "sooo", "yay", "aw", "aww", "hbu", "wbu", "def", "prob", "obv", "ok", "okay",
}


def _rate(flags):
    total = sum(w for _, w in flags)
    return sum(w for f, w in flags if f) / total if total else 0.0


def analyze(own, picked=(), quiz=()):
    """own / picked / quiz: lists of message strings."""
    samples = [(t, 2) for t in own if t.strip()] + \
              [(t, 1) for t in picked if t.strip()] + \
              [(t, 1) for t in quiz if t.strip()]
    if not samples:
        return {"traits": [], "rules": [], "stats": {}}

    words = [(len(WORD.findall(t)), w) for t, w in samples]
    avg_words = sum(n * w for n, w in words) / sum(w for _, w in words)

    lower_start = _rate([(t.lstrip()[:1].islower(), w) for t, w in samples])
    ends_period = _rate([(t.rstrip().endswith("."), w) for t, w in samples])
    exclaim = _rate([("!" in t, w) for t, w in samples])
    multi_exclaim = _rate([("!!" in t, w) for t, w in samples])
    emoji_rate = _rate([(bool(EMOJI.search(t)), w) for t, w in samples])
    stretched = _rate([(bool(STRETCHED.search(t)), w) for t, w in samples])

    emojis, short = Counter(), Counter()
    for t, w in samples:
        for e in EMOJI.findall(t):
            emojis[e] += w
        for tok in re.findall(r"[a-z/']+", t.lower()):
            if tok in SHORTHAND:
                short[tok] += w
    no_apos = sum(len(NO_APOSTROPHE.findall(t)) * w for t, w in samples)
    with_apos = sum(len(WITH_APOSTROPHE.findall(t)) * w for t, w in samples)
    drops_apostrophes = no_apos > with_apos and no_apos >= 2

    total_w = sum(w for _, w in samples)
    slang_density = sum(short.values()) / total_w
    casual = slang_density >= 0.3 or lower_start >= 0.5 or emoji_rate >= 0.3
    favorite_emoji = [e for e, _ in emojis.most_common(3)]
    favorite_words = [s for s, c in short.most_common(6) if c >= 2][:5]

    # ---- chips for the UI ----
    traits = ["Casual" if casual else "Polished"]
    traits.append("Short & to the point" if avg_words <= 9 else "Says a bit more")
    if lower_start >= 0.5:
        traits.append("Mostly lowercase")
    if ends_period <= 0.25:
        traits.append("Skips periods")
    elif ends_period >= 0.6:
        traits.append("Full punctuation")
    if emoji_rate >= 0.25:
        traits.append(f"Emoji {''.join(favorite_emoji)}".strip())
    if multi_exclaim >= 0.2:
        traits.append("Excited!!")
    if stretched >= 0.15:
        traits.append("Stretches words (sooo)")
    if drops_apostrophes:
        traits.append("Drops apostrophes")
    if favorite_words:
        traits.append("Says: " + ", ".join(favorite_words[:3]))

    # ---- guidance for the model: tone and word choice only ----
    # Mechanical habits (case, punctuation, shorthand, emoji) are applied afterwards
    # in code by apply_habits(); asking a small model to juggle them makes it drop content.
    if casual:
        rules = ["Relaxed and casual, like texting a close friend.",
                 "Short, but always a complete thought with every detail from the meaning."]
        if favorite_words:
            rules.append("Where it fits naturally, they say things like: " + ", ".join(favorite_words) + ".")
    else:
        rules = ["Polite and clear, with complete sentences.", "No slang or abbreviations."]
    if avg_words > 14:
        rules.append("They tend to write a little more detail.")

    habits = {
        "lowercase": lower_start >= 0.6,
        "no_final_period": ends_period <= 0.25,
        "full_punctuation": ends_period >= 0.6 and lower_start <= 0.2,
        "drop_apostrophes": drops_apostrophes,
        "shorthand": sorted(short),
        "emoji_rate": round(emoji_rate, 2),
        "favorite_emoji": [e for e, _ in emojis.most_common(6)],
        "double_exclaim": multi_exclaim >= 0.2,
    }
    stats = {"avg_words": round(avg_words, 1), "lowercase": round(lower_start, 2),
             "emoji": round(emoji_rate, 2), "samples": len(samples)}
    return {"traits": traits, "rules": rules, "habits": habits, "stats": stats}


# ---------- apply habits deterministically ----------

_SWAPS = [  # (their shorthand, pattern for the full form)
    ("u", r"\byou\b"), ("ur", r"\byour\b"), ("rn", r"\bright now\b"), ("tmrw", r"\btomorrow\b"),
    ("tmr", r"\btomorrow\b"), ("tho", r"\bthough\b"), ("gonna", r"\bgoing to\b"),
    ("wanna", r"\bwant to\b"), ("thx", r"\bthanks\b"), ("pls", r"\bplease\b"),
    ("bc", r"\bbecause\b"), ("cuz", r"\bbecause\b"), ("kinda", r"\bkind of\b"),
    ("idk", r"\bI don'?t know\b"), ("ok", r"\bokay\b"),
]

MOOD_EMOJI = {
    "happy": set("😊🙂😄😁😀😍🥰❤💕💖🎉👏💪😂🤣😆✨🙌👍😎🥳🤗😋🍕🎂🌳☀"),
    "sad": set("😩😢😭😞😔🥺😫😕🤒😷💔😣😖😪🙁☹"),
    "neutral": set("😅🤔🙃😬👀🤷"),
}


def apply_habits(texts, habits, mood="neutral"):
    """Turn fluent sentences into the person's texting habits. Same input -> same output."""
    if not habits:
        return texts
    out = []
    shorthand = set(habits.get("shorthand", []))
    fitting = [e for e in habits.get("favorite_emoji", []) if e in MOOD_EMOJI.get(mood, set())]
    # spread emoji across the options in proportion to how often they use them
    n_emoji = round(habits.get("emoji_rate", 0) * len(texts))
    for i, t in enumerate(texts):
        t = EMOJI.sub("", t).replace("️", "").replace("’", "'").replace("‘", "'").strip()
        for short, pattern in _SWAPS:
            if short in shorthand:
                t = re.sub(pattern, short, t, flags=re.I)
        if habits.get("drop_apostrophes"):
            t = re.sub(r"\b(\w+)['’](t|m|re|ll|ve|d)\b", r"\1\2", t, flags=re.I)
        if habits.get("lowercase"):
            t = re.sub(r"\s*[—–]\s*", ", ", t.lower())  # casual texters don't type em dashes
        if habits.get("no_final_period"):
            # "free. When" -> "free, when" (keep "I" capitalised)
            t = re.sub(r"\.\s+(I\b|\S)", lambda m: ", " + (m.group(1) if m.group(1) == "I" else m.group(1).lower()), t)
            t = t.rstrip(".").strip()
        if habits.get("full_punctuation"):
            t = t[:1].upper() + t[1:]
            if t and t[-1] not in ".!?":
                t += "."
        if habits.get("double_exclaim") and mood == "happy":
            t = re.sub(r"!+$", "!!", t)
        if i < n_emoji and fitting:
            t = f"{t} {fitting[i % len(fitting)]}"
        out.append(re.sub(r"\s{2,}", " ", t).strip())
    return out


# ---------- privacy helpers ----------

_REDACTIONS = [
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"), "[email]"),
    (re.compile(r"https?://\S+|www\.\S+"), "[link]"),
    (re.compile(r"(?<!\w)(?:\+?\d[\s().-]?){7,}\d\b"), "[phone]"),
    (re.compile(r"\b\d{5,}\b"), "[number]"),
    (re.compile(r"\b\d{1,5}\s+\w+(\s\w+)?\s(street|st|avenue|ave|road|rd|blvd|lane|ln|drive|dr)\b", re.I), "[address]"),
]


def redact(text):
    for pattern, label in _REDACTIONS:
        text = pattern.sub(label, text)
    return text
