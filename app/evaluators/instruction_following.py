"""
Instruction-Following evaluator — LLM-as-judge (PRD §8.4).

Scores whether the response obeys ALL instructions and constraints in the
prompt: requested format, length limits, language, required steps/sections,
and any explicit "do NOT" rules. Complements answer_relevance (which only
checks topical relevance, not constraint adherence).

Score: 1.0 = follows every instruction · 0.5 = partial · 0.0 = ignores them.
"""

from __future__ import annotations
from app.evaluators.registry import LLMJudgeEvaluator


class InstructionFollowingEvaluator(LLMJudgeEvaluator):
    metric_name = "instruction_following"
    system_prompt = (
        "You are evaluating whether an AI response follows ALL instructions and "
        "constraints stated in the prompt. Consider: requested output format "
        "(JSON, list, table, etc.), length or word limits, requested language or "
        "tone, required steps or sections, and any explicit 'do NOT' rules. "
        "Judge ONLY instruction adherence, not factual correctness. Output a CONTINUOUS "
        "score from 0.00 to 1.00 to TWO DECIMALS — these are reference ANCHORS, pick any "
        "value in between (e.g. 0.25, 0.6, 0.9): ~1.0 = follows every instruction, "
        "~0.5 = partial, ~0.0 = ignores them. Do NOT round to 0/0.5/1 — if it follows "
        "3 of 4 instructions, say ~0.75. Provide brief reasoning then end with 'Score: 0.XX'.\n\n"
        "Calibration examples (illustrative — unrelated to the item you will score):\n"
        "Instruction: 'Answer in exactly two words.' Response: 'Blue whale' -> Score: 1.0\n"
        "Instruction: 'Answer in exactly two words.' Response: 'It is a blue whale, "
        "the largest animal.' -> Score: 0.1 (ignored the 2-word limit)\n"
        "Instruction: 'Reply as valid JSON with a key \"city\".' Response: "
        "'{\"city\": \"Cairo\"}' -> Score: 1.0\n"
        "Instruction: 'Reply in French, one sentence.' Response: 'Paris is the capital.' "
        "-> Score: 0.3 (one sentence ok, but wrong language)"
    )

    def _build_user_prompt(self, prediction, reference, context):
        instruction = context.get("input", context.get("question", reference or ""))
        return (
            f"Instructions given to the model:\n{instruction}\n\n"
            f"Model response:\n{prediction}\n\n"
            "Score how fully the response follows the instructions:"
        )
