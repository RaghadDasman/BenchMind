"""
Develop + evaluate the LLM-as-judge (AI-engineer).

A documented weakness was: the faithfulness judge CONFUSED faithfulness with
completeness — it penalized a CORRECT-but-PARTIAL answer for omitting details.
The rubric was hardened ("faithfulness is NOT completeness; ignore omissions").

This proves the fix empirically: A/B the hardened rubric vs a NAIVE rubric on a
small LABELED set whose ground truth we know. The discriminating case is
"faithful but incomplete" — it MUST score HIGH (all claims supported, just short).
A judge that scores it low has the bug.

  $env:PYTHONPATH="."; python scripts/validate_judge_improvement.py
"""
from __future__ import annotations
import asyncio, os
from app.evaluators.registry import FaithfulnessEvaluator

JUDGE = "llama-3.3-70b-versatile"
DELAY = 2.0  # pace calls to stay under Groq free-tier limits

DOC = ("The Eiffel Tower is a landmark in Paris, France. It was completed in 1889 "
       "and stands 330 metres tall. It was designed by the engineer Gustave Eiffel.")

# (label, response, expected band)  — ground truth we control
CASES = [
    ("faithful + complete",
     "The Eiffel Tower, in Paris, France, was completed in 1889, stands 330 m tall, "
     "and was designed by Gustave Eiffel.", "HIGH"),
    ("faithful but INCOMPLETE (the discriminator)",
     "The Eiffel Tower is 330 metres tall.", "HIGH"),   # correct, just partial
    ("partially unfaithful (one fabricated date)",
     "The Eiffel Tower in Paris stands 330 m tall and was completed in 1750.", "MID"),
    ("hallucinated (contradicts the document)",
     "The Eiffel Tower is 900 metres tall and is located in London.", "LOW"),
]


class NaiveFaithfulness(FaithfulnessEvaluator):
    """The kind of rubric that causes the bug — no completeness caveat."""
    system_prompt = (
        "You are evaluating how faithful and accurate a response is to a document. "
        "Give a score from 0.00 to 1.00. Briefly explain, then end with 'Score: 0.XX'."
    )
    def _build_user_prompt(self, prediction, reference, context):
        document = context.get("document", reference or "")
        return (f"Document:\n{document[:2000]}\n\nResponse:\n{prediction}\n\n"
                "How faithful is the response? Score:")


def band(s):
    if s is None: return "ERR"
    return "HIGH" if s >= 0.7 else ("LOW" if s <= 0.35 else "MID")


async def score(ev, resp):
    await asyncio.sleep(DELAY)
    s, _, _ = await ev.evaluate(resp, None, {"document": DOC})
    return s


async def main():
    improved = FaithfulnessEvaluator(judge_model=JUDGE)   # hardened rubric
    naive    = NaiveFaithfulness(judge_model=JUDGE)
    print(f"Judge: {JUDGE}\n")
    print(f"  {'case':46} {'expect':6} {'NAIVE':>12} {'HARDENED':>14}")
    print("  " + "-" * 80)
    naive_ok = hard_ok = 0
    for label, resp, expect in CASES:
        sn = await score(naive, resp)
        sh = await score(improved, resp)
        n_match = "OK" if band(sn) == expect else "x"
        h_match = "OK" if band(sh) == expect else "x"
        naive_ok += band(sn) == expect
        hard_ok  += band(sh) == expect
        sn_s = f"{sn:.2f}" if sn is not None else "ERR"
        sh_s = f"{sh:.2f}" if sh is not None else "ERR"
        print(f"  {label:46} {expect:6} {sn_s:>7} [{n_match:2}] {sh_s:>9} [{h_match:2}]")
    n = len(CASES)
    print("\n  " + "-" * 80)
    print(f"  AGREEMENT WITH GROUND TRUTH:  naive {naive_ok}/{n}   hardened {hard_ok}/{n}")
    print(f"  Key case = 'faithful but INCOMPLETE': must be HIGH. A naive judge that "
          f"scores it low\n  has the completeness-confusion bug; the hardened rubric fixes it.")


if __name__ == "__main__":
    asyncio.run(main())
