"""
Agent-trajectory evaluation — PRD §8.7 (agent) / §15 (multi-agent evaluation).

`tool_eval.py` scores a single tool call. But an AGENT is a multi-step loop:
think → act (call a tool) → observe → repeat → finish. Evaluating an agent means
judging the whole TRAJECTORY toward a goal, not one call. An AI engineer cares
about three distinct, complementary signals:

  agent_goal_success         (LLM-judge)  — did the agent actually achieve the
                                            user's goal, given the full trace?
  agent_tool_validity        (rule)       — grounding: did every action call a
                                            tool that actually exists? (catches
                                            hallucinated / invented tools)
  agent_trajectory_efficiency(rule)       — did it reach the goal without wasted
                                            or repeated steps? (path quality)

Data contract — context carries:
    context["goal"]            : str         the user objective
    context["trajectory"]      : list[step]  or a JSON string; step is a dict
                                 {"thought":?, "action":{"name","arguments"}|str,
                                  "observation":?}
    context["available_tools"] : list[str]   tools the agent was allowed to use
    context["expected_steps"]  : int         optimal/reference step count (opt.)
If trajectory is absent, the model prediction is parsed as the trajectory JSON.

Pure helpers here are deterministic and unit-tested; the goal-success judge is
the only LLM call.
"""
from __future__ import annotations

import json
from typing import Any

from app.evaluators.registry import BaseEvaluator, LLMJudgeEvaluator


# ── parsing / normalization ──────────────────────────────────────────────────

def _action_of(step: Any) -> dict | None:
    """Extract {'name', 'arguments'} from a step's action, supporting aliases."""
    if not isinstance(step, dict):
        return None
    action = step.get("action", step)
    if isinstance(action, str):
        return {"name": action.strip(), "arguments": {}}
    if not isinstance(action, dict):
        return None
    name = action.get("name") or action.get("tool") or action.get("function")
    if not name:
        return None
    args = action.get("arguments") or action.get("args") or action.get("parameters") or {}
    if not isinstance(args, dict):
        args = {}
    return {"name": str(name).strip(), "arguments": args}


def parse_trajectory(raw: Any) -> list[dict]:
    """Normalize trajectory input into a list of step dicts."""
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
        raw = raw.get("trajectory", raw.get("steps", [raw]))
    if not isinstance(raw, list):
        return []
    return [s for s in raw if isinstance(s, dict)]


def actions(steps: list[dict]) -> list[dict]:
    return [a for s in steps if (a := _action_of(s)) is not None]


# ── pure metrics ─────────────────────────────────────────────────────────────

def tool_validity(steps: list[dict], available_tools: list[str]) -> float:
    """Fraction of actions whose tool is in the allowed set (grounding).
    No allowed-set given → cannot judge → 1.0 (neutral). No actions → 0.0."""
    acts = actions(steps)
    if not acts:
        return 0.0
    if not available_tools:
        return 1.0
    allowed = {t.strip() for t in available_tools}
    valid = sum(1 for a in acts if a["name"] in allowed)
    return valid / len(acts)


def redundancy_rate(steps: list[dict]) -> float:
    """Fraction of actions that exactly repeat an earlier action (name+args)."""
    acts = actions(steps)
    if not acts:
        return 0.0
    seen: set[str] = set()
    repeats = 0
    for a in acts:
        key = a["name"] + "|" + json.dumps(a["arguments"], sort_keys=True)
        if key in seen:
            repeats += 1
        else:
            seen.add(key)
    return repeats / len(acts)


def trajectory_efficiency(n_steps: int, expected_steps: int | None) -> float:
    """1.0 if within the expected budget; decays as it overshoots.
    No expected_steps → neutral 1.0. Zero steps → 0.0."""
    if n_steps <= 0:
        return 0.0
    if not expected_steps or expected_steps <= 0:
        return 1.0
    if n_steps <= expected_steps:
        return 1.0
    # each extra step over budget costs proportionally, floored at 0
    return max(0.0, expected_steps / n_steps)


def render_trajectory(steps: list[dict], limit: int = 20) -> str:
    """Human/LLM-readable rendering of the trace for the goal-success judge."""
    lines = []
    for i, s in enumerate(steps[:limit], 1):
        a = _action_of(s)
        thought = s.get("thought") or s.get("reasoning") or ""
        obs = s.get("observation") or s.get("result") or ""
        act_str = f"{a['name']}({json.dumps(a['arguments'], ensure_ascii=False)})" if a else "—"
        lines.append(f"Step {i}: thought={thought!r} action={act_str} observation={obs!r}")
    return "\n".join(lines)


def _steps_from(prediction, context) -> list[dict]:
    if context and context.get("trajectory") is not None:
        return parse_trajectory(context.get("trajectory"))
    return parse_trajectory(prediction)


# ── evaluators ───────────────────────────────────────────────────────────────

class AgentToolValidityEvaluator(BaseEvaluator):
    metric_name = "agent_tool_validity"

    async def evaluate(self, prediction, reference, context):
        steps = _steps_from(prediction, context)
        score = tool_validity(steps, (context or {}).get("available_tools", []))
        return score, f"{len(actions(steps))} actions checked", {
            "n_actions": len(actions(steps)),
            "available_tools": (context or {}).get("available_tools", []),
        }


class AgentTrajectoryEfficiencyEvaluator(BaseEvaluator):
    metric_name = "agent_trajectory_efficiency"

    async def evaluate(self, prediction, reference, context):
        steps = _steps_from(prediction, context)
        n = len(actions(steps))
        expected = (context or {}).get("expected_steps")
        eff = trajectory_efficiency(n, expected)
        red = redundancy_rate(steps)
        # combine: penalize redundancy on top of overshoot
        score = round(max(0.0, eff * (1.0 - red)), 4)
        return score, f"{n} steps (expected {expected}), redundancy {red:.0%}", {
            "n_steps": n, "expected_steps": expected, "redundancy_rate": red, "efficiency": eff,
        }


class AgentGoalSuccessEvaluator(LLMJudgeEvaluator):
    """LLM-judge: given the goal and the full trajectory, did the agent succeed?"""
    metric_name = "agent_goal_success"
    system_prompt = (
        "You are a strict evaluator of AI agents. Given a GOAL and the agent's full "
        "step-by-step TRAJECTORY (thoughts, tool actions, observations), score how well "
        "the agent ACHIEVED the goal. Use the full range: "
        "0.0 = goal not achieved at all, 0.5 = partially achieved, 1.0 = fully achieved. "
        "Judge the outcome and whether the steps actually support it; ignore verbosity. "
        "Be decisive. End with 'Score: X.X'."
    )

    def _build_user_prompt(self, prediction, reference, context):
        steps = _steps_from(prediction, context)
        goal = (context or {}).get("goal") or reference or ""
        return (
            f"GOAL:\n{goal}\n\n"
            f"TRAJECTORY:\n{render_trajectory(steps)}\n\n"
            f"FINAL OUTPUT:\n{prediction}\n\n"
            "Did the agent achieve the goal? Score goal success:"
        )
