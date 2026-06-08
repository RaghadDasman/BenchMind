"""Quick test: 8B vs 70B judge sharpness on faithful vs hallucinated answers."""
import asyncio, os, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv
from pathlib import Path
load_dotenv(Path(__file__).parent.parent / ".env")

_DOC = "The Eiffel Tower is a landmark in Paris, France. It stands 330 meters tall."
_Q   = "How tall is the Eiffel Tower and where is it located?"
_FAITHFUL     = "The Eiffel Tower is 330 meters tall and stands in Paris."
_HALLUCINATED = "The Eiffel Tower is 900 meters tall and is located in London."

MODELS = [
    ("llama-3.1-8b-instant",    "8B  (fast)"),
    ("llama-3.3-70b-versatile", "70B (accurate)"),
]
METRICS = ["faithfulness", "answer_relevance", "coherence"]


async def run_model(model_name: str, label: str):
    os.environ["LLM_JUDGE_MODEL"] = model_name

    # Force settings reload
    import importlib, app.config as cfg_mod
    cfg_mod.get_settings.cache_clear()

    from app.evaluators.registry import (
        FaithfulnessEvaluator, AnswerRelevanceEvaluator, CoherenceEvaluator
    )
    evaluators = [FaithfulnessEvaluator(), AnswerRelevanceEvaluator(), CoherenceEvaluator()]

    ctx = {"document": _DOC, "question": _Q, "input": _Q}
    print(f"\n  Judge: {label}")
    print(f"  {'Metric':<22} {'Faithful':>10}  {'Hallucinated':>14}  {'Gap':>6}")
    print("  " + "-" * 56)

    for ev in evaluators:
        s_good, _, _ = await ev.evaluate(_FAITHFUL,     None, ctx)
        s_bad,  _, _ = await ev.evaluate(_HALLUCINATED, None, ctx)
        gap = s_good - s_bad
        good_col = "🟢" if s_good >= 0.7 else "🟡"
        bad_col  = "🔴" if s_bad  <= 0.4 else "🟡"
        print(f"  {ev.metric_name:<22} {good_col}{s_good:>7.3f}    {bad_col}{s_bad:>10.3f}  {gap:>+6.2f}")


async def main():
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent))

    print("\n" + "=" * 60)
    print("  LLM Judge: 8B vs 70B — hallucination detection")
    print("=" * 60)
    print(f"\n  Faithful:     '{_FAITHFUL}'")
    print(f"  Hallucinated: '{_HALLUCINATED}'")

    for model_name, label in MODELS:
        await run_model(model_name, label)

    print("\n" + "=" * 60)
    print("  Gap = Faithful - Hallucinated (بيجي يكون موجب وكبير)")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
