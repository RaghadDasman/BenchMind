"""
Reproducibility planning — PRD §7.3 (seed / config tracking).

Reproducibility is provider-dependent and an AI engineer should be HONEST about
the guarantee instead of pretending a seed always works:

  * OpenAI / Groq / Ollama (OpenAI-compatible) accept a `seed` → near-deterministic
    decoding even at temperature > 0  → guarantee "seed".
  * Anthropic / HuggingFace have NO seed param. The strongest determinism
    available is greedy decoding (temperature = 0). So when a user requests a seed
    on these providers, we FORCE temperature = 0 and label the guarantee
    "temperature_0" (best-effort, not bitwise-identical).
  * Otherwise (temperature > 0, no seed) there is no reproducibility → "none".

This pure function returns the plan; the LangChain factory applies it and the run
snapshot records it, so anyone reading a run knows exactly how reproducible it is.
"""
from __future__ import annotations

# providers that accept an OpenAI-style `seed` parameter
SEED_SUPPORTED = {"openai", "groq", "ollama", "custom"}


def plan(provider: str, seed: int | None, temperature: float) -> dict:
    """
    Decide the reproducibility settings + guarantee for a model config.

    Returns:
      effective_temperature : float  temperature to actually use
      seed_applied          : int|None  seed to pass (None if unsupported/unset)
      guarantee             : "seed" | "temperature_0" | "none"
      note                  : str   human explanation
    """
    provider = (provider or "").lower()
    supports_seed = provider in SEED_SUPPORTED

    if supports_seed and seed is not None:
        return {
            "effective_temperature": temperature,
            "seed_applied": seed,
            "guarantee": "seed",
            "note": f"{provider} accepts seed={seed}; near-deterministic decoding.",
        }

    if not supports_seed and seed is not None:
        # user asked for reproducibility but provider has no seed → force greedy
        return {
            "effective_temperature": 0.0,
            "seed_applied": None,
            "guarantee": "temperature_0",
            "note": (f"{provider} has no seed param; forcing temperature=0 for "
                     "best-effort determinism (not bitwise-identical)."),
        }

    if temperature == 0:
        return {
            "effective_temperature": 0.0,
            "seed_applied": None,
            "guarantee": "temperature_0",
            "note": "Greedy decoding (temperature=0); best-effort determinism.",
        }

    return {
        "effective_temperature": temperature,
        "seed_applied": seed if supports_seed else None,
        "guarantee": "none",
        "note": f"temperature={temperature} and no seed → results not reproducible.",
    }
