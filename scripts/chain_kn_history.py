# -*- coding: utf-8 -*-
"""Chain KA0110+KA0120 to replace the COMEXT goods history.

One-off (resumable) validation + segment build, Márton 2026-12-13.
Scrapes checkpointed under data/.checkpoints/kn_chain:
  - stored history KA0110 2010-01..2014-12 + KA0120 2015-01..2021-12
    (full partner x KN2 cross, via fetchers.fetch_goods_history);
  - aggregate overlap probes: KA0110 2015 (vs KA0120 stored),
    KA0120 2022-01..2025-07 (vs KA0130 stored segment).
Compares overlaps at total/KN2/partner level and the new history
against the outgoing COMEXT segment (totals/KN2/partners). Writes
data/reference/kn_chain_validation.json (evidence, cited in
Módszertan/README) and the segment parquet to the checkpoint dir.
Whole-run retry loop: checkpointed chunks are skipped on relaunch,
so a proxy/site failure resumes instead of restarting (watchdog).

Usage: PYTHONPATH=<kshstatinfo>/src python scripts/chain_kn_history.py
           [--workers 3] [--attempts 12]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd  # noqa: E402

from src import datasets  # noqa: E402
import _fetch as fetch  # noqa: E402
import fetchers  # noqa: E402

ROOT = datasets.repo_root()
CHECKPOINT_DIR = os.path.join(ROOT, "data", ".checkpoints")


def _agg(frame, keys):
    return (frame.groupby(keys, observed=True).value_eur.sum()
            .rename("value").reset_index())


def _compare(label, left, right, keys):
    """left = newer/authoritative, right = older/outgoing."""
    merged = left.merge(right, on=keys, how="outer",
                        suffixes=("_new", "_old")).fillna(0)
    merged["diff"] = merged.value_new - merged.value_old
    denom = merged.value_old.abs().replace(0, pd.NA)
    merged["rel"] = merged["diff"] / denom
    total_new = float(merged.value_new.sum())
    total_old = float(merged.value_old.sum())
    worst = merged.reindex(
        merged["rel"].abs().sort_values(ascending=False).index).head(5)
    facts = {
        "label": label,
        "keys": int(len(merged)),
        "total_new_eur": total_new,
        "total_old_eur": total_old,
        "total_rel_diff": (total_new - total_old) / total_old
        if total_old else None,
        "max_abs_rel_diff": float(merged["rel"].abs().max())
        if len(merged) else None,
        "median_abs_rel_diff": float(merged["rel"].abs().median())
        if len(merged) else None,
        "keys_only_new": int(((merged.value_old == 0)
                              & (merged.value_new != 0)).sum()),
        "keys_only_old": int(((merged.value_new == 0)
                              & (merged.value_old != 0)).sum()),
        "worst": [{k: (float(v) if isinstance(v, float) else str(v))
                   for k, v in row.items()}
                  for row in worst.to_dict("records")],
    }
    fetch.log(f"compare {label}: total rel diff "
              f"{facts['total_rel_diff']:+.4%}, max key rel diff "
              f"{facts['max_abs_rel_diff']:.4%}")
    return facts


def _stored_totals(frame):
    """World total / KN2 / partner aggregates from a stored frame.

    Stored frames drop partner TOTAL/EU/HU; partner product-TOTAL
    rows sum to the world total, chapter cells sum to KN2 totals.
    """
    total = _agg(frame[frame["product"] == "TOTAL"], ["month", "flow"])
    kn2 = _agg(frame[frame["product"] != "TOTAL"],
               ["month", "flow", "product"])
    partner = _agg(frame[frame["product"] == "TOTAL"],
                   ["month", "flow", "partner"])
    return total, kn2, partner


def _probe_totals(frame):
    total = _agg(frame[(frame.partner == "TOTAL")
                       & (frame["product"] == "TOTAL")],
                 ["month", "flow"])
    kn2 = _agg(frame[(frame.partner == "TOTAL")
                     & (frame["product"] != "TOTAL")],
               ["month", "flow", "product"])
    partner = _agg(frame[(frame["product"] == "TOTAL")
                         & (~frame.partner.isin(["TOTAL", "EU", "HU"]))],
                   ["month", "flow", "partner"])
    return total, kn2, partner


def run(workers):
    checkpoint = fetch.CheckpointStore(CHECKPOINT_DIR, "kn_chain")
    history, info = fetchers.fetch_goods_history(
        checkpoint=checkpoint, workers=workers)
    fetch.log(f"history segment: {len(history)} rows")

    overlap_2015 = fetchers.fetch_goods_totals(
        "KA0110", list(datasets.iter_months(201501, 201512)),
        checkpoint=checkpoint, workers=workers)
    overlap_2022 = fetchers.fetch_goods_totals(
        "KA0120", list(datasets.iter_months(202201, 202507)),
        checkpoint=checkpoint, workers=workers)

    goods = pd.read_parquet(datasets.dataset_path("goods_monthly"))
    for frame in (history, goods):
        for column in ("partner", "product", "source"):
            frame[column] = frame[column].astype(str)

    comparisons = []
    # KA0110 (old) vs KA0120 (new, stored) over 2015.
    new = _stored_totals(history[(history.month >= 201501)
                                 & (history.month <= 201512)])
    old = _probe_totals(overlap_2015)
    for label, keys, a, b in (
            ("KA0120 vs KA0110 2015 total", ["month", "flow"],
             new[0], old[0]),
            ("KA0120 vs KA0110 2015 KN2", ["month", "flow", "product"],
             new[1], old[1]),
            ("KA0120 vs KA0110 2015 partner", ["month", "flow", "partner"],
             new[2], old[2])):
        comparisons.append(_compare(label, a, b, keys))
    # KA0130 (new, stored) vs KA0120 (old) over 2022-01..2025-07.
    new = _stored_totals(goods[(goods.month >= 202201)
                               & (goods.month <= 202507)])
    old = _probe_totals(overlap_2022)
    for label, keys, a, b in (
            ("KA0130 vs KA0120 2022-2025 total", ["month", "flow"],
             new[0], old[0]),
            ("KA0130 vs KA0120 2022-2025 KN2",
             ["month", "flow", "product"], new[1], old[1]),
            ("KA0130 vs KA0120 2022-2025 partner",
             ["month", "flow", "partner"], new[2], old[2])):
        comparisons.append(_compare(label, a, b, keys))
    # New KSH history vs outgoing COMEXT segment 2010-2021.
    comext = goods[goods.source == "COMEXT"]
    if len(comext):
        new = _stored_totals(history)
        old = _stored_totals(comext)
        for label, keys, a, b in (
                ("KSH chain vs COMEXT 2010-2021 total",
                 ["month", "flow"], new[0], old[0]),
                ("KSH chain vs COMEXT 2010-2021 KN2",
                 ["month", "flow", "product"], new[1], old[1]),
                ("KSH chain vs COMEXT 2010-2021 partner",
                 ["month", "flow", "partner"], new[2], old[2])):
            comparisons.append(_compare(label, a, b, keys))
        # Annual totals by flow for the methodology note.
        annual = {}
        for name, frame in (("ksh_chain", history), ("comext", comext)):
            totals = frame[frame["product"] == "TOTAL"].copy()
            totals["year"] = totals.month // 100
            annual[name] = {
                f"{int(y)}-{int(f)}": float(v) for (y, f), v in
                totals.groupby(["year", "flow"], observed=True)
                .value_eur.sum().items()}
    else:
        annual = {}

    evidence = {
        "generated": datasets.now_budapest_iso(),
        "segments": [
            {"cube": cube, "months": [datasets.month_str(first),
                                      datasets.month_str(last)]}
            for cube, first, last in fetchers.GOODS_CHAIN]
        + [{"cube": "KA0130", "months": ["2022-01", "latest"]}],
        "history_rows": int(len(history)),
        "history_partners": int(history.partner.nunique()),
        "history_products": int(history["product"].nunique()),
        "segment_validation": info["validation"],
        "unknown_members": info["unknown_members"],
        "comparisons": comparisons,
        "annual_totals_eur": annual,
    }
    out = os.path.join(datasets.reference_dir(),
                       "kn_chain_validation.json")
    datasets.atomic_write_json(out, evidence)
    segment_path = os.path.join(CHECKPOINT_DIR, "kn_chain",
                                "history_segment.parquet")
    history.to_parquet(segment_path, engine="pyarrow",
                       compression="zstd", index=False)
    fetch.log(f"evidence -> {out}; segment -> {segment_path}")
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--attempts", type=int, default=12)
    args = parser.parse_args()
    for attempt in range(1, args.attempts + 1):
        try:
            evidence = run(args.workers)
            print(json.dumps(
                {c["label"]: c["total_rel_diff"]
                 for c in evidence["comparisons"]}, indent=2))
            return 0
        except Exception as exc:
            fetch.log(f"attempt {attempt}/{args.attempts} failed: "
                      f"{type(exc).__name__}: {exc}; checkpointed "
                      "chunks resume on relaunch")
            if attempt == args.attempts:
                raise
            time.sleep(60)
    return 1


if __name__ == "__main__":
    sys.exit(main())
