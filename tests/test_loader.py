"""Unit tests for CSV, TSV, and JSONL ingestion and validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from nps_cohort.loader import DataLoadError, load_survey_file, load_survey_text, parse_timestamp


def test_parse_timestamp_formats() -> None:
    assert parse_timestamp("2026-01-15").strftime("%Y-%m-%d") == "2026-01-15"
    assert parse_timestamp("2026-01-15T14:30:00Z").hour == 14
    assert parse_timestamp("2026/02/03 08:15:00").month == 2
    assert parse_timestamp(1736899200).year == 2025

    with pytest.raises(ValueError):
        parse_timestamp("not-a-date")


def test_load_csv_lenient_and_strict() -> None:
    csv_text = (
        "timestamp,score,plan,channel,comment\n"
        "2026-01-10,10,pro,web,Fast onboarding and great docs\n"
        "2026-01-11,not-a-number,pro,web,Broken row\n"
        "2026-01-12,15,enterprise,email,Out of range score\n"
        "2026-01-13,4,,mobile,Billing invoice failed\n"
    )
    loaded = load_survey_text(csv_text, fmt="csv")
    assert loaded.scale == "nps"
    assert loaded.csat_threshold == 8.0
    assert len(loaded.records) == 2
    assert len(loaded.skipped_rows) == 2
    assert loaded.records[1].dimensions["plan"] == "unknown"
    assert loaded.records[1].dimensions["channel"] == "mobile"

    with pytest.raises(DataLoadError, match="Strict validation failed"):
        load_survey_text(csv_text, fmt="csv", strict=True)


def test_load_jsonl_with_auto_csat5_and_dedicated_csat_col(tmp_path: Path) -> None:
    jsonl_path = tmp_path / "csat.jsonl"
    rows = [
        {"created_at": "2026-01-01T10:00:00Z", "rating": 5, "segment": "smb", "feedback": "great"},
        {"created_at": "2026-01-02T10:00:00Z", "rating": 4, "segment": "smb", "feedback": "good"},
        {"created_at": "2026-01-03T10:00:00Z", "rating": 2, "segment": "ent", "feedback": "slow"},
    ]
    jsonl_path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")

    loaded = load_survey_file(jsonl_path)
    assert loaded.detected_format == "jsonl"
    assert loaded.scale == "csat5"
    assert loaded.csat_threshold == 4.0
    assert len(loaded.records) == 3

    # Dedicated CSAT column alongside 0-10 NPS score
    mixed_csv = (
        "timestamp,score,csat,segment\n2026-01-01,9,5,pro\n2026-01-02,7,4,pro\n2026-01-03,3,2,pro\n"
    )
    mixed = load_survey_text(mixed_csv, fmt="csv")
    assert mixed.scale == "nps"
    assert mixed.csat_threshold == 4.0
    assert [r.csat_score for r in mixed.records] == [5.0, 4.0, 2.0]


def test_load_errors_missing_file_and_columns(tmp_path: Path) -> None:
    with pytest.raises(DataLoadError, match="not found"):
        load_survey_file(tmp_path / "does_not_exist.csv")

    with pytest.raises(DataLoadError, match="directory"):
        load_survey_file(tmp_path)

    with pytest.raises(DataLoadError, match="Could not locate score column"):
        load_survey_text("timestamp,plan\n2026-01-01,pro\n", fmt="csv")

    with pytest.raises(DataLoadError, match="No survey records found"):
        load_survey_text("timestamp,score\n", fmt="csv")
