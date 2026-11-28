"""
The personal voice model: Qwen 3 4B + a LoRA adapter fine-tuned on the person's
own messages (see build_finetune_data.py). Runs locally with Apple MLX.

Loaded lazily on first use and kept in memory.
"""

import os
import threading

from build_finetune_data import OUT, SYSTEM

BASE = "mlx-community/Qwen3-4B-4bit"
# Best available adapter, chosen on held-out messages (see evaluate_personal.py):
#   v2 (step 1200): same meaning accuracy as v1, 0% keyword echo (v1: 18%), 0% memorised
#   robust v1:      trained with simulated aphasia word errors
#   v1:             first fine-tune
_CANDIDATES = [os.path.join(OUT + "_v2", "ckpt1200"), os.path.join(OUT + "_robust", "adapter"),
               os.path.join(OUT, "adapter")]
ADAPTER = next((p for p in _CANDIDATES if os.path.exists(os.path.join(p, "adapters.safetensors"))), _CANDIDATES[-1])
_lock = threading.Lock()
_model = None


def available():
    return os.path.exists(os.path.join(ADAPTER, "adapters.safetensors"))


def _load():
    global _model
    if _model is None:
        from mlx_lm import load
        _model = load(BASE, adapter_path=ADAPTER)
    return _model


def suggest(keywords, them="", n=3, temp=0.8):
    """Return up to n distinct messages in the person's own voice."""
    from mlx_lm import generate
    from mlx_lm.sample_utils import make_sampler

    with _lock:  # MLX generation is not thread-safe
        model, tok = _load()
        user = (f"Them: {them}\n" if them else "") + f"Keywords: {keywords}"
        msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]
        prompt = tok.apply_chat_template(msgs, add_generation_prompt=True, enable_thinking=False)
        out, tries = [], 0
        while len(out) < n and tries < n + 3:
            tries += 1
            text = generate(model, tok, prompt, max_tokens=60, sampler=make_sampler(temp=temp, top_p=0.9))
            text = text.replace("<think>", "").replace("</think>", "").strip().split("\n")[0].strip()
            if text and text.lower() not in {o.lower() for o in out}:
                out.append(text)
        return out
