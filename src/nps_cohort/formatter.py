"""Deterministic terminal table, Markdown, and JSON formatters."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from nps_cohort.models import (
    AnalysisReport,
    ConfidenceInterval,
    KeywordReport,
    MetricSummary,
    PeriodComparison,
    SegmentMetrics,
    ShiftSignificance,
    TrendPoint,
)


def _fmt_signed(value: float, decimals: int = 1) -> str:
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.{decimals}f}"


def _fmt_ci(ci: ConfidenceInterval, signed: bool = False, decimals: int = 1) -> str:
    if signed:
        return f"[{_fmt_signed(ci.lower, decimals)}, {_fmt_signed(ci.upper, decimals)}]"
    return f"[{ci.lower:.{decimals}f}, {ci.upper:.{decimals}f}]"


def _fmt_p(p_val: float | None, significant: bool) -> str:
    if p_val is None:
        return "n/a"
    marker = "*" if significant else ""
    if p_val < 0.0001:
        return f"<0.0001{marker}"
    return f"{p_val:.4f}{marker}"


def _render_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    alignments: Sequence[str] | None = None,
    markdown: bool = False,
) -> str:
    if not headers:
        return ""
    align = alignments or tuple("l" for _ in headers)
    widths = [len(h) for h in headers]
    for row in rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(cell))

    def fmt_row(cells: Sequence[str]) -> str:
        parts = []
        for idx, cell in enumerate(cells):
            w = widths[idx]
            parts.append(cell.rjust(w) if align[idx] == "r" else cell.ljust(w))
        if markdown:
            return "| " + " | ".join(parts) + " |"
        return "  ".join(parts)

    lines = [fmt_row(headers)]
    if markdown:
        sep = []
        for idx, w in enumerate(widths):
            dashes = "-" * max(3, w)
            sep.append((dashes[:-1] + ":") if align[idx] == "r" else dashes)
        lines.append("| " + " | ".join(sep) + " |")
    else:
        lines.append("  ".join("-" * w for w in widths))

    for row in rows:
        lines.append(fmt_row(row))
    return "\n".join(lines)


def format_summary_section(
    overall: MetricSummary,
    segments: Sequence[SegmentMetrics],
    group_by: tuple[str, ...],
    meta: dict[str, Any] | None = None,
    markdown: bool = False,
) -> str:
    """Format overall NPS/CSAT summary and per-segment Wilson CI table."""
    ci_pct = int(round(overall.nps_ci.confidence * 100))
    lines: list[str] = []

    if markdown:
        lines.append("## Overall Cohort Summary")
    else:
        lines.append("Overall Cohort Summary")
        lines.append("======================")

    if meta:
        source = meta.get("source", "")
        scale = meta.get("scale", "nps")
        csat_thr = meta.get("csat_threshold", 8.0)
        skipped = meta.get("skipped_rows", 0)
        meta_line = f"Source: {source} | Scale: {scale} | CSAT threshold: >= {csat_thr:g}"
        if skipped:
            meta_line += f" | Skipped malformed rows: {skipped}"
        lines.append(meta_line)

    flag = " [low-n]" if overall.low_sample else ""
    lines.append(
        f"Responses: {overall.count}{flag} | Mean score: {overall.mean_score:.2f} | "
        f"Promoters: {overall.promoters} ({overall.promoter_pct:.1f}%) | "
        f"Passives: {overall.passives} ({overall.passive_pct:.1f}%) | "
        f"Detractors: {overall.detractors} ({overall.detractor_pct:.1f}%)"
    )
    nps_ci_str = _fmt_ci(overall.nps_ci, signed=True)
    csat_ci_str = _fmt_ci(overall.csat_ci)
    lines.append(
        f"NPS: {_fmt_signed(overall.nps)} ({ci_pct}% Wilson CI {nps_ci_str}) | "
        f"CSAT: {overall.csat_pct:.1f}% ({ci_pct}% Wilson CI {csat_ci_str}%)"
    )

    if segments:
        lines.append("")
        dim_label = ", ".join(group_by) if group_by else "all"
        if markdown:
            lines.append(f"### Segment Breakdown ({dim_label})")
        else:
            lines.append(f"Segment Breakdown ({dim_label})")
        headers = [
            "Segment",
            "N",
            "Share",
            "Prom%",
            "Det%",
            "NPS",
            f"NPS {ci_pct}% CI",
            "CSAT%",
            f"CSAT {ci_pct}% CI",
            "Note",
        ]
        align = ("l", "r", "r", "r", "r", "r", "r", "r", "r", "l")
        rows = []
        for seg in segments:
            s = seg.summary
            rows.append(
                [
                    seg.segment,
                    str(s.count),
                    f"{seg.share_pct:.1f}%",
                    f"{s.promoter_pct:.1f}%",
                    f"{s.detractor_pct:.1f}%",
                    _fmt_signed(s.nps),
                    _fmt_ci(s.nps_ci, signed=True),
                    f"{s.csat_pct:.1f}%",
                    _fmt_ci(s.csat_ci),
                    "low-n" if s.low_sample else "",
                ]
            )
        lines.append(_render_table(headers, rows, align, markdown=markdown))

    return "\n".join(lines)


def _format_shift_line(label: str, shift: ShiftSignificance, unit: str = "") -> str:
    ci_pct = int(round(shift.delta_ci.confidence * 100))
    sig_text = (
        f"SIGNIFICANT (p={_fmt_p(shift.p_value, True)}, alpha={shift.alpha:g})"
        if shift.significant
        else f"not significant (p={_fmt_p(shift.p_value, False)}, alpha={shift.alpha:g})"
    )
    return (
        f"{label}: {shift.baseline:.1f}{unit} -> {shift.current:.1f}{unit} "
        f"(delta {_fmt_signed(shift.delta)}{unit}, {ci_pct}% CI "
        f"{_fmt_ci(shift.delta_ci, signed=True)}{unit}, z={shift.z_score:.2f}, {sig_text})"
    )


def format_comparison_section(comparison: PeriodComparison, markdown: bool = False) -> str:
    """Format period-over-period significance test and Kitagawa attribution table."""
    lines: list[str] = []
    title = (
        f"Period Shift & Segment Attribution "
        f"({comparison.baseline_label} -> {comparison.current_label})"
    )
    if markdown:
        lines.append(f"## {title}")
    else:
        lines.append(title)
        lines.append("-" * len(title))

    lines.append(
        f"Sample sizes: {comparison.baseline_label} n={comparison.baseline_summary.count} -> "
        f"{comparison.current_label} n={comparison.current_summary.count}"
    )
    lines.append(_format_shift_line("NPS ", comparison.nps_shift, unit=" pts"))
    lines.append(_format_shift_line("CSAT", comparison.csat_shift, unit=" pp"))

    if comparison.attribution:
        dim_label = ", ".join(comparison.group_by) if comparison.group_by else "all"
        lines.append("")
        if markdown:
            lines.append(f"### Kitagawa NPS Attribution by {dim_label}")
        else:
            lines.append(
                f"Kitagawa NPS Attribution by {dim_label} (Rate + Mix = Total Contribution)"
            )

        headers = [
            "Segment",
            "N (B->C)",
            "Share (B->C)",
            "NPS (B->C)",
            "Delta",
            "Rate",
            "Mix",
            "Contrib",
            "p-value",
            "Note",
        ]
        align = ("l", "r", "r", "r", "r", "r", "r", "r", "r", "l")
        rows = []
        total_rate = 0.0
        total_mix = 0.0
        total_contrib = 0.0
        for item in comparison.attribution:
            total_rate += item.nps_rate_effect
            total_mix += item.nps_mix_effect
            total_contrib += item.nps_total_contribution
            b_nps = "n/a" if item.baseline_nps is None else _fmt_signed(item.baseline_nps)
            c_nps = "n/a" if item.current_nps is None else _fmt_signed(item.current_nps)
            d_nps = "n/a" if item.nps_delta is None else _fmt_signed(item.nps_delta)
            rows.append(
                [
                    item.segment,
                    f"{item.baseline_count}->{item.current_count}",
                    f"{item.baseline_share_pct:.1f}%->{item.current_share_pct:.1f}%",
                    f"{b_nps}->{c_nps}",
                    d_nps,
                    _fmt_signed(item.nps_rate_effect, 2),
                    _fmt_signed(item.nps_mix_effect, 2),
                    _fmt_signed(item.nps_total_contribution, 2),
                    _fmt_p(item.nps_p_value, item.nps_significant),
                    "low-n" if item.low_sample else "",
                ]
            )
        rows.append(
            [
                "TOTAL",
                f"{comparison.baseline_summary.count}->{comparison.current_summary.count}",
                "100.0%->100.0%",
                f"{_fmt_signed(comparison.baseline_summary.nps)}->{_fmt_signed(comparison.current_summary.nps)}",
                _fmt_signed(comparison.nps_shift.delta),
                _fmt_signed(total_rate, 2),
                _fmt_signed(total_mix, 2),
                _fmt_signed(total_contrib, 2),
                _fmt_p(comparison.nps_shift.p_value, comparison.nps_shift.significant),
                "",
            ]
        )
        lines.append(_render_table(headers, rows, align, markdown=markdown))

    return "\n".join(lines)


def format_trends_section(trends: Sequence[TrendPoint], markdown: bool = False) -> str:
    """Format chronological period trend table."""
    lines: list[str] = []
    if markdown:
        lines.append("## Period Trends")
    else:
        lines.append("Period Trends")
        lines.append("-------------")

    if not trends:
        lines.append("No periods available.")
        return "\n".join(lines)

    ci_pct = int(round(trends[0].summary.nps_ci.confidence * 100))
    headers = [
        "Period",
        "N",
        "NPS",
        f"NPS {ci_pct}% CI",
        "dNPS",
        "p(NPS)",
        "CSAT%",
        f"CSAT {ci_pct}% CI",
        "Note",
    ]
    align = ("l", "r", "r", "r", "r", "r", "r", "r", "l")
    rows = []
    for pt in trends:
        s = pt.summary
        dnps = "-" if pt.nps_shift is None else _fmt_signed(pt.nps_shift.delta)
        pnps = (
            "-" if pt.nps_shift is None else _fmt_p(pt.nps_shift.p_value, pt.nps_shift.significant)
        )
        rows.append(
            [
                pt.period,
                str(s.count),
                _fmt_signed(s.nps),
                _fmt_ci(s.nps_ci, signed=True),
                dnps,
                pnps,
                f"{s.csat_pct:.1f}%",
                _fmt_ci(s.csat_ci),
                "low-n" if s.low_sample else "",
            ]
        )
    lines.append(_render_table(headers, rows, align, markdown=markdown))
    return "\n".join(lines)


def format_keywords_section(report: KeywordReport, markdown: bool = False) -> str:
    """Format keyword-vs-detractor lift ranking table."""
    lines: list[str] = []
    if markdown:
        lines.append("## Keyword Detractor Lift")
    else:
        lines.append("Keyword Detractor Lift")
        lines.append("----------------------")

    lines.append(
        f"Commented responses: {report.commented_responses} | "
        f"Baseline detractor rate: {report.baseline_detractor_rate_pct:.1f}% | "
        f"Baseline NPS: {_fmt_signed(report.baseline_nps)} | "
        f"Min mentions: {report.min_count}"
    )

    if not report.keywords:
        lines.append("No keywords met the minimum mention threshold.")
        return "\n".join(lines)

    ci_pct = int(round(report.keywords[0].detractor_rate_ci.confidence * 100))
    headers = [
        "Keyword",
        "Mentions",
        "Detractors",
        "Det Rate",
        f"Det {ci_pct}% CI",
        "Lift",
        "NPS(kw)",
        "dNPS",
        "p-value",
    ]
    align = ("l", "r", "r", "r", "r", "r", "r", "r", "r")
    rows = []
    for kw in report.keywords:
        rows.append(
            [
                kw.keyword,
                str(kw.mentions),
                str(kw.detractor_mentions),
                f"{kw.detractor_rate_pct:.1f}%",
                _fmt_ci(kw.detractor_rate_ci),
                f"{kw.lift:.2f}x",
                _fmt_signed(kw.nps_with_keyword),
                _fmt_signed(kw.nps_delta_vs_baseline),
                _fmt_p(kw.p_value, kw.significant),
            ]
        )
    lines.append(_render_table(headers, rows, align, markdown=markdown))
    return "\n".join(lines)


def format_full_report(report: AnalysisReport, output_format: str = "text") -> str:
    """Render an AnalysisReport as text, markdown, or JSON."""
    if output_format == "json":
        return json.dumps(report.to_dict(), indent=2)

    md = output_format == "markdown"
    sections = [
        format_summary_section(
            report.overall,
            report.segments,
            report.group_by,
            meta=report.meta,
            markdown=md,
        )
    ]
    if report.trends:
        sections.append(format_trends_section(report.trends, markdown=md))
    if report.comparison is not None:
        sections.append(format_comparison_section(report.comparison, markdown=md))
    if report.keywords is not None:
        sections.append(format_keywords_section(report.keywords, markdown=md))

    return "\n\n".join(sections)


def format_json(payload: Any) -> str:
    """Serialize any dataclass with to_dict() or raw dict to pretty JSON."""
    data = payload.to_dict() if hasattr(payload, "to_dict") else payload
    return json.dumps(data, indent=2)
