# -*- coding: utf-8 -*-
"""One-off / resumable backfill of all datasets (full mode).

Runs each dataset's full update with per-chunk checkpoints under
data/.checkpoints, so a killed or failed run resumes where it left
off. Datasets run smallest-first; goods (KA0130, ~87 chunks) last.

Usage:
  PYTHONPATH=<kshstatinfo>/src python scripts/backfill.py \
      [--datasets goods_monthly,...] [--workers 3] [--no-refresh]
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import update_dataset  # noqa: E402

ORDER = ["mnb_eur_huf", "gdp_quarterly", "price_goods_ke",
         "price_services_sg", "services_quarterly",
         "services_annual_cross", "goods_monthly"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datasets", default=",".join(ORDER))
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--no-refresh", action="store_true",
                        help="skip member-inventory refresh in full mode")
    parser.add_argument("--checkpoint-dir",
                        default=os.path.join(update_dataset.REPO_ROOT,
                                             "data", ".checkpoints"))
    args = parser.parse_args()
    failures = []
    for dataset_id in args.datasets.split(","):
        dataset_id = dataset_id.strip()
        print(f"=== backfill {dataset_id} ===", flush=True)
        try:
            summary = update_dataset.update(
                dataset_id, "full", checkpoint_dir=args.checkpoint_dir,
                workers=args.workers,
                refresh_inventory=False if args.no_refresh else None)
            print(summary, flush=True)
        except Exception as exc:
            print(f"FAILED {dataset_id}: {type(exc).__name__}: {exc}",
                  file=sys.stderr, flush=True)
            failures.append(dataset_id)
    if failures:
        print(f"failures: {failures} (rerun to resume from checkpoints)",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
