"""relaxed_match — lenient short-answer QA metric (fixes exact_match brittleness).
Deterministic; credits correct-but-differently-phrased answers, with a guard that
keeps yes/no and single-entity answers strict (no false positives)."""
import pytest

from app.evaluators.registry import RelaxedMatchEvaluator

ev = RelaxedMatchEvaluator()


async def _score(pred, gold):
    s, _, _ = await ev.evaluate(pred, gold, {})
    return s


# ── rescues exact_match's unfair zeros (validated on real benchmark rows) ──────

@pytest.mark.asyncio
async def test_credits_missing_title_prefix():
    assert await _score("Richard Nixon", "President Richard Nixon") == 1.0

@pytest.mark.asyncio
async def test_credits_missing_unit_suffix():
    assert await _score("6.213 km", "6.213 km long") == 1.0

@pytest.mark.asyncio
async def test_credits_missing_middle_name():
    assert await _score("Walter Coy", "Walter Darwin Coy") == 1.0

@pytest.mark.asyncio
async def test_credits_answer_plus_extra_context():
    assert await _score("The answer is New York City", "New York City") == 1.0


# ── still strict where it must be (no false positives) ─────────────────────────

@pytest.mark.asyncio
async def test_exact_still_one():
    assert await _score("Paris", "Paris") == 1.0

@pytest.mark.asyncio
async def test_wrong_answer_is_zero():
    assert await _score("Indogrammodes", "Crambidae") == 0.0

@pytest.mark.asyncio
async def test_yes_no_guard_no_false_positive():
    # gold is 1 token → containment disabled → 'no' inside 'no idea' must NOT pass
    assert await _score("no idea honestly", "no") == 0.0

@pytest.mark.asyncio
async def test_single_token_partial_not_credited():
    # 'York' alone for 'New York City' → single-token pred, guard blocks → 0.0
    assert await _score("York", "New York City") == 0.0

@pytest.mark.asyncio
async def test_negation_drop_not_credited():
    # dropping 'not' inverts meaning — must NOT be credited even though tokens subset
    assert await _score("guilty by reason of insanity",
                        "not guilty by reason of insanity") == 0.0

@pytest.mark.asyncio
async def test_polarity_flip_not_credited():
    assert await _score("with merit", "without merit") == 0.0

@pytest.mark.asyncio
async def test_not_evaluable_without_reference():
    assert await _score("anything", None) is None


# ── registered + trusted (deterministic, can drive decisions) ──────────────────

def test_registered_and_trusted():
    from app.evaluators.registry import _REGISTRY
    from app.services.metric_trust import is_trusted, is_llm_judge
    assert "relaxed_match" in _REGISTRY
    assert is_trusted("relaxed_match") and not is_llm_judge("relaxed_match")
