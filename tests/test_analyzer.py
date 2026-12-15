"""Unit tests for cohort aggregation, Kitagawa attribution, trends, and keyword lift."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from nps_cohort.analyzer import (
    analyze_keyword_lift,
    analyze_segments,
    analyze_trends,
    compare_periods,
    summarize_records,
)
from nps_cohort.models import SurveyRecord


def _rec(
    day: str,
    score: float,
    *,
    segment: str = "pro",
    channel: str = "web",
    comment: str = "",
    csat_score: float | None = None,
) -> SurveyRecord:
    return SurveyRecord(
        timestamp=datetime.fromisoformat(f"{day}T12:00:00+00:00"),
        score=score,
        dimensions={"segment": segment, "channel": channel},
        comment=comment,
        csat_score=csat_score,
    )


def test_summarize_records_exact_nps_and_csat() -> None:
    # 5 promoters (9,10), 3 passives (7,8), 2 detractors (3,6) -> NPS = 50 - 20 = +30.0
    # CSAT >= 8: scores [10, 10, 9, 9, 9, 8, 8] -> 7/10 = 70.0%
    scores = [10, 10, 9, 9, 9, 8, 8, 7, 6, 3]
    records = [_rec("2026-01-10", s) for s in scores]
    summary = summarize_records(records, scale="nps", csat_threshold=8.0, min_sample=30)

    assert summary.count == 10
    assert summary.promoters == 5
    assert summary.passives == 3
    assert summary.detractors == 2
    assert summary.nps == pytest.approx(30.0)
    assert summary.csat_pct == pytest.approx(70.0)
    assert summary.low_sample is True
    assert summary.nps_ci.lower < summary.nps < summary.nps_ci.upper
    assert summary.csat_ci.lower < summary.csat_pct < summary.csat_ci.upper


def test_multi_column_segments_and_sorting() -> None:
    records = [
        _rec("2026-01-01", 10, segment="ent", channel="web"),
        _rec("2026-01-02", 9, segment="ent", channel="web"),
        _rec("2026-01-03", 2, segment="smb", channel="mobile"),
        _rec("2026-01-04", 3, segment="smb", channel="mobile"),
        _rec("2026-01-05", 5, segment="smb", channel="mobile"),
    ]
    segs = analyze_segments(records, ("segment", "channel"), sort_by="count")
    assert [s.segment for s in segs] == ["smb | mobile", "ent | web"]
    assert segs[0].share_pct == pytest.approx(60.0)
    assert segs[0].summary.nps == pytest.approx(-100.0)
    assert segs[1].summary.nps == pytest.approx(100.0)


def test_kitagawa_attribution_exact_identity_with_entering_and_exiting_segments() -> None:
    # Baseline: ent (40 recs, NPS +50), smb (40 recs, NPS +10), legacy (20 recs, NPS -20)
    baseline: list[SurveyRecord] = []
    baseline += [_rec("2026-01-05", 10, segment="ent") for _ in range(30)]
    baseline += [_rec("2026-01-05", 3, segment="ent") for _ in range(10)]
    baseline += [_rec("2026-01-06", 9, segment="smb") for _ in range(22)]
    baseline += [_rec("2026-01-06", 4, segment="smb") for _ in range(18)]
    baseline += [_rec("2026-01-07", 9, segment="legacy") for _ in range(8)]
    baseline += [_rec("2026-01-07", 2, segment="legacy") for _ in range(12)]

    # Current: ent drops sharply, smb grows in share, legacy exits, starter enters
    current: list[SurveyRecord] = []
    current += [_rec("2026-02-05", 10, segment="ent") for _ in range(15)]
    current += [_rec("2026-02-05", 2, segment="ent") for _ in range(25)]
    current += [_rec("2026-02-06", 9, segment="smb") for _ in range(36)]
    current += [_rec("2026-02-06", 4, segment="smb") for _ in range(24)]
    current += [_rec("2026-02-07", 10, segment="starter") for _ in range(16)]
    current += [_rec("2026-02-07", 8, segment="starter") for _ in range(4)]

    comp = compare_periods(
        baseline,
        current,
        baseline_label="2026-01",
        current_label="2026-02",
        group_by=("segment",),
    )

    total_nps_contrib = sum(item.nps_total_contribution for item in comp.attribution)
    total_csat_contrib = sum(item.csat_total_contribution for item in comp.attribution)

    assert total_nps_contrib == pytest.approx(comp.nps_shift.delta, abs=1e-9)
    assert total_csat_contrib == pytest.approx(comp.csat_shift.delta, abs=1e-9)

    by_seg = {item.segment: item for item in comp.attribution}
    # Legacy exited -> rate_effect must be 0
    assert by_seg["legacy"].nps_rate_effect == 0.0
    assert by_seg["legacy"].current_count == 0
    # Starter entered -> rate_effect must be 0
    assert by_seg["starter"].nps_rate_effect == 0.0
    assert by_seg["starter"].baseline_count == 0
    # Enterprise was the biggest negative rate driver
    assert by_seg["ent"].nps_rate_effect < -20.0
    assert by_seg["ent"].nps_significant is True


def test_kitagawa_pure_mix_shift_has_zero_rate_effect() -> None:
    # Segment NPS stays constant: ent=+100, smb=-100. Only volume share shifts!
    baseline = [_rec("2026-01-01", 10, segment="ent") for _ in range(80)] + [
        _rec("2026-01-01", 1, segment="smb") for _ in range(20)
    ]
    current = [_rec("2026-02-01", 10, segment="ent") for _ in range(40)] + [
        _rec("2026-02-01", 1, segment="smb") for _ in range(60)
    ]
    comp = compare_periods(baseline, current, group_by=("segment",))
    assert comp.nps_shift.delta == pytest.approx(-80.0)
    for item in comp.attribution:
        assert item.nps_rate_effect == pytest.approx(0.0, abs=1e-9)
    assert sum(item.nps_mix_effect for item in comp.attribution) == pytest.approx(-80.0, abs=1e-9)


def test_trends_chronological_buckets() -> None:
    records = [
        _rec("2026-01-05", 10),
        _rec("2026-01-20", 9),
        _rec("2026-02-05", 3),
        _rec("2026-02-18", 2),
        _rec("2026-03-04", 9),
        _rec("2026-03-19", 10),
    ]
    trends = analyze_trends(records, period="month")
    assert [pt.period for pt in trends] == ["2026-01", "2026-02", "2026-03"]
    assert trends[0].nps_shift is None
    assert trends[1].nps_shift is not None
    assert trends[1].nps_shift.delta == pytest.approx(-200.0)
    assert trends[2].nps_shift is not None
    assert trends[2].nps_shift.delta == pytest.approx(200.0)


def test_keyword_detractor_lift_and_document_frequency() -> None:
    # Repeated word in a single comment must count as 1 mention (document frequency).
    records = [
        _rec("2026-01-01", 2, comment="billing billing billing bug on invoice"),
        _rec("2026-01-02", 1, comment="billing invoice failed twice"),
        _rec("2026-01-03", 3, comment="billing charge error on checkout"),
        _rec("2026-01-04", 4, comment="billing support never replied"),
        _rec("2026-01-05", 10, comment="fast setup and helpful onboarding"),
        _rec("2026-01-06", 10, comment="fast dashboard and clean onboarding"),
        _rec("2026-01-07", 9, comment="fast sync and clear onboarding"),
        _rec("2026-01-08", 9, comment="fast API and smooth onboarding"),
        _rec("2026-01-09", 9, comment="great reliability and fast exports"),
        _rec("2026-01-10", 8, comment=""),  # empty comment excluded from commented baseline
    ]
    report = analyze_keyword_lift(records, min_count=3, top_k=10, include_bigrams=False)
    assert report.commented_responses == 9
    assert report.baseline_detractor_rate_pct == pytest.approx((4 / 9) * 100.0)

    by_kw = {item.keyword: item for item in report.keywords}
    assert "billing" in by_kw
    assert by_kw["billing"].mentions == 4  # deduplicated per comment
    assert by_kw["billing"].detractor_rate_pct == pytest.approx(100.0)
    assert by_kw["billing"].lift == pytest.approx(9 / 4)
    assert by_kw["billing"].significant is True

    # Praise keyword has 0% detractor rate -> lift = 0.0
    assert "fast" in by_kw
    assert by_kw["fast"].lift == pytest.approx(0.0)
    # Ranked highest detractor lift first
    assert report.keywords[0].keyword == "billing"


def test_keyword_lift_supports_bigrams() -> None:
    records = [
        _rec("2026-01-01", 1, comment="mobile app crash during login"),
        _rec("2026-01-02", 2, comment="mobile app crash after update"),
        _rec("2026-01-03", 3, comment="mobile app crash on startup"),
        _rec("2026-01-04", 10, comment="web portal works reliably"),
        _rec("2026-01-05", 10, comment="web portal loads instantly"),
        _rec("2026-01-06", 9, comment="web portal saves time"),
    ]
    report = analyze_keyword_lift(records, min_count=3, include_bigrams=True)
    keywords = {item.keyword for item in report.keywords}
    assert "mobile app" in keywords
    assert "app crash" in keywords
    assert all(
        isinstance(r.timestamp, datetime) and r.timestamp.tzinfo == timezone.utc for r in records
    )
