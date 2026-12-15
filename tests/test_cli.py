"""End-to-end CLI tests for nps-cohort."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from nps_cohort.cli import EXIT_ERROR, EXIT_OK, EXIT_REGRESSION, main


def _write_sample_csv(path: Path) -> Path:
    lines = ["timestamp,score,plan,channel,comment"]
    # Month 1 (2026-01): 60 responses, healthy NPS
    for i in range(40):
        lines.append(
            f"2026-01-{(i % 28) + 1:02d},10,enterprise,web,Fast onboarding and great support"
        )
    for i in range(10):
        lines.append(f"2026-01-{(i % 28) + 1:02d},8,pro,web,Solid dashboard")
    for i in range(10):
        lines.append(f"2026-01-{(i % 28) + 1:02d},5,starter,mobile,Occasional lag")

    # Month 2 (2026-02): 60 responses, enterprise drops sharply due to billing/outage
    for i in range(12):
        lines.append(f"2026-02-{(i % 28) + 1:02d},10,enterprise,web,Reliable API")
    for i in range(28):
        lines.append(
            f"2026-02-{(i % 28) + 1:02d},2,enterprise,web,Billing outage broke invoice sync"
        )
    for i in range(10):
        lines.append(f"2026-02-{(i % 28) + 1:02d},9,pro,web,Great export tools")
    for i in range(10):
        lines.append(f"2026-02-{(i % 28) + 1:02d},5,starter,mobile,Slow mobile sync")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_cli_summary_json_and_filter(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    csv_path = _write_sample_csv(tmp_path / "surveys.csv")

    code = main(["summary", str(csv_path), "--group-by", "plan", "--output", "json"])
    assert code == EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["overall"]["count"] == 120
    assert {seg["segment"] for seg in payload["segments"]} == {"enterprise", "pro", "starter"}

    # Filtered summary
    code = main(["summary", str(csv_path), "--filter", "plan=pro", "--output", "json"])
    assert code == EXIT_OK
    filtered = json.loads(capsys.readouterr().out)
    assert filtered["overall"]["count"] == 20


def test_cli_compare_regression_exit_code_and_attribution(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path = _write_sample_csv(tmp_path / "surveys.csv")

    code = main(
        [
            "compare",
            str(csv_path),
            "--period",
            "month",
            "--group-by",
            "plan",
            "--output",
            "json",
            "--fail-on-regression",
        ]
    )
    assert code == EXIT_REGRESSION
    payload = json.loads(capsys.readouterr().out)
    assert payload["baseline_label"] == "2026-01"
    assert payload["current_label"] == "2026-02"
    assert payload["nps_shift"]["significant"] is True
    assert payload["nps_shift"]["delta"] < 0
    total_contrib = sum(item["nps_total_contribution"] for item in payload["attribution"])
    assert total_contrib == pytest.approx(payload["nps_shift"]["delta"], abs=1e-3)


def test_cli_compare_two_files_and_split_date(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base_file = tmp_path / "jan.csv"
    curr_file = tmp_path / "feb.csv"
    base_file.write_text(
        "timestamp,score,segment\n2026-01-01,10,pro\n2026-01-02,9,pro\n2026-01-03,8,smb\n",
        encoding="utf-8",
    )
    curr_file.write_text(
        "timestamp,score,segment\n2026-02-01,10,pro\n2026-02-02,9,pro\n2026-02-03,9,smb\n",
        encoding="utf-8",
    )

    code = main(["compare", "--baseline", str(base_file), "--current", str(curr_file)])
    assert code == EXIT_OK
    out = capsys.readouterr().out
    assert "Kitagawa NPS Attribution" in out

    # Single file split-date
    csv_path = _write_sample_csv(tmp_path / "surveys.csv")
    code = main(["compare", str(csv_path), "--split-date", "2026-02-01", "--output", "markdown"])
    assert code == EXIT_OK
    md = capsys.readouterr().out
    assert "## Period Shift & Segment Attribution" in md
    assert "| TOTAL" in md
    assert "-76.67" in md


def test_cli_trends_keywords_and_analyze_full(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path = _write_sample_csv(tmp_path / "surveys.csv")

    assert main(["trends", str(csv_path), "--period", "month"]) == EXIT_OK
    trends_out = capsys.readouterr().out
    assert "2026-01" in trends_out and "2026-02" in trends_out

    assert main(["keywords", str(csv_path), "--min-count", "5", "--output", "json"]) == EXIT_OK
    kw_payload = json.loads(capsys.readouterr().out)
    top_terms = [item["keyword"] for item in kw_payload["keywords"][:5]]
    assert "billing" in top_terms or "outage" in top_terms

    assert main(["analyze", str(csv_path), "--group-by", "plan", "--output", "text"]) == EXIT_OK
    full_out = capsys.readouterr().out
    assert "Overall Cohort Summary" in full_out
    assert "Period Trends" in full_out
    assert "Kitagawa NPS Attribution" in full_out
    assert "Keyword Detractor Lift" in full_out


def test_cli_stdin_and_error_exit_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sample_stdin = "timestamp,score,segment\n2026-01-01,10,web\n2026-01-02,2,web\n"
    monkeypatch.setattr("sys.stdin", io.StringIO(sample_stdin))
    code = main(["summary", "-", "--output", "json"])
    assert code == EXIT_OK
    data = json.loads(capsys.readouterr().out)
    assert data["overall"]["nps"] == pytest.approx(0.0)

    # Non-existent file -> exit 1
    code = main(["summary", str(tmp_path / "missing.csv")])
    assert code == EXIT_ERROR
    assert "error:" in capsys.readouterr().err

    # Unknown group-by column -> exit 1
    csv_path = _write_sample_csv(tmp_path / "surveys.csv")
    code = main(["summary", str(csv_path), "--group-by", "nonexistent_col"])
    assert code == EXIT_ERROR
    assert "Unknown --group-by" in capsys.readouterr().err

    # Invalid confidence parameter -> exit 1
    code = main(["summary", str(csv_path), "--confidence", "1.5"])
    assert code == EXIT_ERROR
    assert "--confidence" in capsys.readouterr().err


def test_cli_explicit_periods_and_bigrams(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path = _write_sample_csv(tmp_path / "surveys.csv")

    code = main(
        [
            "compare",
            str(csv_path),
            "--baseline-period",
            "2026-01",
            "--current-period",
            "2026-02",
            "--group-by",
            "plan,channel",
            "--output",
            "json",
        ]
    )
    assert code == EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["group_by"] == ["plan", "channel"]
    assert any(item["segment"] == "enterprise | web" for item in payload["attribution"])

    code = main(
        [
            "keywords",
            str(csv_path),
            "--min-count",
            "5",
            "--bigrams",
            "--output",
            "json",
        ]
    )
    assert code == EXIT_OK
    kw_data = json.loads(capsys.readouterr().out)
    keywords = {item["keyword"] for item in kw_data["keywords"]}
    assert "billing outage" in keywords


def test_cli_help_all_subcommands(capsys: pytest.CaptureFixture[str]) -> None:
    for argv in (
        ["--help"],
        ["summary", "--help"],
        ["compare", "--help"],
        ["trends", "--help"],
        ["keywords", "--help"],
        ["analyze", "--help"],
    ):
        with pytest.raises(SystemExit) as exc_info:
            main(argv)
        assert exc_info.value.code == 0
        assert "usage: nps-cohort" in capsys.readouterr().out
