"""Unit tests for provider-aware reproducibility planning (PRD §7.3)."""
from app.services.reproducibility import plan, SEED_SUPPORTED


def test_seed_provider_uses_seed():
    p = plan("openai", seed=42, temperature=0.7)
    assert p["guarantee"] == "seed"
    assert p["seed_applied"] == 42
    assert p["effective_temperature"] == 0.7  # seed works even at temp>0


def test_groq_supports_seed():
    assert "groq" in SEED_SUPPORTED
    assert plan("groq", seed=1, temperature=0.0)["guarantee"] == "seed"


def test_anthropic_seed_request_forces_temperature_zero():
    # the core fix: Anthropic has no seed → forcing temp=0, honest guarantee
    p = plan("anthropic", seed=42, temperature=0.7)
    assert p["seed_applied"] is None
    assert p["effective_temperature"] == 0.0
    assert p["guarantee"] == "temperature_0"


def test_anthropic_temp_zero_no_seed():
    p = plan("anthropic", seed=None, temperature=0.0)
    assert p["guarantee"] == "temperature_0"


def test_no_reproducibility_when_temp_positive_no_seed():
    p = plan("anthropic", seed=None, temperature=0.9)
    assert p["guarantee"] == "none"
    assert p["effective_temperature"] == 0.9


def test_huggingface_treated_as_no_seed():
    p = plan("huggingface", seed=7, temperature=0.5)
    assert p["seed_applied"] is None
    assert p["guarantee"] == "temperature_0"
