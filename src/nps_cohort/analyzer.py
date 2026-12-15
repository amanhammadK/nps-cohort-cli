"""Core NPS/CSAT cohort analysis, Kitagawa driver attribution, and keyword lift."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from datetime import datetime

from nps_cohort.models import (
    AnalysisReport,
    AttributionItem,
    KeywordLift,
    KeywordReport,
    MetricSummary,
    PeriodComparison,
    SegmentMetrics,
    SurveyRecord,
    TrendPoint,
)
from nps_cohort.stats import (
    compare_nps_shift,
    compare_proportion_shift,
    nps_wilson_interval,
    wilson_interval,
)

TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

STOPWORDS: frozenset[str] = frozenset(
    {
        "about",
        "after",
        "again",
        "also",
        "and",
        "any",
        "are",
        "because",
        "been",
        "before",
        "being",
        "both",
        "but",
        "can",
        "could",
        "did",
        "does",
        "doing",
        "done",
        "for",
        "from",
        "get",
        "getting",
        "got",
        "had",
        "has",
        "have",
        "having",
        "her",
        "here",
        "hers",
        "him",
        "his",
        "how",
        "into",
        "its",
        "just",
        "like",
        "make",
        "many",
        "more",
        "most",
        "much",
        "need",
        "not",
        "now",
        "off",
        "one",
        "only",
        "other",
        "our",
        "ours",
        "out",
        "over",
        "really",
        "same",
        "she",
        "should",
        "some",
        "still",
        "such",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "too",
        "under",
        "until",
        "very",
        "was",
        "way",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "yours",
    }
)


def classify_nps(score: float, scale: str = "nps") -> str:
    """Classify a numeric score as promoter, passive, or detractor.

    - Standard 0-10 NPS scale: 9-10 promoter, 7-8 passive, 0-6 detractor.
    - 1-5 CSAT scale mapping: 5 promoter, 4 passive, 1-3 detractor.
    """
    if scale == "csat5":
        if score >= 5.0:
            return "promoter"
        if score >= 4.0:
            return "passive"
        return "detractor"

    if score >= 9.0:
        return "promoter"
    if score >= 7.0:
        return "passive"
    return "detractor"


def summarize_records(
    records: Sequence[SurveyRecord],
    *,
    scale: str = "nps",
    csat_threshold: float = 8.0,
    confidence: float = 0.95,
    min_sample: int = 30,
) -> MetricSummary:
    """Compute exact NPS, CSAT %, and Wilson confidence intervals for a cohort."""
    total = len(records)
    if total == 0:
        empty_ci = wilson_interval(0, 0, confidence=confidence)
        return MetricSummary(
            count=0,
            promoters=0,
            passives=0,
            detractors=0,
            promoter_pct=0.0,
            passive_pct=0.0,
            detractor_pct=0.0,
            nps=0.0,
            nps_ci=empty_ci,
            promoter_ci=empty_ci,
            detractor_ci=empty_ci,
            csat_satisfied=0,
            csat_total=0,
            csat_pct=0.0,
            csat_ci=empty_ci,
            mean_score=0.0,
            low_sample=True,
        )

    promoters = 0
    passives = 0
    detractors = 0
    csat_satisfied = 0
    csat_total = 0
    score_sum = 0.0

    has_dedicated_csat = any(r.csat_score is not None for r in records)

    for rec in records:
        score_sum += rec.score
        bucket = classify_nps(rec.score, scale=scale)
        if bucket == "promoter":
            promoters += 1
        elif bucket == "passive":
            passives += 1
        else:
            detractors += 1

        if has_dedicated_csat:
            if rec.csat_score is not None:
                csat_total += 1
                if rec.csat_score >= csat_threshold:
                    csat_satisfied += 1
        else:
            csat_total += 1
            if rec.score >= csat_threshold:
                csat_satisfied += 1

    promoter_pct = (promoters / total) * 100.0
    passive_pct = (passives / total) * 100.0
    detractor_pct = (detractors / total) * 100.0
    nps = promoter_pct - detractor_pct
    csat_pct = (csat_satisfied / csat_total) * 100.0 if csat_total > 0 else 0.0

    return MetricSummary(
        count=total,
        promoters=promoters,
        passives=passives,
        detractors=detractors,
        promoter_pct=promoter_pct,
        passive_pct=passive_pct,
        detractor_pct=detractor_pct,
        nps=nps,
        nps_ci=nps_wilson_interval(promoters, passives, detractors, confidence=confidence),
        promoter_ci=wilson_interval(promoters, total, confidence=confidence),
        detractor_ci=wilson_interval(detractors, total, confidence=confidence),
        csat_satisfied=csat_satisfied,
        csat_total=csat_total,
        csat_pct=csat_pct,
        csat_ci=wilson_interval(csat_satisfied, csat_total, confidence=confidence),
        mean_score=score_sum / total,
        low_sample=total < min_sample,
    )


def analyze_segments(
    records: Sequence[SurveyRecord],
    group_by: tuple[str, ...],
    *,
    scale: str = "nps",
    csat_threshold: float = 8.0,
    confidence: float = 0.95,
    min_sample: int = 30,
    sort_by: str = "count",
) -> list[SegmentMetrics]:
    """Group survey records by one or more cohort dimensions and compute Wilson CIs."""
    total = len(records)
    if total == 0:
        return []

    grouped: dict[str, list[SurveyRecord]] = defaultdict(list)
    for rec in records:
        grouped[rec.segment_key(group_by)].append(rec)

    results: list[SegmentMetrics] = []
    for segment, group_records in grouped.items():
        summary = summarize_records(
            group_records,
            scale=scale,
            csat_threshold=csat_threshold,
            confidence=confidence,
            min_sample=min_sample,
        )
        results.append(
            SegmentMetrics(
                segment=segment,
                share_pct=(len(group_records) / total) * 100.0,
                summary=summary,
            )
        )

    if sort_by == "nps":
        results.sort(key=lambda item: (-item.summary.nps, -item.summary.count, item.segment))
    elif sort_by == "csat":
        results.sort(key=lambda item: (-item.summary.csat_pct, -item.summary.count, item.segment))
    elif sort_by == "name":
        results.sort(key=lambda item: item.segment)
    else:
        results.sort(key=lambda item: (-item.summary.count, item.segment))

    return results


def period_bucket_label(dt: datetime, period: str) -> str:
    """Format a UTC timestamp into a chronological period bucket label."""
    if period == "day":
        return dt.strftime("%Y-%m-%d")
    if period == "week":
        iso_year, iso_week, _ = dt.isocalendar()
        return f"{iso_year}-W{iso_week:02d}"
    if period == "month":
        return dt.strftime("%Y-%m")
    if period == "quarter":
        quarter = (dt.month - 1) // 3 + 1
        return f"{dt.year}-Q{quarter}"
    raise ValueError(f"Unsupported period granularity: {period!r}")


def bucket_by_period(
    records: Sequence[SurveyRecord],
    period: str = "month",
) -> list[tuple[str, list[SurveyRecord]]]:
    """Bucket records chronologically by day, week, month, or quarter."""
    buckets: dict[str, list[SurveyRecord]] = defaultdict(list)
    for rec in records:
        buckets[period_bucket_label(rec.timestamp, period)].append(rec)
    return sorted(buckets.items(), key=lambda pair: pair[0])


def split_by_date(
    records: Sequence[SurveyRecord],
    split_date: datetime,
) -> tuple[list[SurveyRecord], list[SurveyRecord]]:
    """Split records into baseline (< split_date) and current (>= split_date)."""
    baseline = [r for r in records if r.timestamp < split_date]
    current = [r for r in records if r.timestamp >= split_date]
    return baseline, current


def analyze_trends(
    records: Sequence[SurveyRecord],
    *,
    period: str = "month",
    scale: str = "nps",
    csat_threshold: float = 8.0,
    confidence: float = 0.95,
    alpha: float = 0.05,
    min_sample: int = 30,
) -> list[TrendPoint]:
    """Compute chronological period metrics and step-over-step shift significance."""
    buckets = bucket_by_period(records, period=period)
    points: list[TrendPoint] = []
    prev_summary: MetricSummary | None = None

    for label, bucket_records in buckets:
        summary = summarize_records(
            bucket_records,
            scale=scale,
            csat_threshold=csat_threshold,
            confidence=confidence,
            min_sample=min_sample,
        )
        nps_shift = None
        csat_shift = None
        if prev_summary is not None:
            nps_shift = compare_nps_shift(
                prev_summary.promoters,
                prev_summary.passives,
                prev_summary.detractors,
                summary.promoters,
                summary.passives,
                summary.detractors,
                confidence=confidence,
                alpha=alpha,
            )
            csat_shift = compare_proportion_shift(
                prev_summary.csat_satisfied,
                prev_summary.csat_total,
                summary.csat_satisfied,
                summary.csat_total,
                confidence=confidence,
                alpha=alpha,
            )
        points.append(
            TrendPoint(
                period=label,
                summary=summary,
                nps_shift=nps_shift,
                csat_shift=csat_shift,
            )
        )
        prev_summary = summary

    return points


def _kitagawa_effects(
    w1: float,
    w2: float,
    m1: float | None,
    m2: float | None,
    overall_mean: float,
) -> tuple[float, float, float]:
    """Compute exact symmetric Kitagawa rate and mix effects for one segment.

    Across all segments (including entering or exiting cohorts), the sum of
    (rate_effect + mix_effect) equals overall_current - overall_baseline identically.
    """
    if m1 is not None and m2 is not None:
        rate_effect = 0.5 * (w1 + w2) * (m2 - m1)
        mix_effect = (w2 - w1) * (0.5 * (m1 + m2) - overall_mean)
        return rate_effect, mix_effect, rate_effect + mix_effect
    if m2 is not None:
        mix_effect = w2 * (m2 - overall_mean)
        return 0.0, mix_effect, mix_effect
    if m1 is not None:
        mix_effect = -w1 * (m1 - overall_mean)
        return 0.0, mix_effect, mix_effect
    return 0.0, 0.0, 0.0


def compare_periods(
    baseline_records: Sequence[SurveyRecord],
    current_records: Sequence[SurveyRecord],
    *,
    baseline_label: str = "baseline",
    current_label: str = "current",
    group_by: tuple[str, ...] = (),
    scale: str = "nps",
    csat_threshold: float = 8.0,
    confidence: float = 0.95,
    alpha: float = 0.05,
    min_sample: int = 30,
) -> PeriodComparison:
    """Compare two periods with significance tests and exact Kitagawa segment attribution."""
    if not baseline_records or not current_records:
        raise ValueError("Both baseline and current periods must contain at least one record")

    base_summary = summarize_records(
        baseline_records,
        scale=scale,
        csat_threshold=csat_threshold,
        confidence=confidence,
        min_sample=min_sample,
    )
    curr_summary = summarize_records(
        current_records,
        scale=scale,
        csat_threshold=csat_threshold,
        confidence=confidence,
        min_sample=min_sample,
    )

    nps_shift = compare_nps_shift(
        base_summary.promoters,
        base_summary.passives,
        base_summary.detractors,
        curr_summary.promoters,
        curr_summary.passives,
        curr_summary.detractors,
        confidence=confidence,
        alpha=alpha,
    )
    csat_shift = compare_proportion_shift(
        base_summary.csat_satisfied,
        base_summary.csat_total,
        curr_summary.csat_satisfied,
        curr_summary.csat_total,
        confidence=confidence,
        alpha=alpha,
    )

    base_groups: dict[str, list[SurveyRecord]] = defaultdict(list)
    curr_groups: dict[str, list[SurveyRecord]] = defaultdict(list)
    for rec in baseline_records:
        base_groups[rec.segment_key(group_by)].append(rec)
    for rec in current_records:
        curr_groups[rec.segment_key(group_by)].append(rec)

    all_segments = sorted(set(base_groups) | set(curr_groups))
    n1 = len(baseline_records)
    n2 = len(current_records)
    overall_nps_mid = 0.5 * (base_summary.nps + curr_summary.nps)

    csat_n1 = base_summary.csat_total
    csat_n2 = curr_summary.csat_total
    overall_csat_mid = 0.5 * (base_summary.csat_pct + curr_summary.csat_pct)

    attribution: list[AttributionItem] = []
    for seg in all_segments:
        b_recs = base_groups.get(seg, [])
        c_recs = curr_groups.get(seg, [])

        b_sum = (
            summarize_records(
                b_recs,
                scale=scale,
                csat_threshold=csat_threshold,
                confidence=confidence,
                min_sample=min_sample,
            )
            if b_recs
            else None
        )
        c_sum = (
            summarize_records(
                c_recs,
                scale=scale,
                csat_threshold=csat_threshold,
                confidence=confidence,
                min_sample=min_sample,
            )
            if c_recs
            else None
        )

        w1 = len(b_recs) / n1
        w2 = len(c_recs) / n2
        nps_m1 = None if b_sum is None else b_sum.nps
        nps_m2 = None if c_sum is None else c_sum.nps
        nps_rate, nps_mix, nps_total = _kitagawa_effects(w1, w2, nps_m1, nps_m2, overall_nps_mid)

        cw1 = (b_sum.csat_total / csat_n1) if (b_sum is not None and csat_n1 > 0) else 0.0
        cw2 = (c_sum.csat_total / csat_n2) if (c_sum is not None and csat_n2 > 0) else 0.0
        csat_m1 = None if (b_sum is None or b_sum.csat_total == 0) else b_sum.csat_pct
        csat_m2 = None if (c_sum is None or c_sum.csat_total == 0) else c_sum.csat_pct
        csat_rate, csat_mix, csat_total = _kitagawa_effects(
            cw1, cw2, csat_m1, csat_m2, overall_csat_mid
        )

        seg_p_val: float | None = None
        seg_sig = False
        if b_sum is not None and c_sum is not None:
            seg_shift = compare_nps_shift(
                b_sum.promoters,
                b_sum.passives,
                b_sum.detractors,
                c_sum.promoters,
                c_sum.passives,
                c_sum.detractors,
                confidence=confidence,
                alpha=alpha,
            )
            seg_p_val = seg_shift.p_value
            seg_sig = seg_shift.significant

        attribution.append(
            AttributionItem(
                segment=seg,
                baseline_count=len(b_recs),
                current_count=len(c_recs),
                baseline_share_pct=w1 * 100.0,
                current_share_pct=w2 * 100.0,
                baseline_nps=nps_m1,
                current_nps=nps_m2,
                nps_delta=(None if (nps_m1 is None or nps_m2 is None) else (nps_m2 - nps_m1)),
                nps_rate_effect=nps_rate,
                nps_mix_effect=nps_mix,
                nps_total_contribution=nps_total,
                nps_p_value=seg_p_val,
                nps_significant=seg_sig,
                baseline_csat_pct=csat_m1,
                current_csat_pct=csat_m2,
                csat_rate_effect=csat_rate,
                csat_mix_effect=csat_mix,
                csat_total_contribution=csat_total,
                low_sample=(len(b_recs) < min_sample or len(c_recs) < min_sample),
            )
        )

    # Order drivers by largest absolute impact on overall NPS delta
    attribution.sort(key=lambda item: (-abs(item.nps_total_contribution), item.segment))

    return PeriodComparison(
        baseline_label=baseline_label,
        current_label=current_label,
        group_by=group_by,
        baseline_summary=base_summary,
        current_summary=curr_summary,
        nps_shift=nps_shift,
        csat_shift=csat_shift,
        attribution=attribution,
    )


def extract_terms(
    text: str,
    *,
    min_word_length: int = 3,
    include_bigrams: bool = False,
    stopwords: frozenset[str] = STOPWORDS,
) -> set[str]:
    """Extract deduplicated document-frequency keywords (and optional bigrams) from a comment."""
    raw_tokens = TOKEN_RE.findall(text.lower())
    filtered = [
        tok
        for tok in raw_tokens
        if len(tok) >= min_word_length and tok not in stopwords and not tok.isdigit()
    ]
    terms: set[str] = set(filtered)
    if include_bigrams and len(filtered) >= 2:
        for i in range(len(filtered) - 1):
            terms.add(f"{filtered[i]} {filtered[i + 1]}")
    return terms


def analyze_keyword_lift(
    records: Sequence[SurveyRecord],
    *,
    scale: str = "nps",
    min_count: int = 3,
    top_k: int = 15,
    include_bigrams: bool = False,
    min_word_length: int = 3,
    confidence: float = 0.95,
    alpha: float = 0.05,
) -> KeywordReport:
    """Rank comment keywords by detractor lift relative to commented survey baseline."""
    commented = [rec for rec in records if rec.comment.strip()]
    total_commented = len(commented)
    if total_commented == 0:
        return KeywordReport(
            commented_responses=0,
            baseline_detractor_rate_pct=0.0,
            baseline_nps=0.0,
            min_count=min_count,
            keywords=[],
        )

    total_detractors = 0
    total_promoters = 0
    term_mentions: Counter[str] = Counter()
    term_detractors: Counter[str] = Counter()
    term_promoters: Counter[str] = Counter()

    for rec in commented:
        bucket = classify_nps(rec.score, scale=scale)
        is_detractor = bucket == "detractor"
        is_promoter = bucket == "promoter"
        if is_detractor:
            total_detractors += 1
        elif is_promoter:
            total_promoters += 1

        terms = extract_terms(
            rec.comment,
            min_word_length=min_word_length,
            include_bigrams=include_bigrams,
        )
        for term in terms:
            term_mentions[term] += 1
            if is_detractor:
                term_detractors[term] += 1
            elif is_promoter:
                term_promoters[term] += 1

    baseline_det_rate = total_detractors / total_commented
    baseline_det_pct = baseline_det_rate * 100.0
    baseline_nps = ((total_promoters - total_detractors) / total_commented) * 100.0

    ranked: list[KeywordLift] = []
    for term, mentions in term_mentions.items():
        if mentions < min_count:
            continue
        det_count = term_detractors[term]
        prom_count = term_promoters[term]
        det_rate = det_count / mentions
        lift = (det_rate / baseline_det_rate) if baseline_det_rate > 0.0 else 0.0

        nps_with = ((prom_count - det_count) / mentions) * 100.0
        nps_delta = nps_with - baseline_nps

        # Compare detractor proportion WITH term vs WITHOUT term
        without_total = total_commented - mentions
        without_det = total_detractors - det_count
        if without_total > 0:
            shift = compare_proportion_shift(
                without_det,
                without_total,
                det_count,
                mentions,
                confidence=confidence,
                alpha=alpha,
            )
            p_val = shift.p_value
            sig = shift.significant
        else:
            p_val = 1.0
            sig = False

        ranked.append(
            KeywordLift(
                keyword=term,
                mentions=mentions,
                detractor_mentions=det_count,
                promoter_mentions=prom_count,
                detractor_rate_pct=det_rate * 100.0,
                detractor_rate_ci=wilson_interval(det_count, mentions, confidence=confidence),
                baseline_detractor_rate_pct=baseline_det_pct,
                lift=lift,
                nps_with_keyword=nps_with,
                nps_delta_vs_baseline=nps_delta,
                p_value=p_val,
                significant=sig,
            )
        )

    ranked.sort(
        key=lambda item: (
            -item.lift,
            -item.detractor_mentions,
            -item.mentions,
            item.keyword,
        )
    )

    return KeywordReport(
        commented_responses=total_commented,
        baseline_detractor_rate_pct=baseline_det_pct,
        baseline_nps=baseline_nps,
        min_count=min_count,
        keywords=ranked[:top_k],
    )


def build_analysis_report(
    records: Sequence[SurveyRecord],
    *,
    meta: dict[str, object],
    group_by: tuple[str, ...],
    period: str = "month",
    split_date: datetime | None = None,
    scale: str = "nps",
    csat_threshold: float = 8.0,
    confidence: float = 0.95,
    alpha: float = 0.05,
    min_sample: int = 30,
    min_keyword_count: int = 3,
    top_keywords: int = 15,
    include_bigrams: bool = False,
) -> AnalysisReport:
    """Run full cohort analysis: summary, segments, trends, comparison, and keywords."""
    overall = summarize_records(
        records,
        scale=scale,
        csat_threshold=csat_threshold,
        confidence=confidence,
        min_sample=min_sample,
    )
    segments = analyze_segments(
        records,
        group_by,
        scale=scale,
        csat_threshold=csat_threshold,
        confidence=confidence,
        min_sample=min_sample,
    )
    trends = analyze_trends(
        records,
        period=period,
        scale=scale,
        csat_threshold=csat_threshold,
        confidence=confidence,
        alpha=alpha,
        min_sample=min_sample,
    )

    comparison: PeriodComparison | None = None
    if split_date is not None:
        base_recs, curr_recs = split_by_date(records, split_date)
        if base_recs and curr_recs:
            comparison = compare_periods(
                base_recs,
                curr_recs,
                baseline_label=f"<{split_date.strftime('%Y-%m-%d')}",
                current_label=f">={split_date.strftime('%Y-%m-%d')}",
                group_by=group_by,
                scale=scale,
                csat_threshold=csat_threshold,
                confidence=confidence,
                alpha=alpha,
                min_sample=min_sample,
            )
    else:
        buckets = bucket_by_period(records, period=period)
        if len(buckets) >= 2:
            base_label, base_recs = buckets[-2]
            curr_label, curr_recs = buckets[-1]
            comparison = compare_periods(
                base_recs,
                curr_recs,
                baseline_label=base_label,
                current_label=curr_label,
                group_by=group_by,
                scale=scale,
                csat_threshold=csat_threshold,
                confidence=confidence,
                alpha=alpha,
                min_sample=min_sample,
            )

    keywords = analyze_keyword_lift(
        records,
        scale=scale,
        min_count=min_keyword_count,
        top_k=top_keywords,
        include_bigrams=include_bigrams,
        confidence=confidence,
        alpha=alpha,
    )

    return AnalysisReport(
        meta=dict(meta),
        overall=overall,
        group_by=group_by,
        segments=segments,
        trends=trends,
        comparison=comparison,
        keywords=keywords if keywords.commented_responses > 0 else None,
    )
