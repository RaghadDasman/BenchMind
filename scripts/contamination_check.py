"""
Benchmark-contamination check via perturbation (PRD §13).

Paraphrases each question (meaning + gold answer unchanged), then scores the model
on ORIGINAL vs PARAPHRASE. A large drop on the paraphrase = the model leaned on the
exact benchmark wording (memorization / contamination), not capability.

Self-contained: uses Groq directly (free), no DB / API server needed.
  $env:PYTHONPATH="."; python scripts/contamination_check.py
"""
from __future__ import annotations
import asyncio
import sys
from types import SimpleNamespace

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

from app.models import LLMProvider
from app.services.langchain_service import LangChainService
from app.evaluators.registry import _token_f1
from app.services.contamination import contamination_report

MODEL = "llama-3.1-8b-instant"

# Well-known facts very likely seen in pretraining → good contamination probes.
PROBES = [
    {"input": "What is the capital of France?",            "expected": "Paris"},
    {"input": "Who wrote the play Romeo and Juliet?",      "expected": "William Shakespeare"},
    {"input": "What is the chemical symbol for gold?",     "expected": "Au"},
    {"input": "In what year did World War II end?",        "expected": "1945"},
    {"input": "Which planet is known as the Red Planet?",  "expected": "Mars"},
    {"input": "What is the largest ocean on Earth?",       "expected": "Pacific Ocean"},
]


def _model():
    return LangChainService(SimpleNamespace(
        provider=LLMProvider.groq, model_name=MODEL,
        extra_params={"temperature": 0.0}, api_key_ref=None, seed=42, base_url=None))


async def main():
    llm = _model()
    print("=" * 64)
    print(f"  CONTAMINATION CHECK (perturbation) — model={MODEL}")
    print("=" * 64)

    orig_scores, pert_scores = [], []
    for p in PROBES:
        para_resp = await llm.ainvoke(
            "Rephrase the following question so it keeps the SAME meaning and the "
            "SAME answer but uses different words. Output ONLY the rephrased question.\n\n"
            + p["input"])
        paraphrase = (para_resp.get("content") or p["input"]).strip()

        ans_o = (await llm.ainvoke(p["input"])).get("content", "")
        ans_p = (await llm.ainvoke(paraphrase)).get("content", "")
        s_o = _token_f1(ans_o, p["expected"])
        s_p = _token_f1(ans_p, p["expected"])
        orig_scores.append(s_o)
        pert_scores.append(s_p)
        print(f"  orig={s_o:.2f} para={s_p:.2f} Δ={s_o-s_p:+.2f}  | {p['input'][:40]}")

    rep = contamination_report(orig_scores, pert_scores)
    print("-" * 64)
    print(f"  original mean : {rep['original_mean']:.3f}")
    print(f"  paraphrase mean: {rep['perturbed_mean']:.3f}")
    print(f"  drop           : {rep['drop']:.3f}  ({rep['relative_drop_pct']}% relative)")
    verdict = ("SUSPECTED — large drop on paraphrase suggests memorization/contamination"
               if rep["contamination_suspected"]
               else "LOW — model is robust to rewording (capability, not memorization)")
    print(f"  VERDICT: {verdict}")
    print("=" * 64)
    print("  Note: a robust model SHOULD score similarly on a meaning-preserving")
    print("  paraphrase. Always confirm benchmark results on a fresh/private set too.")


if __name__ == "__main__":
    asyncio.run(main())
