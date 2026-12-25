#!/usr/bin/env python3
"""Run the full Step 1 audit pipeline end-to-end.

Usage:
  .venv/bin/python scripts/audit/run_all.py           # Run local analysis only (uses cached downloads)
  .venv/bin/python scripts/audit/run_all.py --network # Also run remote inspection & downloads
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = sys.executable


def run_step(script: str) -> None:
    print(f"\n=== Running {script} ===", flush=True)
    res = subprocess.run([PY, str(HERE / script)], check=False)
    if res.returncode != 0:
        sys.exit(res.returncode)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--network",
        action="store_true",
        help="Include remote metadata inspection, downloads, image sampling, and NASA POWER call",
    )
    args = parser.parse_args()

    if args.network:
        run_step("01_inspect_remote.py")
        run_step("02_fetch_audit_data.py")

    run_step("03_audit_fip_tables.py")
    run_step("03b_audit_extras.py")

    if args.network:
        run_step("04_sample_fip_images.py")
        run_step("05_audit_nasa_power.py")

    print("\nAll requested Step 1 audit scripts completed successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
