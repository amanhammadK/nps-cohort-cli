"""Typed data models for NPS and CSAT cohort analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class SurveyRecord:
    """Normalized single survey response."""

    timestamp: datetime
    score: float
    dimensions: dict[str, str] = field(default_factory=dict)
    comment: str = ""
    csat_score: float | None = None
    row_number: int = 0

    def segment_key(self, group_by: tuple[str, ...]) -> str:
        """Build a composite cohort key from one or more dimension columns."""
        if not group_by:
            return "all"
        parts = [self.dimensions.get(col, "unknown") or "unknown" for col in group_by]
        return " | ".join(parts)


@dataclass(frozen=True)
class ValidationIssue:
    """Malformed row recorded during ingestion."""

    row_number: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {"row_number": self.row_number, "reason": self.reason}


@dataclass(frozen=True)
class LoadResult:
    """Loaded survey records plus ingestion diagnostics."""

    records: list[SurveyRecord]
    source: str
    detected_format: str
    scale: str
    csat_threshold: float
    available_dimensions: tuple[str, ...]
    skipped_rows: list[ValidationIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "format": self.detected_format,
            "scale": self.scale,
            "csat_threshold": self.csat_threshold,
            "loaded_rows": len(self.records),
            "skipped_rows": len(self.skipped_rows),
            "available_dimensions": list(self.available_dimensions),
        }


@dataclass(frozen=True)
class ConfidenceInterval:
    """Confidence interval expressed in percentage or NPS points."""

    lower: float
    upper: float
    confidence: float

    @property
    def width(self) -> float:
        return self.upper - self.lower

    def to_dict(self) -> dict[str, float]:
        return {
            "lower": round(self.lower, 4),
            "upper": round(self.upper, 4),
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class MetricSummary:
    """Aggregate NPS and CSAT statistics for a set of survey responses."""

    count: int
    promoters: int
    passives: int
    detractors: int
    promoter_pct: float
    passive_pct: float
    detractor_pct: float
    nps: float
    nps_ci: ConfidenceInterval
    promoter_ci: ConfidenceInterval
    detractor_ci: ConfidenceInterval
    csat_satisfied: int
    csat_total: int
    csat_pct: float
    csat_ci: ConfidenceInterval
    mean_score: float
    low_sample: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "count": self.count,
            "promoters": self.promoters,
            "passives": self.passives,
            "detractors": self.detractors,
            "promoter_pct": round(self.promoter_pct, 4),
            "passive_pct": round(self.passive_pct, 4),
            "detractor_pct": round(self.detractor_pct, 4),
            "nps": round(self.nps, 4),
            "nps_ci": self.nps_ci.to_dict(),
            "promoter_ci": self.promoter_ci.to_dict(),
            "detractor_ci": self.detractor_ci.to_dict(),
            "csat_satisfied": self.csat_satisfied,
            "csat_total": self.csat_total,
            "csat_pct": round(self.csat_pct, 4),
            "csat_ci": self.csat_ci.to_dict(),
            "mean_score": round(self.mean_score, 4),
            "low_sample": self.low_sample,
        }


@dataclass(frozen=True)
class SegmentMetrics:
    """Summary metrics for one segment or multi-column cohort."""

    segment: str
    share_pct: float
    summary: MetricSummary

    def to_dict(self) -> dict[str, Any]:
        return {
            "segment": self.segment,
            "share_pct": round(self.share_pct, 4),
            **self.summary.to_dict(),
        }


@dataclass(frozen=True)
class ShiftSignificance:
    """Statistical test result for a period-over-period shift."""

    baseline: float
    current: float
    delta: float
    delta_ci: ConfidenceInterval
    z_score: float
    p_value: float
    significant: bool
    alpha: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "baseline": round(self.baseline, 4),
            "current": round(self.current, 4),
            "delta": round(self.delta, 4),
            "delta_ci": self.delta_ci.to_dict(),
            "z_score": round(self.z_score, 4),
            "p_value": round(self.p_value, 6),
            "significant": self.significant,
            "alpha": self.alpha,
        }


@dataclass(frozen=True)
class AttributionItem:
    """Exact Kitagawa decomposition of one segment's contribution to overall delta."""

    segment: str
    baseline_count: int
    current_count: int
    baseline_share_pct: float
    current_share_pct: float
    baseline_nps: float | None
    current_nps: float | None
    nps_delta: float | None
    nps_rate_effect: float
    nps_mix_effect: float
    nps_total_contribution: float
    nps_p_value: float | None
    nps_significant: bool
    baseline_csat_pct: float | None
    current_csat_pct: float | None
    csat_rate_effect: float
    csat_mix_effect: float
    csat_total_contribution: float
    low_sample: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "segment": self.segment,
            "baseline_count": self.baseline_count,
            "current_count": self.current_count,
            "baseline_share_pct": round(self.baseline_share_pct, 4),
            "current_share_pct": round(self.current_share_pct, 4),
            "baseline_nps": None if self.baseline_nps is None else round(self.baseline_nps, 4),
            "current_nps": None if self.current_nps is None else round(self.current_nps, 4),
            "nps_delta": None if self.nps_delta is None else round(self.nps_delta, 4),
            "nps_rate_effect": round(self.nps_rate_effect, 4),
            "nps_mix_effect": round(self.nps_mix_effect, 4),
            "nps_total_contribution": round(self.nps_total_contribution, 4),
            "nps_p_value": None if self.nps_p_value is None else round(self.nps_p_value, 6),
            "nps_significant": self.nps_significant,
            "baseline_csat_pct": (
                None if self.baseline_csat_pct is None else round(self.baseline_csat_pct, 4)
            ),
            "current_csat_pct": (
                None if self.current_csat_pct is None else round(self.current_csat_pct, 4)
            ),
            "csat_rate_effect": round(self.csat_rate_effect, 4),
            "csat_mix_effect": round(self.csat_mix_effect, 4),
            "csat_total_contribution": round(self.csat_total_contribution, 4),
            "low_sample": self.low_sample,
        }


@dataclass(frozen=True)
class PeriodComparison:
    """Comparison between a baseline period and current period with segment attribution."""

    baseline_label: str
    current_label: str
    group_by: tuple[str, ...]
    baseline_summary: MetricSummary
    current_summary: MetricSummary
    nps_shift: ShiftSignificance
    csat_shift: ShiftSignificance
    attribution: list[AttributionItem]

    def to_dict(self) -> dict[str, Any]:
        return {
            "baseline_label": self.baseline_label,
            "current_label": self.current_label,
            "group_by": list(self.group_by),
            "baseline_summary": self.baseline_summary.to_dict(),
            "current_summary": self.current_summary.to_dict(),
            "nps_shift": self.nps_shift.to_dict(),
            "csat_shift": self.csat_shift.to_dict(),
            "attribution": [item.to_dict() for item in self.attribution],
        }


@dataclass(frozen=True)
class TrendPoint:
    """Single period entry in a chronological cohort series."""

    period: str
    summary: MetricSummary
    nps_shift: ShiftSignificance | None = None
    csat_shift: ShiftSignificance | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "period": self.period,
            "summary": self.summary.to_dict(),
            "nps_shift": None if self.nps_shift is None else self.nps_shift.to_dict(),
            "csat_shift": None if self.csat_shift is None else self.csat_shift.to_dict(),
        }


@dataclass(frozen=True)
class KeywordLift:
    """Keyword-vs-detractor lift ranking entry computed from survey comments."""

    keyword: str
    mentions: int
    detractor_mentions: int
    promoter_mentions: int
    detractor_rate_pct: float
    detractor_rate_ci: ConfidenceInterval
    baseline_detractor_rate_pct: float
    lift: float
    nps_with_keyword: float
    nps_delta_vs_baseline: float
    p_value: float
    significant: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "keyword": self.keyword,
            "mentions": self.mentions,
            "detractor_mentions": self.detractor_mentions,
            "promoter_mentions": self.promoter_mentions,
            "detractor_rate_pct": round(self.detractor_rate_pct, 4),
            "detractor_rate_ci": self.detractor_rate_ci.to_dict(),
            "baseline_detractor_rate_pct": round(self.baseline_detractor_rate_pct, 4),
            "lift": round(self.lift, 4),
            "nps_with_keyword": round(self.nps_with_keyword, 4),
            "nps_delta_vs_baseline": round(self.nps_delta_vs_baseline, 4),
            "p_value": round(self.p_value, 6),
            "significant": self.significant,
        }


@dataclass(frozen=True)
class KeywordReport:
    """Comment keyword lift analysis results."""

    commented_responses: int
    baseline_detractor_rate_pct: float
    baseline_nps: float
    min_count: int
    keywords: list[KeywordLift]

    def to_dict(self) -> dict[str, Any]:
        return {
            "commented_responses": self.commented_responses,
            "baseline_detractor_rate_pct": round(self.baseline_detractor_rate_pct, 4),
            "baseline_nps": round(self.baseline_nps, 4),
            "min_count": self.min_count,
            "keywords": [kw.to_dict() for kw in self.keywords],
        }


@dataclass(frozen=True)
class AnalysisReport:
    """Complete end-to-end cohort analysis report."""

    meta: dict[str, Any]
    overall: MetricSummary
    group_by: tuple[str, ...]
    segments: list[SegmentMetrics]
    trends: list[TrendPoint] = field(default_factory=list)
    comparison: PeriodComparison | None = None
    keywords: KeywordReport | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "meta": self.meta,
            "overall": self.overall.to_dict(),
            "group_by": list(self.group_by),
            "segments": [seg.to_dict() for seg in self.segments],
            "trends": [pt.to_dict() for pt in self.trends],
            "comparison": None if self.comparison is None else self.comparison.to_dict(),
            "keywords": None if self.keywords is None else self.keywords.to_dict(),
        }
