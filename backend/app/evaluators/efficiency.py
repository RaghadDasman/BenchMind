"""
Efficiency evaluators — GAP [B]
=================================
Latency and Cost are listed in PRD Section 7.4 as REQUIRED metrics
alongside Faithfulness and Relevance in the comparison table.

They are currently stored in evaluation_results columns but NEVER
produce MetricScore rows — meaning they cannot be aggregated or
compared like other metrics.

These evaluators bridge that gap:
  - LatencyEvaluator  → metric_name = "latency_ms"
  - CostEvaluator     → metric_name = "cost_usd"
  - TokenEfficiency   → metric_name = "token_efficiency"

Normalization: scores are 0.0–1.0 for ranking purposes.
  Latency:  1.0 = <200ms  ·  0.0 = ≥10,000ms
  Cost:     1.0 = <$0.0001  ·  0.0 = ≥$0.10 per call

Register in evaluators/registry.py:
    from app.evaluators.efficiency import LatencyEvaluator, CostEvaluator
    _REGISTRY["latency_ms"]       = LatencyEvaluator
    _REGISTRY["cost_usd"]         = CostEvaluator
    _REGISTRY["token_efficiency"] = TokenEfficiencyEvaluator
"""

from __future__ import annotations
import math
from app.evaluators.registry import BaseEvaluator


class LatencyEvaluator(BaseEvaluator):
    """
    Normalizes response latency to a 0–1 score.
    latency_ms is injected into context by the evaluation pipeline.
    Score = 1.0 means instantaneous; 0.0 means >= CEILING_MS.
    """
    metric_name = "latency_ms"
    CEILING_MS  = 10_000   # 10 seconds = score 0.0

    async def evaluate(self, prediction, reference, context):
        latency = context.get("latency_ms") or context.get("_latency_ms", 0)
        latency = float(latency)
        score   = max(0.0, 1.0 - (latency / self.CEILING_MS))
        score   = round(score, 4)
        reasoning = (
            f"{latency:.0f}ms — "
            + ("fast" if latency < 500 else "acceptable" if latency < 2000 else "slow")
        )
        return score, reasoning, {"latency_ms": latency, "ceiling_ms": self.CEILING_MS}


class CostEvaluator(BaseEvaluator):
    """
    Normalizes per-call cost to a 0–1 score (higher = cheaper).
    cost_usd is injected into context by the evaluation pipeline.
    Score = 1.0 means free / negligible; 0.0 means >= $0.10 per call.
    """
    metric_name  = "cost_usd"
    CEILING_USD  = 0.10    # $0.10 per call = score 0.0

    async def evaluate(self, prediction, reference, context):
        cost  = context.get("cost_usd") or context.get("_cost_usd", 0.0)
        cost  = float(cost)
        score = max(0.0, 1.0 - (cost / self.CEILING_USD))
        score = round(score, 4)
        reasoning = f"${cost:.6f} per call"
        return score, reasoning, {"cost_usd": cost, "ceiling_usd": self.CEILING_USD}


class TokenEfficiencyEvaluator(BaseEvaluator):
    """
    Output tokens / Total tokens — measures how much of the token budget
    was spent on the actual answer vs the prompt.
    Higher is better (model is concise, not re-hashing the prompt).
    """
    metric_name = "token_efficiency"

    async def evaluate(self, prediction, reference, context):
        inp = float(context.get("input_tokens",  context.get("_input_tokens",  0)))
        out = float(context.get("output_tokens", context.get("_output_tokens", 0)))
        total = inp + out
        if total == 0:
            return 0.0, "no token data", {}
        score = round(out / total, 4)
        return score, f"{int(out)}/{int(total)} output/total tokens", {
            "input_tokens":  int(inp),
            "output_tokens": int(out),
            "total_tokens":  int(total),
        }
