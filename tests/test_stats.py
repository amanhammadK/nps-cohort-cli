"""Unit tests for statistical primitives in nps_cohort.stats."""

from __future__ import annotations

import math

import pytest

from nps_cohort.stats import (
    compare_nps_shift,
    compare_proportion_shift,
    normal_ppf,
    nps_wilson_interval,
    two_sided_p_value,
    wilson_interval,
    z_critical,
)


def test_normal_ppf_known_quantiles() -> None:
    assert normal_ppf(0.5) == pytest.approx(0.0, abs=1e-9)
    assert normal_ppf(0.975) == pytest.approx(1.9599639845, abs=1e-6)
    assert normal_ppf(0.025) == pytest.approx(-1.9599639845, abs=1e-6)
    assert normal_ppf(0.995) == pytest.approx(2.5758293035, abs=1e-6)
    assert normal_ppf(0.005) == pytest.approx(-2.5758293035, abs=1e-6)
    assert z_critical(0.95) == pytest.approx(1.9599639845, abs=1e-6)

    with pytest.raises(ValueError):
        normal_ppf(0.0)
    with pytest.raises(ValueError):
        normal_ppf(1.0)


def test_wilson_interval_small_sample_and_boundaries() -> None:
    # 3/3 = 100%, but Wilson 95% lower bound must reflect small-n uncertainty
    ci_all = wilson_interval(3, 3, confidence=0.95)
    assert ci_all.lower == pytest.approx(43.85, abs=0.05)
    assert ci_all.upper == pytest.approx(100.0, abs=1e-6)

    # 0/10 = 0%, upper bound must stay strictly positive
    ci_zero = wilson_interval(0, 10, confidence=0.95)
    assert ci_zero.lower == pytest.approx(0.0, abs=1e-6)
    assert ci_zero.upper == pytest.approx(27.75, abs=0.05)

    # 50/100 = 50%, symmetric around 50%
    ci_half = wilson_interval(50, 100, confidence=0.95)
    assert ci_half.lower == pytest.approx(40.38, abs=0.05)
    assert ci_half.upper == pytest.approx(59.62, abs=0.05)

    # Empty sample
    ci_empty = wilson_interval(0, 0)
    assert ci_empty.lower == 0.0
    assert ci_empty.upper == 0.0

    with pytest.raises(ValueError):
        wilson_interval(5, 3)


def test_nps_wilson_interval_small_n_and_asymptotic_accuracy() -> None:
    # Small sample all promoters (n=3): must NOT collapse to [100, 100]
    small_prom = nps_wilson_interval(3, 0, 0, confidence=0.95)
    assert small_prom.upper == pytest.approx(100.0, abs=1e-6)
    assert 10.0 < small_prom.lower < 45.0

    # All passives (n=5): symmetric around 0
    all_passive = nps_wilson_interval(0, 5, 0, confidence=0.95)
    assert all_passive.lower == pytest.approx(-all_passive.upper, abs=1e-6)
    assert all_passive.upper > 40.0

    # Large sample matches exact asymptotic multinomial variance:
    # n=1000, p_P=0.5, p_0=0.3, p_D=0.2 -> NPS=+30, Var=(0.5+0.2-0.09)/1000=0.00061
    large = nps_wilson_interval(500, 300, 200, confidence=0.95)
    expected_margin = 1.959964 * math.sqrt(0.61 / 1000.0) * 100.0
    assert large.lower == pytest.approx(30.0 - expected_margin, abs=0.25)
    assert large.upper == pytest.approx(30.0 + expected_margin, abs=0.25)


def test_compare_nps_shift_significance() -> None:
    # Clear regression: NPS +40 (n=200) -> +10 (n=200)
    sig_drop = compare_nps_shift(120, 40, 40, 80, 60, 60, alpha=0.05)
    assert sig_drop.baseline == pytest.approx(40.0)
    assert sig_drop.current == pytest.approx(10.0)
    assert sig_drop.delta == pytest.approx(-30.0)
    assert sig_drop.significant is True
    assert sig_drop.p_value < 0.001
    assert sig_drop.delta_ci.lower < sig_drop.delta < sig_drop.delta_ci.upper

    # Small noisy change: not significant
    noise = compare_nps_shift(25, 15, 10, 24, 15, 11, alpha=0.05)
    assert noise.significant is False
    assert noise.p_value > 0.5

    # Degenerate tiny sample n=1
    tiny = compare_nps_shift(1, 0, 0, 0, 0, 1)
    assert tiny.significant is False
    assert tiny.p_value == 1.0


def test_compare_proportion_shift_significance() -> None:
    # CSAT 85% (170/200) -> 70% (140/200)
    res = compare_proportion_shift(170, 200, 140, 200, alpha=0.05)
    assert res.delta == pytest.approx(-15.0)
    assert res.significant is True
    assert res.p_value == pytest.approx(two_sided_p_value(res.z_score), abs=1e-9)
    assert res.delta_ci.lower < -15.0 < res.delta_ci.upper < 0.0

    # Identical proportions
    same = compare_proportion_shift(40, 50, 40, 50)
    assert same.delta == 0.0
    assert same.p_value == 1.0
    assert same.significant is False
