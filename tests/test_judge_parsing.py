"""
Regression tests for measurement-validity fixes (AI-engineering review 2026-06-15):
  - judge score extraction must not grab unrelated trailing numbers
  - classification label match must not fire on negated mentions
"""
# registry first to avoid the leaf-module circular-import ordering
from app.evaluators.registry import _extract_score  # noqa: E402
from app.evaluators.classification import label_matches


# ── judge score extraction ───────────────────────────────────────────────────

def test_score_label_is_preferred_over_trailing_number():
    # "out of 1.0" used to make the extractor return 1.0
    assert _extract_score("The answer is good. Score: 0.9 out of 1.0") == 0.9

def test_score_after_count_reference():
    assert _extract_score("Only 1 claim was unsupported. Score: 0.3") == 0.3

def test_score_after_step_reference():
    assert _extract_score("Fails step 1 and step 2. Score: 0.0") == 0.0

def test_plain_score_label():
    assert _extract_score("Score: 0.7") == 0.7

def test_unparseable_returns_none():
    # no number → None (caller must treat as parse failure, NOT 0.5)
    assert _extract_score("The model did great, no numeric score given.") is None

def test_empty_returns_none():
    assert _extract_score("") is None


# ── classification negation guard ────────────────────────────────────────────

def test_exact_label_matches():
    assert label_matches("positive", "positive") is True

def test_label_inside_sentence_matches():
    assert label_matches("The sentiment is: positive", "positive") is True

def test_negated_label_does_not_match():
    assert label_matches("this is not positive", "positive") is False
    assert label_matches("the review is no good", "good") is False

def test_wrong_label_no_match():
    assert label_matches("negative", "positive") is False
