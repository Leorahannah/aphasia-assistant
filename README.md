# Aphasia Assistant

**A private, on-device assistant that turns a few typed or spoken words from someone with aphasia into full messages in their own voice.**

> **Status:** working prototype. The core conversation flow, simplification, word completion and personal graph are tested end to end on fictional data; results below are on held-out personal messages. It has not yet been evaluated with people living with aphasia. That's the next step.

Aphasia (most often after a stroke) makes it hard to produce language: a person knows what they mean but may only get out fragments like *"sick weekend dog"*, and names are often the hardest words of all. Generic AI can finish sentences, but it doesn't sound like *you*, and it sends private messages to the cloud.

This project fine-tunes an open language model on a person's own writing, builds a map of the people and places in their life, and runs everything locally.

Developed as part of ongoing research into accessible computing and augmentative communication.

---

## What it does

| | |
|---|---|
| **Keywords → your voice** | Type or say 2–3 words; get three full messages written the way *you* text. You tap the one you mean, so the person stays in control. |
| **Personal word completion** | A suggestion bar ranks *your* vocabulary first and predicts the next word you usually use. Word-finding is the core difficulty in aphasia. |
| **Your world (ontology)** | A graph of the people, pets, places and topics in your life, learned from your writing, with evidence-weighted connections. Queried during conversations to fill in names, repair garbled ones (*"bisqit" → Biscuit*) and show memory cards. Editable; exports to Neo4j (Cypher). |
| **Simplify incoming messages** | Rewrites a friend's message using aphasia-friendly guidelines: short sentences, key words highlighted, read aloud. |
| **Voice input** | Local Whisper speech-to-text, hinted with the names in your world. |
| **Accessible by design** | Atkinson Hyperlegible font (designed for low vision), WCAG-checked contrast (body text AAA), larger-text mode, visible focus, large targets. |

## How it works

```mermaid
flowchart LR
    A[Your writing<br/>texts · WhatsApp · email] --> B[Clean & redact<br/>phones, emails, links, addresses]
    B --> C[Keyword dropout<br/>sentence → 2-3 keywords]
    C --> D[Fine-tune Qwen 3 4B<br/>LoRA on Apple MLX]
    B --> E[Style analysis<br/>case, punctuation, slang, emoji]
    B --> F[Ontology graph<br/>people · pets · places · topics]
    D --> G[Suggestions in your voice]
    E --> G
    F --> G
    G --> H[You pick one]
    H -->|feedback| E
```

1. **Data pipeline.** Imports your own writing, removes personal details, and turns each sentence into a self-supervised training example: strip it to a few keywords (mimicking telegraphic aphasic speech), train the model to rebuild the original. No manual labelling.
2. **Personal model.** Qwen 3 4B fine-tuned with **LoRA** (a 29 MB adapter) using Apple MLX, on the laptop. Style lives in the weights, so prompts are tiny and generation is fast.
3. **Aphasia-aware training.** Some training keywords get simulated **paraphasias**, the word errors common in aphasia: semantic substitutions (*mom → dad*, found via embeddings) and phonemic slips (*dinner → dinnr*).
4. **Ontology / graph retrieval.** Distinctive names are found statistically, labelled by a local LLM, and linked by co-occurrence (edges store evidence counts, never messages). The graph is queried with both the user's keywords and the friend's last message.
5. **Two generation engines.** *Personal* (fine-tuned 4B, ~2 s) or *General* (Qwen 3 8B via Ollama): it first writes out the intended meaning, then the user's mechanical habits (lowercase, "u", emoji…) are applied deterministically in code, which is more reliable than asking a small model to juggle style rules.

## Results

Scored on **held-out messages** (never seen in training). For each, every system gets the same keywords and produces 3 suggestions, compared with what was actually written. *Meaning* = embedding similarity to the real message (closest of 3); *Sounds like you* = matches the real message's habits (case, punctuation, emoji, contractions, length).

| System | Meaning | Sounds like you | Time for 3 suggestions |
|---|---|---|---|
| Plain Qwen 3 4B | 0.76 | 79% | 6.5 s |
| Qwen 3 8B + style prompt + retrieval | 0.82 | 90% | 6.6 s |
| **Fine-tuned Qwen 3 4B (LoRA)** | **0.85** | **95%** | **2.1 s** |

The fine-tuned model is half the size, more accurate and about 3× faster: personalisation moved from a long prompt into the weights.

**v2: fixing keyword echo.** v1 often just repeated the keywords back (*"Everything cute"*): short texts in the training data taught it that echoing was sometimes the right answer. v2 trains on 8,000 sentences with two keyword subsets each, and only on targets at least two words longer than their keywords. On held-out messages longer than their keywords:

| Model | Meaning | Sounds like you | Echoes the keywords | Near-copies of training texts |
|---|---|---|---|---|
| Personal v1 | 0.82 | 95% | 18% | 1% |
| **Personal v2** (active) | 0.81 | **97%** | **0%** | **0%** |

Same accuracy, no echo, no memorisation. Training was stopped early when validation loss began rising; the checkpoint was then chosen by the held-out test, not the training signal.

**What real use revealed.** These scores measure *rebuilding one of my sentences*, but in a live chat the fine-tuned model never sees the other person's message, so replies like "yes when" to *"lunch at Shake Shack?"* came out unrelated to the question. The evaluation was measuring the wrong task. The app therefore defaults to the **conversation-aware** engine (Qwen 3 8B works out the meaning from the conversation, then the user's measured habits are applied in code: *"Yes, Im free, when would u like to meet?"*), and the fine-tuned model is marked experimental. Next: v3 trained on *replies*. Each of my sentences gets a synthetic preceding message from the other person, and the evaluation scores replies in context.

**With simulated aphasic word errors in the keywords**, all systems drop to ~0.77–0.78; training with simulated errors gave only a small gain. This is the main open problem.

*Limitations:* small test set (60 messages), and embedding similarity is a proxy for meaning. Not yet evaluated with people who have aphasia.

## Privacy

- Every model runs **locally** (Ollama + MLX). No text is sent to any AI provider.
- Personal details are redacted before anything is stored.
- "Learn my style, then forget the messages" mode keeps only aggregate patterns.
- Profiles, imported messages, training data and trained adapters live in `profiles/`, which is git-ignored.

## Setup (macOS, Apple Silicon)

```bash
# 1. Local models (Ollama: https://ollama.com)
ollama pull qwen3:8b
ollama pull nomic-embed-text

# 2. Backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python rag_backend_server.py          # http://127.0.0.1:5001

# 3. Frontend
cd leora-aphasia-chat && npm install && npm start   # http://localhost:3000
```

### Train a personal model on your own writing

```bash
.venv/bin/python export_my_messages.py imessage                 # or: whatsapp chat.txt --me "Your Name"
.venv/bin/python build_finetune_data.py profiles/my_messages.txt  # self-supervised dataset + held-out split
.venv/bin/python -m mlx_lm lora --model mlx-community/Qwen3-4B-4bit --train \
    --data profiles/finetune --adapter-path profiles/finetune/adapter --iters 200 --mask-prompt
.venv/bin/python evaluate_personal.py --n 60                    # compare against baselines
```

## Project structure

```
aphasia-assistant/
├── rag_backend_server.py     # Flask API: profiles, generation, graph, simplify, voice
├── voice_model.py            # fine-tuned personal model (MLX + LoRA)
├── style.py                  # style analysis + deterministic habit application, redaction
├── ontology.py               # entity extraction, graph building, graph queries, Cypher export
├── completion.py             # personal word completion
├── paraphasia.py             # simulated aphasic word errors (augmentation + harder test set)
├── sources.py                # importers: text, WhatsApp, email, JSONL, CSV
├── build_finetune_data.py    # v1 dataset (keywords → sentence, held-out split)
├── build_finetune_v2.py      # v2 dataset (multiple keyword subsets per sentence)
├── evaluate_personal.py      # held-out evaluation, incl. memorisation check
├── evaluate_models.py        # base-model comparison on fictional personas
├── export_my_messages.py     # export only your own sent messages (iMessage / WhatsApp)
├── precompute_leora_embeddings.py  # legacy v1 (OpenAI), unused
└── leora-aphasia-chat/       # React app: onboarding, home, two-phone chat, world graph
```

## Next steps

- Evaluate with people living with aphasia and speech-language pathologists.
- Error patterns drawn from clinical paraphasia data instead of simulation.
- Per-user adapters trained automatically as feedback accumulates.
- A system keyboard (iOS/Android) so it works inside any messaging app.

## Created by

Leora Klee
Computer Science @ McGill University
With support from Professor Karyn Moffatt and McGill's Accessible Computing Technologies Research Group
