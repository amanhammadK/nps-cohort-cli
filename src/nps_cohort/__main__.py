"""Allow running the CLI via `python -m nps_cohort`."""

from nps_cohort.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
