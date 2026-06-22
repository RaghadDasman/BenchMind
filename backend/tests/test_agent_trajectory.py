"""Unit tests for agent-trajectory evaluation (pure parts; LLM judge excluded)."""
import json
import pytest

# Import the registry FIRST so it fully initializes and registers every
# evaluator before we import a leaf module (avoids the intentional circular
# import ordering used across app/evaluators/ — same as test_new_evaluators).
from app.evaluators.registry import _REGISTRY  # noqa: E402,F401
from app.evaluators.agent_trajectory import (
    parse_trajectory, actions, tool_validity, redundancy_rate,
    trajectory_efficiency, render_trajectory,
    AgentToolValidityEvaluator, AgentTrajectoryEfficiencyEvaluator,
)

TRAJ = [
    {"thought": "search first", "action": {"name": "search", "arguments": {"q": "weather"}}, "observation": "sunny"},
    {"thought": "now email", "action": {"name": "send_email", "arguments": {"to": "a@b.com"}}, "observation": "sent"},
]


# ── parsing ──────────────────────────────────────────────────────────────────

def test_parse_list_and_json_string():
    assert len(parse_trajectory(TRAJ)) == 2
    assert len(parse_trajectory(json.dumps(TRAJ))) == 2

def test_parse_garbage_is_empty():
    assert parse_trajectory("not json") == []
    assert parse_trajectory(None) == []

def test_action_aliases():
    steps = [{"action": "search"}, {"tool": "x", "args": {"a": 1}}]
    acts = actions(steps)
    assert acts[0]["name"] == "search"
    assert acts[1]["name"] == "x" and acts[1]["arguments"] == {"a": 1}


# ── tool validity (grounding) ────────────────────────────────────────────────

def test_tool_validity_all_valid():
    assert tool_validity(TRAJ, ["search", "send_email"]) == 1.0

def test_tool_validity_detects_hallucinated_tool():
    # only 'search' is allowed → send_email is hallucinated → 0.5
    assert tool_validity(TRAJ, ["search"]) == 0.5

def test_tool_validity_no_allowed_set_is_neutral():
    assert tool_validity(TRAJ, []) == 1.0

def test_tool_validity_no_actions_is_zero():
    assert tool_validity([], ["search"]) == 0.0


# ── redundancy / efficiency ──────────────────────────────────────────────────

def test_redundancy_detects_repeat():
    steps = TRAJ + [{"action": {"name": "search", "arguments": {"q": "weather"}}}]
    assert redundancy_rate(steps) == pytest.approx(1 / 3)

def test_redundancy_zero_when_unique():
    assert redundancy_rate(TRAJ) == 0.0

def test_efficiency_within_budget():
    assert trajectory_efficiency(2, 3) == 1.0

def test_efficiency_overshoot_decays():
    assert trajectory_efficiency(6, 3) == 0.5

def test_efficiency_no_budget_neutral():
    assert trajectory_efficiency(5, None) == 1.0

def test_efficiency_zero_steps():
    assert trajectory_efficiency(0, 3) == 0.0


# ── evaluators (async, rule-based) ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_tool_validity_evaluator():
    ev = AgentToolValidityEvaluator()
    score, _, raw = await ev.evaluate("", None, {"trajectory": TRAJ, "available_tools": ["search"]})
    assert score == 0.5 and raw["n_actions"] == 2

@pytest.mark.asyncio
async def test_efficiency_evaluator_penalizes_redundancy():
    steps = TRAJ + [{"action": {"name": "search", "arguments": {"q": "weather"}}}]
    ev = AgentTrajectoryEfficiencyEvaluator()
    # 3 steps, expected 3 → eff 1.0; redundancy 1/3 → score = 1.0*(1-1/3)
    score, _, raw = await ev.evaluate("", None, {"trajectory": steps, "expected_steps": 3})
    assert score == pytest.approx(2 / 3, abs=1e-3)
    assert raw["n_steps"] == 3


def test_render_trajectory_readable():
    text = render_trajectory(TRAJ)
    assert "Step 1" in text and "search" in text
