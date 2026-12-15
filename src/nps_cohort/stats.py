"""Pure-stdlib statistical primitives for NPS, CSAT, and cohort comparisons."""

from __future__ import annotations

import math

from nps_cohort.models import ConfidenceInterval, ShiftSignificance


def normal_ppf(p: float) -> float:
    """Compute the inverse standard normal CDF using Acklam's rational approximation.

    Accurate to < 1.15e-9 across (0, 1) without third-party dependencies.
    """
    if not 0.0 < p < 1.0:
        raise ValueError(f"Probability p must be strictly between 0 and 1, got {p}")

    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )

    p_low = 0.02425
    p_high = 1.0 - p_low

    if p < p_low:
        q = math.sqrt(-2.0 * math.log(p))
        num = ((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]
        den = (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        return num / den
    if p <= p_high:
        q = p - 0.5
        r = q * q
        num = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q
        den = ((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0
        return num / den

    q = math.sqrt(-2.0 * math.log(1.0 - p))
    num = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5])
    den = (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
    return num / den


def z_critical(confidence: float = 0.95) -> float:
    """Return the two-sided standard normal critical value for a confidence level."""
    if not 0.0 < confidence < 1.0:
        raise ValueError(f"Confidence level must be in (0, 1), got {confidence}")
    return normal_ppf(0.5 + confidence / 2.0)


def two_sided_p_value(z_score: float) -> float:
    """Compute exact two-sided p-value for a standard normal z-score."""
    return math.erfc(abs(z_score) / math.sqrt(2.0))


def wilson_interval(
    successes: int,
    total: int,
    confidence: float = 0.95,
    scale: float = 100.0,
) -> ConfidenceInterval:
    """Compute the exact Wilson score confidence interval for a binomial proportion.

    Unlike Wald intervals, Wilson intervals stay bounded within [0, scale] and
    remain non-degenerate for small sample sizes or 0% / 100% observed rates.
    """
    if total < 0 or successes < 0 or successes > total:
        raise ValueError(f"Invalid counts: successes={successes}, total={total}")
    if total == 0:
        return ConfidenceInterval(lower=0.0, upper=0.0, confidence=confidence)

    z = z_critical(confidence)
    z2 = z * z
    p = successes / total
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    margin = (z / denom) * math.sqrt((p * (1.0 - p) / total) + (z2 / (4.0 * total * total)))

    lower = max(0.0, center - margin) * scale
    upper = min(1.0, center + margin) * scale
    return ConfidenceInterval(lower=lower, upper=upper, confidence=confidence)


def nps_wilson_interval(
    promoters: int,
    passives: int,
    detractors: int,
    confidence: float = 0.95,
) -> ConfidenceInterval:
    """Compute a Wilson-Newcombe trinomial confidence interval for NPS in [-100, +100].

    NPS = 100 * (p_P - p_D) over mutually exclusive multinomial counts (P, 0, D).
    Combining component Wilson score bounds with the multinomial negative covariance
    Cov(p_P, p_D) = -p_P * p_D / n matches the exact asymptotic multinomial variance
    at large n while avoiding zero-width intervals when n is small or p_P/p_D is 0 or 1.
    """
    total = promoters + passives + detractors
    if promoters < 0 or passives < 0 or detractors < 0:
        raise ValueError("NPS category counts must be non-negative")
    if total == 0:
        return ConfidenceInterval(lower=0.0, upper=0.0, confidence=confidence)

    z = z_critical(confidence)
    p_prom = promoters / total
    p_det = detractors / total
    nps_prop = p_prom - p_det

    prom_ci = wilson_interval(promoters, total, confidence=confidence, scale=1.0)
    det_ci = wilson_interval(detractors, total, confidence=confidence, scale=1.0)

    # Multinomial covariance is -p_P * p_D / n, so Var(p_P - p_D) adds +2 * p_P * p_D / n.
    # Scaling the covariance term by 1 / (total + z^2) mirrors Wilson score shrinkage.
    cov_term = 2.0 * (z * z) * (p_prom * p_det) / (total + z * z)

    lower_margin = math.sqrt((p_prom - prom_ci.lower) ** 2 + (det_ci.upper - p_det) ** 2 + cov_term)
    upper_margin = math.sqrt((prom_ci.upper - p_prom) ** 2 + (p_det - det_ci.lower) ** 2 + cov_term)

    lower = max(-1.0, nps_prop - lower_margin) * 100.0
    upper = min(1.0, nps_prop + upper_margin) * 100.0
    return ConfidenceInterval(lower=lower, upper=upper, confidence=confidence)


def nps_sample_variance(promoters: int, passives: int, detractors: int) -> float:
    """Compute Bessel-corrected sample variance of trinomial NPS values in {-1, 0, +1}."""
    total = promoters + passives + detractors
    if total <= 1:
        return 0.0
    p_prom = promoters / total
    p_det = detractors / total
    mean = p_prom - p_det
    second_moment = p_prom + p_det
    pop_var = max(0.0, second_moment - mean * mean)
    return pop_var * (total / (total - 1))


def compare_nps_shift(
    base_promoters: int,
    base_passives: int,
    base_detractors: int,
    curr_promoters: int,
    curr_passives: int,
    curr_detractors: int,
    confidence: float = 0.95,
    alpha: float = 0.05,
) -> ShiftSignificance:
    """Test statistical significance of a period-over-period NPS delta."""
    n1 = base_promoters + base_passives + base_detractors
    n2 = curr_promoters + curr_passives + curr_detractors

    nps1 = 0.0 if n1 == 0 else ((base_promoters - base_detractors) / n1) * 100.0
    nps2 = 0.0 if n2 == 0 else ((curr_promoters - curr_detractors) / n2) * 100.0
    delta = nps2 - nps1

    if n1 <= 1 or n2 <= 1:
        ci = ConfidenceInterval(lower=delta, upper=delta, confidence=confidence)
        return ShiftSignificance(
            baseline=nps1,
            current=nps2,
            delta=delta,
            delta_ci=ci,
            z_score=0.0,
            p_value=1.0,
            significant=False,
            alpha=alpha,
        )

    var1 = nps_sample_variance(base_promoters, base_passives, base_detractors)
    var2 = nps_sample_variance(curr_promoters, curr_passives, curr_detractors)
    se_prop = math.sqrt((var1 / n1) + (var2 / n2))
    se_points = se_prop * 100.0

    z_crit = z_critical(confidence)
    if se_points == 0.0:
        z_score = 0.0 if delta == 0.0 else math.copysign(float("inf"), delta)
        p_val = 1.0 if delta == 0.0 else 0.0
        ci = ConfidenceInterval(lower=delta, upper=delta, confidence=confidence)
    else:
        z_score = delta / se_points
        p_val = two_sided_p_value(z_score)
        margin = z_crit * se_points
        ci = ConfidenceInterval(
            lower=max(-200.0, delta - margin),
            upper=min(200.0, delta + margin),
            confidence=confidence,
        )

    return ShiftSignificance(
        baseline=nps1,
        current=nps2,
        delta=delta,
        delta_ci=ci,
        z_score=0.0 if math.isinf(z_score) else z_score,
        p_value=p_val,
        significant=p_val < alpha,
        alpha=alpha,
    )


def compare_proportion_shift(
    base_successes: int,
    base_total: int,
    curr_successes: int,
    curr_total: int,
    confidence: float = 0.95,
    alpha: float = 0.05,
    scale: float = 100.0,
) -> ShiftSignificance:
    """Two-proportion z-test with pooled p-value and Newcombe-Wilson delta CI."""
    p1 = 0.0 if base_total == 0 else base_successes / base_total
    p2 = 0.0 if curr_total == 0 else curr_successes / curr_total
    delta_prop = p2 - p1

    if base_total == 0 or curr_total == 0:
        delta = delta_prop * scale
        ci = ConfidenceInterval(lower=delta, upper=delta, confidence=confidence)
        return ShiftSignificance(
            baseline=p1 * scale,
            current=p2 * scale,
            delta=delta,
            delta_ci=ci,
            z_score=0.0,
            p_value=1.0,
            significant=False,
            alpha=alpha,
        )

    # Newcombe-Wilson hybrid score CI for independent difference p2 - p1
    ci1 = wilson_interval(base_successes, base_total, confidence=confidence, scale=1.0)
    ci2 = wilson_interval(curr_successes, curr_total, confidence=confidence, scale=1.0)
    lower_margin = math.sqrt((p2 - ci2.lower) ** 2 + (ci1.upper - p1) ** 2)
    upper_margin = math.sqrt((ci2.upper - p2) ** 2 + (p1 - ci1.lower) ** 2)
    delta_ci = ConfidenceInterval(
        lower=max(-1.0, delta_prop - lower_margin) * scale,
        upper=min(1.0, delta_prop + upper_margin) * scale,
        confidence=confidence,
    )

    p_pool = (base_successes + curr_successes) / (base_total + curr_total)
    se_pool = math.sqrt(p_pool * (1.0 - p_pool) * (1.0 / base_total + 1.0 / curr_total))
    if se_pool == 0.0:
        z_score = 0.0
        p_val = 1.0
    else:
        z_score = delta_prop / se_pool
        p_val = two_sided_p_value(z_score)

    return ShiftSignificance(
        baseline=p1 * scale,
        current=p2 * scale,
        delta=delta_prop * scale,
        delta_ci=delta_ci,
        z_score=z_score,
        p_value=p_val,
        significant=p_val < alpha,
        alpha=alpha,
    )
