"""
Tool / Agent evaluation — rule-based (PRD §8.7, task_type = tool_usage).

Evaluates function/tool-calling correctness by comparing the EXPECTED tool
calls against the ACTUAL tool calls.

Data contract
-------------
Expected tool calls come from (first found):
    context["expected_tool_calls"]   OR   the row's reference (expected_output) as JSON
Actual tool calls come from (first found):
    context["tool_calls"]            OR   the model prediction parsed as JSON

Each tool call is a dict:
    {"name": "<tool>", "arguments": {<k>: <v>, ...}}
Accepted aliases: name | tool | function ; arguments | args | parameters | input

Metrics
-------
    tool_selection_accuracy → fraction of expected calls whose tool NAME was
                              produced (order-independent, greedy matching).
    tool_argument_match     → over the name-matched calls, fraction of expected
                              argument (key,value) pairs reproduced correctly.

Both are deterministic and free (no LLM call).
"""

from __future__ import annotations
import json
from typing import Any

from app.evaluators.registry import BaseEvaluator


def _coerce_calls(raw: Any) -> list[dict]:
    """Normalize any supported shape into [{'name': str, 'arguments': dict}, ...]."""
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = raw.strip()
        if not raw:
            return []
        try:
            raw = json.loads(raw)
        except (ValueError, TypeError):
            return []
    if isinstance(raw, dict):
        # could be a single call, or {"tool_calls": [...]}
        if "tool_calls" in raw:
            raw = raw["tool_calls"]
        else:
            raw = [raw]
    if not isinstance(raw, list):
        return []

    calls: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or item.get("tool") or item.get("function") or ""
        args = (item.get("arguments") if item.get("arguments") is not None
                else item.get("args") if item.get("args") is not None
                else item.get("parameters") if item.get("parameters") is not None
                else item.get("input"))
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except (ValueError, TypeError):
                args = {"_raw": args}
        if not isinstance(args, dict):
            args = {}
        calls.append({"name": str(name).strip(), "arguments": args})
    return calls


def _expected_calls(reference, context) -> list[dict]:
    if context and context.get("expected_tool_calls") is not None:
        return _coerce_calls(context.get("expected_tool_calls"))
    return _coerce_calls(reference)


def _actual_calls(prediction, context) -> list[dict]:
    if context and context.get("tool_calls") is not None:
        return _coerce_calls(context.get("tool_calls"))
    return _coerce_calls(prediction)


class ToolSelectionAccuracyEvaluator(BaseEvaluator):
    metric_name = "tool_selection_accuracy"

    async def evaluate(self, prediction, reference, context):
        expected = _expected_calls(reference, context)
        actual = _actual_calls(prediction, context)
        if not expected:
            return None, "not evaluable (no expected tool calls)", {}

        actual_names = [c["name"] for c in actual]
        matched = 0
        remaining = list(actual_names)
        for exp in expected:
            if exp["name"] in remaining:
                remaining.remove(exp["name"])
                matched += 1
        score = matched / len(expected)
        return score, f"{matched}/{len(expected)} tools selected", {
            "expected": [c["name"] for c in expected],
            "actual": actual_names,
        }


class ToolArgumentMatchEvaluator(BaseEvaluator):
    metric_name = "tool_argument_match"

    async def evaluate(self, prediction, reference, context):
        expected = _expected_calls(reference, context)
        actual = _actual_calls(prediction, context)
        if not expected:
            return None, "not evaluable (no expected tool calls)", {}

        total_args = 0
        correct_args = 0
        pool = list(actual)
        for exp in expected:
            # find a still-unused actual call with the same tool name
            match = next((c for c in pool if c["name"] == exp["name"]), None)
            if match is not None:
                pool.remove(match)
            exp_args = exp.get("arguments", {}) or {}
            act_args = (match or {}).get("arguments", {}) or {}
            for k, v in exp_args.items():
                total_args += 1
                if k in act_args and str(act_args[k]).strip().lower() == str(v).strip().lower():
                    correct_args += 1

        if total_args == 0:
            # tools expected but none carried arguments → treat as N/A → neutral 1.0 if names matched
            return 1.0, "no arguments to check", {"total_args": 0}
        score = correct_args / total_args
        return score, f"{correct_args}/{total_args} arguments matched", {
            "total_args": total_args, "correct_args": correct_args,
        }
