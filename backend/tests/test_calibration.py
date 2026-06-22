"""
Unit tests for the judge-calibration statistics (app/services/calibration.py).

These are pure-math functions, so the tests use known inputs with hand-checked
expected outputs — no LLM, no DB.
"""
import math

from app.services.calibration import (
    pearson, spearman, mae, bin_score, cohen_kappa, interpret_kappa,
    agreement_rate, confusion_matrix, calibrate,
    bootstrap_ci, fit_isotonic, apply_isotonic,
)


# ── correlation / error ──────────────────────────────────────────────────────

def test_pearson_perfect_positive():
    assert math.isclose(pearson([0.0, 0.5, 1.0], [0.0, 0.5, 1.0]), 1.0, abs_tol=1e-9)

def test_pearson_perfect_negative():
    assert math.isclose(pearson([0.0, 0.5, 1.0], [1.0, 0.5, 0.0]), -1.0, abs_tol=1e-9)

def test_pearson_zero_variance_is_none():
    # judge is constant (the mock-judge case) → correlation undefined
    assert pearson([0.0, 0.5, 1.0], [0.5, 0.5, 0.5]) is None

def test_pearson_too_few_points():
    assert pearson([0.5], [0.5]) is None

def test_spearman_monotonic_not_linear():
    # perfectly rank-correlated but not linear → spearman 1.0
    assert math.isclose(spearman([1, 2, 3, 4], [1, 4, 9, 16]), 1.0, abs_tol=1e-9)

def test_mae_basic():
    assert math.isclose(mae([1.0, 0.0], [0.5, 0.5]), 0.5, abs_tol=1e-9)

def test_mae_zero():
    assert mae([0.2, 0.8], [0.2, 0.8]) == 0.0


# ── binning ──────────────────────────────────────────────────────────────────

def test_bin_score_boundaries():
    assert bin_score(0.0) == "low"
    assert bin_score(0.33) == "low"
    assert bin_score(0.34) == "medium"
    assert bin_score(0.66) == "medium"
    assert bin_score(0.67) == "high"
    assert bin_score(1.0) == "high"


# ── kappa ────────────────────────────────────────────────────────────────────

def test_kappa_perfect_agreement():
    h = ["low", "high", "medium", "high"]
    assert math.isclose(cohen_kappa(h, h), 1.0, abs_tol=1e-9)

def test_kappa_worse_than_chance_is_negative():
    h = ["low", "low", "high", "high"]
    j = ["high", "high", "low", "low"]
    k = cohen_kappa(h, j)
    assert k is not None and k < 0

def test_kappa_constant_judge_is_none_or_zero():
    # judge always says "medium" → no chance-corrected signal
    h = ["low", "medium", "high"]
    j = ["medium", "medium", "medium"]
    k = cohen_kappa(h, j)
    assert k is None or math.isclose(k, 0.0, abs_tol=1e-9)

def test_interpret_kappa_scale():
    assert interpret_kappa(None) == "undefined"
    assert "poor" in interpret_kappa(-0.1)
    assert interpret_kappa(0.1) == "slight"
    assert interpret_kappa(0.3) == "fair"
    assert interpret_kappa(0.5) == "moderate"
    assert interpret_kappa(0.7) == "substantial"
    assert interpret_kappa(0.9) == "almost perfect"


# ── agreement / confusion ────────────────────────────────────────────────────

def test_agreement_rate_tolerance():
    # diffs: 0.1, 0.3 ; tol 0.2 → only first within tolerance → 0.5
    assert math.isclose(agreement_rate([0.5, 0.5], [0.6, 0.8], tolerance=0.2), 0.5)

def test_confusion_matrix_counts():
    cm = confusion_matrix(["low", "low", "high"], ["low", "high", "high"])
    assert cm["low"]["low"] == 1
    assert cm["low"]["high"] == 1
    assert cm["high"]["high"] == 1


# ── top-level report ─────────────────────────────────────────────────────────

def test_calibrate_perfect_judge():
    human = [0.0, 0.5, 1.0, 0.9, 0.1]
    rep = calibrate(human, list(human))
    assert rep["n"] == 5
    assert math.isclose(rep["pearson"], 1.0, abs_tol=1e-9)
    assert rep["mae"] == 0.0
    assert math.isclose(rep["cohen_kappa"], 1.0, abs_tol=1e-9)
    assert rep["agreement_rate"] == 1.0

def test_calibrate_mock_judge_is_poor():
    # mock judge: constant 0.5 vs varied human labels
    human = [0.0, 0.2, 0.8, 1.0]
    judge = [0.5, 0.5, 0.5, 0.5]
    rep = calibrate(human, judge)
    assert rep["pearson"] is None            # no variance in judge
    assert rep["cohen_kappa"] is None or rep["cohen_kappa"] <= 0.0
    assert rep["mae"] > 0.3                   # clearly off

def test_calibrate_length_mismatch_raises():
    import pytest
    with pytest.raises(ValueError):
        calibrate([0.1, 0.2], [0.1])


# ── bootstrap CI ─────────────────────────────────────────────────────────────

def test_bootstrap_is_deterministic_with_seed():
    h = [0.0, 0.3, 0.5, 0.8, 1.0]
    j = [0.1, 0.2, 0.6, 0.7, 0.9]
    a = bootstrap_ci(h, j, "pearson", n_resamples=500, seed=42)
    b = bootstrap_ci(h, j, "pearson", n_resamples=500, seed=42)
    assert a == b  # reproducible

def test_bootstrap_ci_brackets_point():
    h = [0.0, 0.3, 0.5, 0.8, 1.0]
    j = [0.1, 0.2, 0.6, 0.7, 0.9]
    ci = bootstrap_ci(h, j, "pearson", n_resamples=1000, seed=0)
    assert ci["lo"] <= ci["median"] <= ci["hi"]

def test_bootstrap_unknown_stat_raises():
    import pytest
    with pytest.raises(ValueError):
        bootstrap_ci([0.1], [0.2], "nonsense")


# ── isotonic recalibration ───────────────────────────────────────────────────

def test_isotonic_is_monotonic():
    # noisy but increasing relationship
    judge = [0.1, 0.2, 0.3, 0.4, 0.5]
    human = [0.0, 0.3, 0.2, 0.9, 1.0]   # one violation (0.2 after 0.3)
    model = fit_isotonic(judge, human)
    fitted = [v for _, v in model]
    assert all(fitted[i] <= fitted[i + 1] + 1e-9 for i in range(len(fitted) - 1))

def test_isotonic_fixes_leniency_floor():
    # judge never goes below 0.5 (leniency floor) but ranks correctly;
    # the map should pull low judge scores down toward the human labels.
    judge = [0.5, 0.5, 0.8, 1.0]
    human = [0.0, 0.0, 0.5, 1.0]
    model = fit_isotonic(judge, human)
    assert apply_isotonic(model, 0.5) < 0.5      # leniency corrected downward

def test_apply_isotonic_clamps_ends():
    model = fit_isotonic([0.2, 0.8], [0.1, 0.9])
    assert apply_isotonic(model, 0.0) == 0.1     # below range -> first value
    assert apply_isotonic(model, 1.0) == 0.9     # above range -> last value

def test_isotonic_empty_model_is_identity():
    assert apply_isotonic([], 0.42) == 0.42
