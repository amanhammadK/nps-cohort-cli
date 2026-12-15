"""Deterministic NPS and CSAT cohort analyzer."""

from __future__ import annotations

__version__ = "0.1.0"

from nps_cohort.analyzer import (
    analyze_keyword_lift,
    analyze_segments,
    analyze_trends,
    bucket_by_period,
    build_analysis_report,
    classify_nps,
    compare_periods,
    split_by_date,
    summarize_records,
)
from nps_cohort.loader import DataLoadError, load_survey_file, load_survey_text
from nps_cohort.models import (
    AnalysisReport,
    AttributionItem,
    ConfidenceInterval,
    KeywordLift,
    KeywordReport,
    LoadResult,
    MetricSummary,
    PeriodComparison,
    SegmentMetrics,
    ShiftSignificance,
    SurveyRecord,
    TrendPoint,
    ValidationIssue,
)
from nps_cohort.stats import (
    compare_nps_shift,
    compare_proportion_shift,
    normal_ppf,
    nps_wilson_interval,
    two_sided_p_value,
    wilson_interval,
)

__all__ = [
    "__version__",
    "AnalysisReport",
    "AttributionItem",
    "ConfidenceInterval",
    "DataLoadError",
    "KeywordLift",
    "KeywordReport",
    "LoadResult",
    "MetricSummary",
    "PeriodComparison",
    "SegmentMetrics",
    "ShiftSignificance",
    "SurveyRecord",
    "TrendPoint",
    "ValidationIssue",
    "analyze_keyword_lift",
    "analyze_segments",
    "analyze_trends",
    "bucket_by_period",
    "build_analysis_report",
    "classify_nps",
    "compare_nps_shift",
    "compare_periods",
    "compare_proportion_shift",
    "load_survey_file",
    "load_survey_text",
    "normal_ppf",
    "nps_wilson_interval",
    "split_by_date",
    "summarize_records",
    "two_sided_p_value",
    "wilson_interval",
]
