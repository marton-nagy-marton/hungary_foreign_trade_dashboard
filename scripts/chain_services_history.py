# -*- coding: utf-8 -*-
"""Chain services partner history (Márton 2026-12-13).

Quarterly partner marginal: KDA22 (to 2019Q4) stored to 2018Q4,
KDA42 from 2019Q1.  Annual partner x category cross: KDA02_W
(2017-2019) stored 2017-2018, KDA32_W from 2019.  Newer table
wins overlaps; overlap years (2019 both) are probed and compared
at total/partner/category level.  EU-27 fixed composition:
derived EU27 rows (26 member-country sum) are (re)built for every
period; published EU-28/EU-27 aggregates are never used for the
EU/non-EU split.  Writes data/reference/services_chain_validation
.json and rebuilt services parquet + vintage records.

Usage: PYTHONPATH=<kshstatinfo>/src python scripts/chain_services_history.py
           [--workers 4] [--attempts 12]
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


def _compare(label, new, old, keys):
    merged = new.merge(old, on=keys, how="outer",
                       suffixes=("_new", "_old")).fillna(0)
    merged["diff"] = merged.value_new - merged.value_old
    denom = merged.value_old.abs().replace(0, pd.NA)
    merged["rel"] = merged["diff"] / denom
    total_new, total_old = float(merged.value_new.sum()), float(
        merged.value_old.sum())
    facts = {
        "label": label, "keys": int(len(merged)),
        "total_new_eur": total_new, "total_old_eur": total_old,
        "total_rel_diff": (total_new - total_old) / total_old
        if total_old else None,
        "max_abs_rel_diff": float(merged["rel"].abs().max())
        if len(merged) else None,
        "median_abs_rel_diff": float(merged["rel"].abs().median())
        if len(merged) else None,
    }
    fetch.log(f"compare {label}: total rel diff "
              f"{facts['total_rel_diff']:+.4%}, median key "
              f"{facts['median_abs_rel_diff']:.4%}")
    return facts


def _agg(frame, keys):
    return (frame.groupby(keys, observed=True).value_eur.sum()
            .rename("value").reset_index())


def _probe_partner_quarterly(cube, quarters, checkpoint, workers):
    """Partner marginal for explicit quarters from one cube."""
    inv = fetch.inventory_members(cube)
    partners = inv[inv.dimension_name.str.startswith(
        "Külker")].member_code.tolist()
    members = [fetch.period_member_quarter(q) for q in quarters]
    chunks = [fetch.Chunk(
        chunk_id=f"svc_probe_{cube}_{members[0]}_{members[-1]}",
        cube=cube, rows=[partners],
        columns=[members, fetchers.FLOW_CODES, ["KDBA313"]])]
    raw = fetch.fetch_chunks(chunks, checkpoint=checkpoint,
                             workers=workers)
    tidy, _ = fetchers._services_tidy(
        list(raw.values())[0], "Q", "quarter", {
            "partner": (lambda v: str(v).startswith("K271_"),
                        fetchers._services_partner_transform)})
    tidy = tidy[tidy.value_eur.notna() & (tidy.value_eur != 0)]
    tidy["source"] = f"KSH:{cube}"
    return tidy


def _probe_annual(cube, years, checkpoint, workers):
    inv = fetch.inventory_members(cube)
    partners = inv[inv.dimension_name.str.startswith(
        "Külker")].member_code.tolist()
    categories = inv[inv.dimension_name.str.startswith(
        "Szolgáltatás")].member_code.tolist()
    block = [str(y) for y in years]
    chunks = [fetch.Chunk(
        chunk_id=f"svc_probe_{cube}_{block[0]}_{block[-1]}",
        cube=cube, rows=[partners, categories],
        columns=[block, fetchers.FLOW_CODES, ["KDBA313"]])]
    raw = fetch.fetch_chunks(chunks, checkpoint=checkpoint,
                             workers=workers)
    tidy, _ = fetchers._services_tidy(
        list(raw.values())[0], "Y", "year", {
            "partner": (lambda v: str(v).startswith("K271_"),
                        fetchers._services_partner_transform),
            "category": (lambda v: str(v).startswith("K98_"),
                         fetchers._ebops_transform)})
    tidy = tidy[tidy.value_eur.notna() & (tidy.value_eur != 0)]
    tidy["source"] = f"KSH:{cube}"
    return tidy


def _write_dataset(dataset_id, frame, coverage_start, latest,
                   validation, unknowns):
    facts = datasets.validate_frame(dataset_id, frame)
    validation = {**validation, **facts}
    datasets.reconciliation_gate(dataset_id, validation)
    content_hash = datasets.write_parquet_atomic(
        frame, datasets.dataset_path(dataset_id))
    record = datasets.build_vintage(
        dataset_id, coverage_start=coverage_start,
        coverage_end=latest, latest_period=latest,
        row_count=int(len(frame)), content_hash=content_hash,
        provisional_periods=[], unknown_members=unknowns,
        validation=validation, status="ok", missed_release=None)
    datasets.atomic_write_json(datasets.vintage_path(dataset_id), record)
    fetch.log(f"{dataset_id}: {len(frame)} rows -> {latest}")


def run(workers):
    checkpoint = fetch.CheckpointStore(CHECKPOINT_DIR, "svc_chain")
    comparisons = []

    # --- Quarterly partner chain -------------------------------------
    existing_q = pd.read_parquet(
        datasets.dataset_path("services_quarterly"))
    for col in ("partner", "category", "source"):
        existing_q[col] = existing_q[col].astype(object)
    latest_q = int(existing_q.quarter.max())
    quarters = list(datasets.iter_quarters(20101, latest_q))
    fresh_q, info_q = fetchers.fetch_services_quarterly(
        quarters, checkpoint=fetch.CheckpointStore(
            CHECKPOINT_DIR, "services_quarterly"), workers=workers)
    # Overlap 2019: KDA22 probe vs stored KDA42.
    probe22 = _probe_partner_quarterly(
        "KDA22", list(datasets.iter_quarters(20191, 20194)),
        checkpoint, workers)
    stored42 = fresh_q[(fresh_q.source == "KSH:KDA42")
                       & (fresh_q.quarter <= 20194)]
    for label, keys, new, old in (
            ("KDA42 vs KDA22 2019 total", ["quarter", "flow"],
             _agg(stored42[stored42.partner == "TOTAL"], ["quarter", "flow"]),
             _agg(probe22[probe22.partner == "TOTAL"], ["quarter", "flow"])),
            ("KDA42 vs KDA22 2019 partner", ["quarter", "flow", "partner"],
             _agg(stored42, ["quarter", "flow", "partner"]),
             _agg(probe22, ["quarter", "flow", "partner"]))):
        comparisons.append(_compare(label, new, old, keys))
    # EU27 derived vs published B6 (2019+) / D1 EU-28 (2010-2018):
    # evidence for the fixed-composition choice.
    partner_rows = fresh_q[fresh_q.category.isna()]
    for label, code, subset in (
            ("EU27 derived vs B6 published 2019-2025", "B6",
             partner_rows[partner_rows.quarter >= 20191]),
            ("EU27 derived vs D1 EU-28 published 2010-2018", "D1",
             partner_rows[partner_rows.quarter < 20191])):
        comparisons.append(_compare(
            label,
            _agg(subset[subset.partner == "EU27"], ["quarter", "flow"]),
            _agg(subset[subset.partner == code], ["quarter", "flow"]),
            ["quarter", "flow"]))

    # --- Annual cross chain ------------------------------------------
    existing_a = pd.read_parquet(
        datasets.dataset_path("services_annual_cross"))
    latest_y = int(existing_a.year.max())
    years = list(range(2017, latest_y + 1))
    fresh_a, info_a = fetchers.fetch_services_annual(
        years, checkpoint=fetch.CheckpointStore(
            CHECKPOINT_DIR, "services_annual_cross"), workers=workers)
    probe02 = _probe_annual("KDA02_W", [2019], checkpoint, workers)
    stored32 = fresh_a[(fresh_a.source == "KSH:KDA32_W")
                       & (fresh_a.year == 2019)]
    for label, keys, new, old in (
            ("KDA32_W vs KDA02_W 2019 total", ["year", "flow"],
             _agg(stored32[(stored32.partner == "TOTAL")
                           & (stored32.category == "TOTAL")],
                  ["year", "flow"]),
             _agg(probe02[(probe02.partner == "TOTAL")
                          & (probe02.category == "TOTAL")],
                  ["year", "flow"])),
            ("KDA32_W vs KDA02_W 2019 partner", ["year", "flow", "partner"],
             _agg(stored32[stored32.category == "TOTAL"],
                  ["year", "flow", "partner"]),
             _agg(probe02[probe02.category == "TOTAL"],
                  ["year", "flow", "partner"])),
            ("KDA32_W vs KDA02_W 2019 category",
             ["year", "flow", "category"],
             _agg(stored32[stored32.partner == "TOTAL"],
                  ["year", "flow", "category"]),
             _agg(probe02[probe02.partner == "TOTAL"],
                  ["year", "flow", "category"]))):
        comparisons.append(_compare(label, new, old, keys))

    evidence = {
        "generated": datasets.now_budapest_iso(),
        "segments": [
            {"cube": "KDA22", "quarters": ["2010Q1", "2018Q4"]},
            {"cube": "KDA42", "quarters": ["2019Q1", "latest"]},
            {"cube": "KDA02_W", "years": [2017, 2018]},
            {"cube": "KDA32_W", "years": [2019, "latest"]}],
        "eu27_fixed_composition": fetchers.EU27_MEMBER_CODES,
        "comparisons": comparisons,
        "quarterly_rows": int(len(fresh_q)),
        "annual_rows": int(len(fresh_a)),
    }
    out = os.path.join(datasets.reference_dir(),
                       "services_chain_validation.json")
    datasets.atomic_write_json(out, evidence)
    fetch.log(f"evidence -> {out}")

    _write_dataset(
        "services_quarterly", fresh_q, "2010Q1",
        datasets.quarter_str(latest_q),
        {**info_q["validation"],
         "services_chain_comparisons": comparisons[:4]},
        info_q["unknown_members"])
    _write_dataset(
        "services_annual_cross", fresh_a, "2017", str(latest_y),
        {**info_a["validation"],
         "services_chain_comparisons": comparisons[4:]},
        info_a["unknown_members"])
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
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
