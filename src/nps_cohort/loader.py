"""CSV and JSONL survey data ingestion and normalization."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from nps_cohort.models import LoadResult, SurveyRecord, ValidationIssue

DEFAULT_DIMENSION_CANDIDATES = ("segment", "plan", "channel", "region", "tier", "cohort")
TIMESTAMP_FALLBACKS = ("timestamp", "created_at", "submitted_at", "date", "responded_at")
SCORE_FALLBACKS = ("score", "nps_score", "nps", "rating")
COMMENT_FALLBACKS = ("comment", "feedback", "verbatim", "text", "notes")
CSAT_FALLBACKS = ("csat", "csat_score")


class DataLoadError(ValueError):
    """Raised when survey data cannot be read or fails strict validation."""


def parse_timestamp(raw: Any) -> datetime:
    """Parse ISO-8601 dates/timestamps, common date formats, or Unix epoch seconds."""
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
    if isinstance(raw, (int, float)):
        return datetime.fromtimestamp(float(raw), tz=timezone.utc)

    text = str(raw).strip()
    if not text:
        raise ValueError("empty timestamp")

    # Numeric string epoch
    try:
        numeric = float(text)
    except ValueError:
        numeric = None
    if numeric is not None and numeric > 1e8:
        if numeric > 1e12:
            numeric /= 1000.0
        return datetime.fromtimestamp(numeric, tz=timezone.utc)

    iso_candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        dt = datetime.fromisoformat(iso_candidate)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass

    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y/%m/%d",
        "%Y/%m/%d %H:%M:%S",
        "%m/%d/%Y",
    ):
        try:
            dt = datetime.strptime(text, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue

    raise ValueError(f"unparseable timestamp: {text!r}")


def _detect_format(path: str, explicit_format: str | None) -> str:
    if explicit_format and explicit_format != "auto":
        if explicit_format not in {"csv", "tsv", "jsonl"}:
            raise DataLoadError(f"Unsupported format: {explicit_format!r}")
        return explicit_format

    lower = path.lower()
    if lower.endswith((".jsonl", ".ndjson", ".json")):
        return "jsonl"
    if lower.endswith(".tsv"):
        return "tsv"
    return "csv"


def _resolve_column(
    available: set[str],
    requested: str | None,
    fallbacks: tuple[str, ...],
    required: bool,
    label: str,
) -> str | None:
    if requested:
        if requested in available:
            return requested
        if required:
            cols = ", ".join(sorted(available)) or "(none)"
            raise DataLoadError(f"Required {label} column {requested!r} not found. Columns: {cols}")
        return None

    for candidate in fallbacks:
        if candidate in available:
            return candidate
    if required:
        cols = ", ".join(sorted(available)) or "(none)"
        raise DataLoadError(
            f"Could not locate {label} column (tried {', '.join(fallbacks)}). Columns: {cols}"
        )
    return None


def _parse_float(value: Any, field_name: str) -> float:
    if value is None:
        raise ValueError(f"missing {field_name}")
    if isinstance(value, bool):
        raise ValueError(f"invalid {field_name}: boolean")
    text = str(value).strip()
    if not text:
        raise ValueError(f"empty {field_name}")
    try:
        parsed = float(text)
    except ValueError as exc:
        raise ValueError(f"non-numeric {field_name}: {text!r}") from exc
    if parsed != parsed:  # NaN check
        raise ValueError(f"NaN {field_name}")
    return parsed


def _iter_raw_rows(text: str, fmt: str) -> tuple[list[tuple[int, dict[str, Any]]], list[str]]:
    if fmt in {"csv", "tsv"}:
        delimiter = "\t" if fmt == "tsv" else ","
        stream = io.StringIO(text)
        reader = csv.DictReader(stream, delimiter=delimiter)
        if not reader.fieldnames:
            return [], []
        fieldnames = [name.strip() for name in reader.fieldnames if name is not None]
        rows: list[tuple[int, dict[str, Any]]] = []
        for idx, raw_row in enumerate(reader, start=2):
            cleaned = {
                k.strip(): v for k, v in raw_row.items() if k is not None and k.strip() != ""
            }
            if all((v is None or str(v).strip() == "") for v in cleaned.values()):
                continue
            rows.append((idx, cleaned))
        return rows, fieldnames

    # JSONL / NDJSON
    rows = []
    fieldnames_seen: list[str] = []
    seen_set: set[str] = set()
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            rows.append((line_no, {"__json_error__": str(exc)}))
            continue
        if not isinstance(obj, dict):
            rows.append((line_no, {"__json_error__": "JSON line must be an object"}))
            continue
        for key in obj:
            if key not in seen_set:
                seen_set.add(key)
                fieldnames_seen.append(key)
        rows.append((line_no, obj))
    return rows, fieldnames_seen


def load_survey_text(
    text: str,
    *,
    source: str = "<memory>",
    fmt: str = "csv",
    timestamp_col: str | None = None,
    score_col: str | None = None,
    comment_col: str | None = None,
    csat_col: str | None = None,
    scale: str = "auto",
    csat_threshold: float | None = None,
    strict: bool = False,
) -> LoadResult:
    """Parse CSV, TSV, or JSONL survey text into validated SurveyRecord objects."""
    if scale not in {"auto", "nps", "csat5"}:
        raise DataLoadError(f"Unsupported scale {scale!r}. Expected 'auto', 'nps', or 'csat5'.")

    raw_rows, fieldnames = _iter_raw_rows(text, fmt)
    if not raw_rows:
        raise DataLoadError(f"No survey records found in {source}")

    available = set(fieldnames)
    ts_key = _resolve_column(available, timestamp_col, TIMESTAMP_FALLBACKS, True, "timestamp")
    score_key = _resolve_column(available, score_col, SCORE_FALLBACKS, True, "score")
    comment_key = _resolve_column(available, comment_col, COMMENT_FALLBACKS, False, "comment")
    csat_key = _resolve_column(available, csat_col, CSAT_FALLBACKS, False, "csat")

    assert ts_key is not None and score_key is not None

    reserved = {ts_key, score_key}
    if comment_key:
        reserved.add(comment_key)
    if csat_key:
        reserved.add(csat_key)

    dim_cols = tuple(col for col in fieldnames if col not in reserved)

    # First pass: parse raw records before finalizing auto scale detection
    preliminary: list[tuple[int, datetime, float, float | None, dict[str, str], str]] = []
    issues: list[ValidationIssue] = []

    for row_num, row in raw_rows:
        if "__json_error__" in row:
            issues.append(ValidationIssue(row_num, f"invalid JSON: {row['__json_error__']}"))
            continue
        try:
            ts = parse_timestamp(row.get(ts_key))
            score = _parse_float(row.get(score_key), score_key)
            csat_val: float | None = None
            if csat_key and row.get(csat_key) not in (None, ""):
                csat_val = _parse_float(row.get(csat_key), csat_key)
        except ValueError as exc:
            issues.append(ValidationIssue(row_num, str(exc)))
            continue

        dims: dict[str, str] = {}
        for col in dim_cols:
            raw_val = row.get(col)
            dims[col] = (
                "unknown" if raw_val is None or str(raw_val).strip() == "" else str(raw_val).strip()
            )

        raw_comment = row.get(comment_key) if comment_key else ""
        comment = "" if raw_comment is None else str(raw_comment).strip()
        preliminary.append((row_num, ts, score, csat_val, dims, comment))

    if strict and issues:
        first = issues[0]
        raise DataLoadError(
            f"Strict validation failed with {len(issues)} error(s); "
            f"first at line {first.row_number}: {first.reason}"
        )

    if not preliminary:
        raise DataLoadError(f"All rows in {source} failed validation ({len(issues)} skipped)")

    # Determine scale
    resolved_scale = scale
    if resolved_scale == "auto":
        scores = [item[2] for item in preliminary]
        resolved_scale = "csat5" if max(scores) <= 5.0 and min(scores) >= 1.0 else "nps"

    min_score, max_score = (1.0, 5.0) if resolved_scale == "csat5" else (0.0, 10.0)

    records: list[SurveyRecord] = []
    for row_num, ts, score, csat_val, dims, comment in preliminary:
        if score < min_score or score > max_score:
            msg = (
                f"score {score:g} out of range "
                f"[{min_score:g}, {max_score:g}] for scale {resolved_scale}"
            )
            issues.append(ValidationIssue(row_num, msg))
            continue
        records.append(
            SurveyRecord(
                timestamp=ts,
                score=score,
                dimensions=dims,
                comment=comment,
                csat_score=csat_val,
                row_number=row_num,
            )
        )

    if strict and issues:
        first = issues[0]
        raise DataLoadError(
            f"Strict validation failed with {len(issues)} error(s); "
            f"first at line {first.row_number}: {first.reason}"
        )

    if not records:
        raise DataLoadError(f"No valid survey records remained in {source} after range checks")

    if csat_threshold is not None:
        resolved_csat_threshold = csat_threshold
    elif csat_key is not None:
        csat_values = [r.csat_score for r in records if r.csat_score is not None]
        resolved_csat_threshold = 4.0 if csat_values and max(csat_values) <= 5.0 else 8.0
    else:
        resolved_csat_threshold = 4.0 if resolved_scale == "csat5" else 8.0

    records.sort(key=lambda r: (r.timestamp, r.row_number))
    return LoadResult(
        records=records,
        source=source,
        detected_format=fmt,
        scale=resolved_scale,
        csat_threshold=resolved_csat_threshold,
        available_dimensions=dim_cols,
        skipped_rows=issues,
    )


def load_survey_file(
    path: str | Path,
    *,
    fmt: str = "auto",
    timestamp_col: str | None = None,
    score_col: str | None = None,
    comment_col: str | None = None,
    csat_col: str | None = None,
    scale: str = "auto",
    csat_threshold: float | None = None,
    strict: bool = False,
) -> LoadResult:
    """Load survey records from a CSV, TSV, or JSONL file path."""
    path_obj = Path(path)
    if not path_obj.exists():
        raise DataLoadError(f"Input file not found: {path_obj}")
    if path_obj.is_dir():
        raise DataLoadError(f"Input path is a directory, expected file: {path_obj}")

    detected = _detect_format(str(path_obj), fmt)
    text = path_obj.read_text(encoding="utf-8-sig")
    return load_survey_text(
        text,
        source=str(path_obj),
        fmt=detected,
        timestamp_col=timestamp_col,
        score_col=score_col,
        comment_col=comment_col,
        csat_col=csat_col,
        scale=scale,
        csat_threshold=csat_threshold,
        strict=strict,
    )


def pick_default_group_by(available_dimensions: tuple[str, ...]) -> tuple[str, ...]:
    """Select the most natural default cohort dimension when --group-by is omitted."""
    for candidate in DEFAULT_DIMENSION_CANDIDATES:
        if candidate in available_dimensions:
            return (candidate,)
    if available_dimensions:
        return (available_dimensions[0],)
    return ()
