# nps-cohort-cli

Deterministic NPS and CSAT cohort analyzer for CSV, TSV, and JSONL survey exports. Computes exact Net Promoter Score (Promoters/Passives/Detractors), CSAT %, Wilson 95% confidence intervals, period-over-period shift significance, exact Kitagawa segment contribution attribution, and keyword-vs-detractor lift rankings using only the Python 3.10+ standard library.

## Why It Exists

Survey dashboards frequently report point estimates on small cohorts without uncertainty bounds, making a 4-response segment at +100 NPS look identical to a 400-response segment at +42 NPS. When overall NPS moves between periods, teams also struggle to separate real within-segment degradation from respondent mix shifts.

`nps-cohort-cli` solves both problems deterministically from raw survey exports:

- **Exact NPS and CSAT %** on standard 0-10 NPS scales, 1-5 CSAT scales, or datasets with a dedicated `csat` column.
- **Wilson confidence intervals** for CSAT %, Promoter/Detractor rates, keyword detractor rates, and a Wilson-Newcombe trinomial score interval for NPS so small or boundary segments (0% / 100%) never produce misleading zero-width bounds.
- **Period-over-period shift significance** using two-sample tests with z-scores, two-sided p-values, and delta confidence intervals.
- **Exact Kitagawa driver attribution** splitting every segment's impact on the overall delta into within-segment **rate effect** and volume **mix effect** (`sum(Rate + Mix) == overall delta`, including entering and exiting cohorts).
- **Keyword-vs-detractor lift rankings** over optional `comment` text using document-frequency tokenization (one vote per respondent), stopword filtering, optional bigrams, Wilson CIs, and two-proportion significance p-values.

## Architecture and Dataflow

```text
  CSV / TSV / JSONL / stdin
             |
             v
  +-----------------------+
  | loader.py             |  Parse timestamps, validate scores (0-10 or 1-5),
  |                       |  auto-detect dimensions (segment/plan/channel)
  +-----------------------+
             |
             v
  +-----------------------+     +------------------------------------------+
  | stats.py              | --> | analyzer.py                              |
  | - normal_ppf          |     | - summarize_records (NPS, CSAT, CIs)     |
  | - wilson_interval     |     | - analyze_segments (multi-column cohort) |
  | - nps_wilson_interval |     | - analyze_trends (day/week/month/qtr)    |
  | - compare_nps_shift   |     | - compare_periods (Kitagawa rate + mix)  |
  | - compare_prop_shift  |     | - analyze_keyword_lift (comment drivers) |
  +-----------------------+     +------------------------------------------+
                                                     |
                                                     v
                                    +-------------------------------+
                                    | formatter.py & cli.py         |
                                    | text tables | markdown | json |
                                    | exit codes: 0 ok, 1 err, 3 reg|
                                    +-------------------------------+
```

## Installation

Requires Python 3.10+. Zero third-party runtime dependencies.

```bash
pip install git+https://github.com/amanhammadK/nps-cohort-cli.git
```

Verify installation:

```bash
nps-cohort --help
```

## Expected Input Format

Accepts `.csv`, `.tsv`, `.jsonl` / `.ndjson`, or `-` (stdin). Columns are auto-detected or overridden with flags:

| Role | Default column names checked | Required |
| --- | --- | --- |
| Timestamp | `timestamp`, `created_at`, `submitted_at`, `date`, `responded_at` | Yes |
| Score | `score`, `nps_score`, `nps`, `rating` | Yes |
| Dimensions | Any remaining columns (e.g., `segment`, `plan`, `channel`, `region`) | No |
| Comment | `comment`, `feedback`, `verbatim`, `text`, `notes` | No |
| Dedicated CSAT | `csat`, `csat_score` | No |

Example CSV:

```csv
timestamp,score,plan,channel,comment
2026-01-10,10,enterprise,web,Fast onboarding and great support
2026-01-14,8,pro,web,Solid dashboard
2026-02-05,2,enterprise,web,Billing outage broke invoice sync
```

## Usage Examples

### Full Cohort Report

```bash
nps-cohort analyze surveys.csv --group-by plan --period month
```

Sample output:

```text
Overall Cohort Summary
======================
Source: surveys.csv | Scale: nps | CSAT threshold: >= 8
Responses: 120 | Mean score: 7.20 | Promoters: 62 (51.7%) | Passives: 10 (8.3%) | Detractors: 48 (40.0%)
NPS: +11.7 (95% Wilson CI [-4.9, +28.2]) | CSAT: 60.0% (95% Wilson CI [51.1, 68.3]%)

Segment Breakdown (plan)
Segment      N  Share  Prom%   Det%     NPS      NPS 95% CI   CSAT%    CSAT 95% CI  Note
----------  --  -----  -----  -----  ------  --------------  ------  -------------  -----
enterprise  80  66.7%  65.0%  35.0%   +30.0  [+10.5, +49.5]   65.0%   [54.1, 74.5]
pro         20  16.7%  50.0%   0.0%   +50.0  [+28.9, +71.1]  100.0%  [83.9, 100.0]  low-n
starter     20  16.7%   0.0% 100.0%  -100.0  [-100.0, -78.1]   0.0%    [0.0, 16.1]  low-n

Period Shift & Segment Attribution (2026-01 -> 2026-02)
-------------------------------------------------------
Sample sizes: 2026-01 n=60 -> 2026-02 n=60
NPS : 50.0 pts -> -26.7 pts (delta -76.7 pts, 95% CI [-102.7, -50.6] pts, z=-5.76, SIGNIFICANT (p=<0.0001*, alpha=0.05))
CSAT: 83.3 pp -> 36.7 pp (delta -46.7 pp, 95% CI [-60.3, -29.8] pp, z=-5.22, SIGNIFICANT (p=<0.0001*, alpha=0.05))

Kitagawa NPS Attribution by plan (Rate + Mix = Total Contribution)
Segment     N (B->C)     Share (B->C)     NPS (B->C)   Delta    Rate   Mix  Contrib   p-value  Note
----------  --------  ---------------  -------------  ------  ------  ----  -------  --------  -----
enterprise    40->40     66.7%->66.7%  +100.0->-40.0  -140.0  -93.33  0.00   -93.33  <0.0001*
pro           10->10     16.7%->16.7%    0.0->+100.0  +100.0  +16.67  0.00   +16.67  <0.0001*  low-n
starter       10->10     16.7%->16.7%  -100.0->-100.0    0.0    0.00  0.00     0.00    1.0000  low-n
TOTAL         60->60   100.0%->100.0%   +50.0->-26.7   -76.7  -76.67  0.00   -76.67  <0.0001*
```

### Compare Periods and Fail CI on Statistically Significant NPS Regression

```bash
nps-cohort compare surveys.csv --period month --group-by plan --fail-on-regression
```

Compare two separate export files or split a single export at a release date:

```bash
nps-cohort compare --baseline jan_surveys.jsonl --current feb_surveys.jsonl --group-by plan,channel
nps-cohort compare surveys.csv --split-date 2026-02-01 --output markdown
```

### Rank Comment Keywords by Detractor Lift

```bash
nps-cohort keywords surveys.csv --min-count 5 --bigrams --filter plan=enterprise --output json
```

### Chronological Trends from Stdin

```bash
cat surveys.csv | nps-cohort trends - --period week --output json
```

## Subcommand and Flag Reference

| Subcommand | Purpose | Key Subcommand Flags |
| --- | --- | --- |
| `summary <file>` | Overall NPS, CSAT %, Wilson CIs, and segment table | `--group-by COL[,COL]`, `--sort-by count\|nps\|csat\|name` |
| `compare [file]` | Period shift significance test and Kitagawa attribution | `--period day\|week\|month\|quarter`, `--split-date DATE`, `--baseline FILE --current FILE`, `--baseline-period P --current-period P`, `--group-by`, `--fail-on-regression` |
| `trends <file>` | Chronological time series with step-over-step shift tests | `--period day\|week\|month\|quarter` |
| `keywords <file>` | Keyword-vs-detractor lift rankings from comments | `--min-count N`, `--top K`, `--min-word-length N`, `--bigrams` |
| `analyze <file>` | Combined summary, segments, trends, shift attribution, and keywords | `--group-by`, `--period`, `--split-date`, `--min-keyword-count`, `--top-keywords`, `--bigrams`, `--fail-on-regression` |

### Common Flags (All Subcommands)

| Flag | Default | Description |
| --- | --- | --- |
| `--format` | `auto` | Force `csv`, `tsv`, or `jsonl` parsing |
| `--scale` | `auto` | Score scale: `nps` (0-10), `csat5` (1-5), or `auto` |
| `--csat-threshold` | `8` / `4` | Minimum score counted as satisfied for CSAT % |
| `--timestamp-col` | auto | Override timestamp column name |
| `--score-col` | auto | Override score column name |
| `--comment-col` | auto | Override comment column name |
| `--csat-col` | auto | Dedicated CSAT column name (when separate from NPS score) |
| `--filter COL=VAL` | none | Filter rows by exact dimension match (repeatable) |
| `--confidence` | `0.95` | Confidence level for Wilson intervals |
| `--alpha` | `0.05` | Significance threshold for hypothesis tests |
| `--min-sample` | `30` | Sample size below which cohorts are tagged `low-n` |
| `--strict` | off | Abort with exit code 1 if any row fails validation |
| `--output` | `text` | Render as `text`, `markdown`, or `json` |

### Exit Codes

| Code | Meaning |
| --- | --- |
| `0` | Analysis succeeded |
| `1` | Input, validation, or runtime error |
| `2` | Invalid CLI arguments |
| `3` | Significant NPS regression detected (`p < alpha`, `delta < 0`) with `--fail-on-regression` |

## Statistical Notes

- **Wilson Score Interval (CSAT %, Promoter %, Detractor %, Keyword Detractor Rate):** Exact closed-form Wilson interval with Acklam's inverse normal approximation (error `< 1.15e-9`). Always remains within `[0%, 100%]` and stays informative for small `n` and `0%` / `100%` edge cases.
- **NPS Confidence Interval:** Wilson-Newcombe trinomial score interval over mutually exclusive `(Promoter, Passive, Detractor)` counts incorporating the negative multinomial covariance `Cov(p_P, p_D) = -p_P * p_D / n`. Matches exact asymptotic multinomial variance at large `n` while preventing zero-width bounds at small `n`.
- **Kitagawa Decomposition:** For each cohort `g` with shares `w1, w2` and metrics `m1, m2`, `rate_effect = 0.5 * (w1 + w2) * (m2 - m1)` and `mix_effect = (w2 - w1) * (0.5 * (m1 + m2) - M_bar)` where `M_bar = 0.5 * (M1 + M2)`. Entering and exiting segments contribute purely through `mix_effect` so total contributions always sum exactly to `M2 - M1`.

## Development and Testing

```bash
pip install -e . pytest ruff
ruff format --check src tests
ruff check src tests
pytest -q
```

## License

MIT License. See [LICENSE](LICENSE).
