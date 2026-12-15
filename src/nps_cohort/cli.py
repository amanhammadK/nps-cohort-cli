"""Command-line interface for nps-cohort-cli."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from nps_cohort import __version__
from nps_cohort.analyzer import (
    analyze_keyword_lift,
    analyze_segments,
    analyze_trends,
    bucket_by_period,
    build_analysis_report,
    compare_periods,
    split_by_date,
    summarize_records,
)
from nps_cohort.formatter import (
    format_comparison_section,
    format_full_report,
    format_json,
    format_keywords_section,
    format_summary_section,
    format_trends_section,
)
from nps_cohort.loader import (
    DataLoadError,
    load_survey_file,
    load_survey_text,
    parse_timestamp,
    pick_default_group_by,
)
from nps_cohort.models import LoadResult, SurveyRecord

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_REGRESSION = 3


def _add_common_input_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--format",
        choices=("auto", "csv", "tsv", "jsonl"),
        default="auto",
        help="Input file format (default: auto-detected by extension).",
    )
    parser.add_argument(
        "--timestamp-col",
        default=None,
        help="Override timestamp column name (default: auto-detect).",
    )
    parser.add_argument(
        "--score-col",
        default=None,
        help="Override score column name (default: auto-detect).",
    )
    parser.add_argument(
        "--comment-col",
        default=None,
        help="Override comment column name (default: auto-detect).",
    )
    parser.add_argument(
        "--csat-col",
        default=None,
        help="Optional dedicated CSAT column name.",
    )
    parser.add_argument(
        "--scale",
        choices=("auto", "nps", "csat5"),
        default="auto",
        help="Score scale: 0-10 NPS, 1-5 CSAT, or auto-detect (default: auto).",
    )
    parser.add_argument(
        "--csat-threshold",
        type=float,
        default=None,
        help="Minimum score counted as satisfied for CSAT %% (default: 8 for 0-10, 4 for 1-5).",
    )
    parser.add_argument(
        "--filter",
        dest="filters",
        action="append",
        default=[],
        metavar="COL=VALUE",
        help="Filter rows by exact dimension match (repeatable).",
    )
    parser.add_argument(
        "--confidence",
        type=float,
        default=0.95,
        help="Confidence level for Wilson intervals (default: 0.95).",
    )
    parser.add_argument(
        "--alpha",
        type=float,
        default=0.05,
        help="Significance level alpha for hypothesis tests (default: 0.05).",
    )
    parser.add_argument(
        "--min-sample",
        type=int,
        default=30,
        help="Sample size threshold below which segments are flagged low-n (default: 30).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail immediately if any row has a missing or malformed value.",
    )
    parser.add_argument(
        "--output",
        choices=("text", "json", "markdown"),
        default="text",
        help="Output format (default: text).",
    )


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level argparse parser with all subcommands."""
    parser = argparse.ArgumentParser(
        prog="nps-cohort",
        description=(
            "Deterministic NPS and CSAT cohort analyzer computing Net Promoter Score, "
            "Wilson confidence intervals, period deltas, segment attribution, and "
            "keyword detractor lift."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command", required=True)

    # summary
    p_summary = subparsers.add_parser(
        "summary",
        help="Compute overall NPS, CSAT %%, Wilson CIs, and segment breakdowns.",
    )
    p_summary.add_argument("input", help="Path to CSV/TSV/JSONL survey file (or '-' for stdin).")
    p_summary.add_argument(
        "--group-by",
        default=None,
        help="Comma-separated cohort columns (e.g. segment, plan, or plan,channel).",
    )
    p_summary.add_argument(
        "--sort-by",
        choices=("count", "nps", "csat", "name"),
        default="count",
        help="Sort order for segment table (default: count).",
    )
    _add_common_input_args(p_summary)

    # compare
    p_compare = subparsers.add_parser(
        "compare",
        help="Compare two periods with significance tests and Kitagawa segment attribution.",
    )
    p_compare.add_argument(
        "input",
        nargs="?",
        default=None,
        help=(
            "Single survey file split by --period or --split-date "
            "(omit when using --baseline/--current)."
        ),
    )
    p_compare.add_argument(
        "--baseline",
        default=None,
        help="Baseline survey file (use together with --current).",
    )
    p_compare.add_argument(
        "--current",
        default=None,
        help="Current survey file (use together with --baseline).",
    )
    p_compare.add_argument(
        "--period",
        choices=("day", "week", "month", "quarter"),
        default="month",
        help="Period granularity when comparing the latest two buckets (default: month).",
    )
    p_compare.add_argument(
        "--baseline-period",
        default=None,
        help="Explicit baseline bucket label (e.g. 2026-01 or 2026-Q1).",
    )
    p_compare.add_argument(
        "--current-period",
        default=None,
        help="Explicit current bucket label (e.g. 2026-02 or 2026-Q2).",
    )
    p_compare.add_argument(
        "--split-date",
        default=None,
        help="ISO date/timestamp dividing baseline (< date) and current (>= date).",
    )
    p_compare.add_argument(
        "--group-by",
        default=None,
        help="Comma-separated cohort columns for Kitagawa driver attribution.",
    )
    p_compare.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="Exit with code 3 if overall NPS drops with p < alpha.",
    )
    _add_common_input_args(p_compare)

    # trends
    p_trends = subparsers.add_parser(
        "trends",
        help="Compute chronological cohort metrics and step-over-step shift significance.",
    )
    p_trends.add_argument("input", help="Path to CSV/TSV/JSONL survey file (or '-' for stdin).")
    p_trends.add_argument(
        "--period",
        choices=("day", "week", "month", "quarter"),
        default="month",
        help="Time bucket granularity (default: month).",
    )
    _add_common_input_args(p_trends)

    # keywords
    p_keywords = subparsers.add_parser(
        "keywords",
        help="Rank survey comment keywords by detractor lift and NPS impact.",
    )
    p_keywords.add_argument("input", help="Path to CSV/TSV/JSONL survey file (or '-' for stdin).")
    p_keywords.add_argument(
        "--min-count",
        type=int,
        default=3,
        help="Minimum comment mentions required to rank a keyword (default: 3).",
    )
    p_keywords.add_argument(
        "--top",
        type=int,
        default=15,
        help="Maximum number of keywords to display (default: 15).",
    )
    p_keywords.add_argument(
        "--min-word-length",
        type=int,
        default=3,
        help="Minimum character length for keyword tokens (default: 3).",
    )
    p_keywords.add_argument(
        "--bigrams",
        action="store_true",
        help="Include two-word phrases alongside single keywords.",
    )
    _add_common_input_args(p_keywords)

    # analyze (all-in-one)
    p_analyze = subparsers.add_parser(
        "analyze",
        help="Run full report: summary, segments, trends, latest shift attribution, and keywords.",
    )
    p_analyze.add_argument("input", help="Path to CSV/TSV/JSONL survey file (or '-' for stdin).")
    p_analyze.add_argument(
        "--group-by",
        default=None,
        help="Comma-separated cohort columns (default: auto-detect segment/plan/channel).",
    )
    p_analyze.add_argument(
        "--period",
        choices=("day", "week", "month", "quarter"),
        default="month",
        help="Time bucket granularity for trends and latest shift comparison (default: month).",
    )
    p_analyze.add_argument(
        "--split-date",
        default=None,
        help="Optional ISO split date for baseline vs current comparison.",
    )
    p_analyze.add_argument(
        "--min-keyword-count",
        type=int,
        default=3,
        help="Minimum comment mentions required to rank a keyword (default: 3).",
    )
    p_analyze.add_argument(
        "--top-keywords",
        type=int,
        default=15,
        help="Maximum number of keywords to display (default: 15).",
    )
    p_analyze.add_argument(
        "--bigrams",
        action="store_true",
        help="Include two-word phrases in keyword lift rankings.",
    )
    p_analyze.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="Exit with code 3 if the latest period shows a statistically significant NPS drop.",
    )
    _add_common_input_args(p_analyze)

    return parser


def _load_source(path: str, args: argparse.Namespace) -> LoadResult:
    if path == "-":
        raw = sys.stdin.read()
        fmt = "csv" if args.format == "auto" else args.format
        return load_survey_text(
            raw,
            source="<stdin>",
            fmt=fmt,
            timestamp_col=args.timestamp_col,
            score_col=args.score_col,
            comment_col=args.comment_col,
            csat_col=args.csat_col,
            scale=args.scale,
            csat_threshold=args.csat_threshold,
            strict=args.strict,
        )
    return load_survey_file(
        path,
        fmt=args.format,
        timestamp_col=args.timestamp_col,
        score_col=args.score_col,
        comment_col=args.comment_col,
        csat_col=args.csat_col,
        scale=args.scale,
        csat_threshold=args.csat_threshold,
        strict=args.strict,
    )


def _apply_filters(
    records: list[SurveyRecord],
    filters: Sequence[str],
) -> list[SurveyRecord]:
    if not filters:
        return records
    parsed_filters: list[tuple[str, str]] = []
    for expr in filters:
        if "=" not in expr:
            raise ValueError(f"Invalid --filter expression {expr!r}. Expected COL=VALUE.")
        col, val = expr.split("=", 1)
        col = col.strip()
        val = val.strip()
        if not col:
            raise ValueError(f"Invalid --filter expression {expr!r}: empty column name.")
        parsed_filters.append((col, val))

    matched = [
        rec
        for rec in records
        if all(rec.dimensions.get(col, "unknown") == val for col, val in parsed_filters)
    ]
    if not matched:
        raise ValueError(f"No survey records matched filter(s): {', '.join(filters)}")
    return matched


def _resolve_group_by(
    requested: str | None,
    available_dimensions: tuple[str, ...],
) -> tuple[str, ...]:
    if requested is None:
        return pick_default_group_by(available_dimensions)
    cols = tuple(part.strip() for part in requested.split(",") if part.strip())
    if not cols:
        return ()
    missing = [col for col in cols if col not in available_dimensions]
    if missing:
        avail = ", ".join(available_dimensions) or "(none)"
        raise ValueError(
            f"Unknown --group-by column(s): {', '.join(missing)}. Available dimensions: {avail}"
        )
    return cols


def _validate_stat_params(args: argparse.Namespace) -> None:
    if not 0.0 < args.confidence < 1.0:
        raise ValueError(f"--confidence must be strictly between 0 and 1, got {args.confidence}")
    if not 0.0 < args.alpha < 1.0:
        raise ValueError(f"--alpha must be strictly between 0 and 1, got {args.alpha}")
    if args.min_sample < 1:
        raise ValueError(f"--min-sample must be >= 1, got {args.min_sample}")


def _cmd_summary(args: argparse.Namespace) -> int:
    loaded = _load_source(args.input, args)
    records = _apply_filters(loaded.records, args.filters)
    group_by = _resolve_group_by(args.group_by, loaded.available_dimensions)

    overall = summarize_records(
        records,
        scale=loaded.scale,
        csat_threshold=loaded.csat_threshold,
        confidence=args.confidence,
        min_sample=args.min_sample,
    )
    segments = analyze_segments(
        records,
        group_by,
        scale=loaded.scale,
        csat_threshold=loaded.csat_threshold,
        confidence=args.confidence,
        min_sample=args.min_sample,
        sort_by=args.sort_by,
    )

    if args.output == "json":
        payload = {
            "meta": loaded.to_dict(),
            "group_by": list(group_by),
            "overall": overall.to_dict(),
            "segments": [s.to_dict() for s in segments],
        }
        print(format_json(payload))
    else:
        print(
            format_summary_section(
                overall,
                segments,
                group_by,
                meta=loaded.to_dict(),
                markdown=(args.output == "markdown"),
            )
        )
    return EXIT_OK


def _cmd_compare(args: argparse.Namespace) -> int:
    if args.baseline or args.current:
        if not (args.baseline and args.current):
            raise ValueError("Both --baseline and --current must be provided together.")
        base_loaded = _load_source(args.baseline, args)
        curr_loaded = _load_source(args.current, args)
        base_records = _apply_filters(base_loaded.records, args.filters)
        curr_records = _apply_filters(curr_loaded.records, args.filters)
        shared_dims = tuple(
            col
            for col in base_loaded.available_dimensions
            if col in curr_loaded.available_dimensions
        )
        group_by = _resolve_group_by(args.group_by, shared_dims)
        comparison = compare_periods(
            base_records,
            curr_records,
            baseline_label=args.baseline,
            current_label=args.current,
            group_by=group_by,
            scale=base_loaded.scale,
            csat_threshold=base_loaded.csat_threshold,
            confidence=args.confidence,
            alpha=args.alpha,
            min_sample=args.min_sample,
        )
    else:
        if not args.input:
            raise ValueError("Provide an input file or both --baseline and --current.")
        loaded = _load_source(args.input, args)
        records = _apply_filters(loaded.records, args.filters)
        group_by = _resolve_group_by(args.group_by, loaded.available_dimensions)

        if args.split_date:
            split_dt = parse_timestamp(args.split_date)
            base_records, curr_records = split_by_date(records, split_dt)
            if not base_records or not curr_records:
                raise ValueError(
                    f"Split date {args.split_date!r} produced an empty baseline or current cohort "
                    f"(baseline={len(base_records)}, current={len(curr_records)})."
                )
            base_label = f"<{split_dt.strftime('%Y-%m-%d')}"
            curr_label = f">={split_dt.strftime('%Y-%m-%d')}"
        else:
            buckets = bucket_by_period(records, period=args.period)
            bucket_map = dict(buckets)
            if args.baseline_period or args.current_period:
                if not (args.baseline_period and args.current_period):
                    raise ValueError(
                        "Provide both --baseline-period and --current-period together."
                    )
                if args.baseline_period not in bucket_map:
                    raise ValueError(
                        f"Baseline period {args.baseline_period!r} not found. "
                        f"Available: {', '.join(bucket_map)}"
                    )
                if args.current_period not in bucket_map:
                    raise ValueError(
                        f"Current period {args.current_period!r} not found. "
                        f"Available: {', '.join(bucket_map)}"
                    )
                base_label = args.baseline_period
                curr_label = args.current_period
                base_records = bucket_map[base_label]
                curr_records = bucket_map[curr_label]
            else:
                if len(buckets) < 2:
                    raise ValueError(
                        f"Need at least 2 {args.period} buckets to compare; found {len(buckets)}. "
                        "Use --split-date or a finer --period."
                    )
                base_label, base_records = buckets[-2]
                curr_label, curr_records = buckets[-1]

        comparison = compare_periods(
            base_records,
            curr_records,
            baseline_label=base_label,
            current_label=curr_label,
            group_by=group_by,
            scale=loaded.scale,
            csat_threshold=loaded.csat_threshold,
            confidence=args.confidence,
            alpha=args.alpha,
            min_sample=args.min_sample,
        )

    if args.output == "json":
        print(format_json(comparison))
    else:
        print(format_comparison_section(comparison, markdown=(args.output == "markdown")))

    if (
        args.fail_on_regression
        and comparison.nps_shift.significant
        and comparison.nps_shift.delta < 0
    ):
        return EXIT_REGRESSION
    return EXIT_OK


def _cmd_trends(args: argparse.Namespace) -> int:
    loaded = _load_source(args.input, args)
    records = _apply_filters(loaded.records, args.filters)
    trends = analyze_trends(
        records,
        period=args.period,
        scale=loaded.scale,
        csat_threshold=loaded.csat_threshold,
        confidence=args.confidence,
        alpha=args.alpha,
        min_sample=args.min_sample,
    )
    if args.output == "json":
        payload = {
            "meta": loaded.to_dict(),
            "period": args.period,
            "trends": [pt.to_dict() for pt in trends],
        }
        print(format_json(payload))
    else:
        print(format_trends_section(trends, markdown=(args.output == "markdown")))
    return EXIT_OK


def _cmd_keywords(args: argparse.Namespace) -> int:
    loaded = _load_source(args.input, args)
    records = _apply_filters(loaded.records, args.filters)
    report = analyze_keyword_lift(
        records,
        scale=loaded.scale,
        min_count=args.min_count,
        top_k=args.top,
        include_bigrams=args.bigrams,
        min_word_length=args.min_word_length,
        confidence=args.confidence,
        alpha=args.alpha,
    )
    if args.output == "json":
        print(format_json(report))
    else:
        print(format_keywords_section(report, markdown=(args.output == "markdown")))
    return EXIT_OK


def _cmd_analyze(args: argparse.Namespace) -> int:
    loaded = _load_source(args.input, args)
    records = _apply_filters(loaded.records, args.filters)
    group_by = _resolve_group_by(args.group_by, loaded.available_dimensions)
    split_dt = parse_timestamp(args.split_date) if args.split_date else None

    report = build_analysis_report(
        records,
        meta=loaded.to_dict(),
        group_by=group_by,
        period=args.period,
        split_date=split_dt,
        scale=loaded.scale,
        csat_threshold=loaded.csat_threshold,
        confidence=args.confidence,
        alpha=args.alpha,
        min_sample=args.min_sample,
        min_keyword_count=args.min_keyword_count,
        top_keywords=args.top_keywords,
        include_bigrams=args.bigrams,
    )
    print(format_full_report(report, output_format=args.output))

    if (
        args.fail_on_regression
        and report.comparison is not None
        and report.comparison.nps_shift.significant
        and report.comparison.nps_shift.delta < 0
    ):
        return EXIT_REGRESSION
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        _validate_stat_params(args)
        if args.command == "summary":
            return _cmd_summary(args)
        if args.command == "compare":
            return _cmd_compare(args)
        if args.command == "trends":
            return _cmd_trends(args)
        if args.command == "keywords":
            return _cmd_keywords(args)
        if args.command == "analyze":
            return _cmd_analyze(args)
        parser.error(f"Unknown command: {args.command}")
    except (DataLoadError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR

    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
