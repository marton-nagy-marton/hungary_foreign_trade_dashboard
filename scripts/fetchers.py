# -*- coding: utf-8 -*-
"""Per-dataset Statinfo fetch + transform + reconciliation.

Each fetcher returns (frame, info) where info carries validation
facts, unknown members (allow_unknown policy: kept + flagged), latest
period and coverage for the vintage record. Frames are ready to merge
with the existing dataset (trailing-window overwrite) or to store
directly (full rebuild). Nothing here writes dataset files.
"""

from __future__ import annotations

import os
import re
import sys
from datetime import date

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src import datasets  # noqa: E402
from src.reference import (  # noqa: E402
    CONTINENT_MEMBERS, PARTNER_ALIASES_SERVICES)
from src import mnb as mnb_client  # noqa: E402
import _fetch as fetch  # noqa: E402

FLOW_CODES = ["K70_1", "K70_2"]  # 1=import, 2=export (all trade cubes)


def _parse_values(series):
    """Numeric values, tolerating Hungarian decimal-comma strings.

    kshstatinfo >= 0.8.2 parses these in the Print export; this keeps
    checkpointed raw frames and older package versions usable.
    """
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce")
    cleaned = (series.astype("string").str.replace("[ \u00a0]", "",
                                                   regex=True)
               .str.replace(r"\.(?=\d{3}(,|$))", "", regex=True)
               .str.replace(",", ".", regex=False))
    return pd.to_numeric(cleaned, errors="coerce")


def _flow_of(code):
    return int(str(code).rsplit("_", 1)[1])


def _period_column(frame, freq):
    def predicate(value):
        parsed = fetch.parse_period_member(value)
        return parsed is not None and parsed[0] == freq
    return fetch.find_code_column(frame, predicate, "period")


def _tidy(frame, *, period_freq, period_name, dimensions):
    """Long frame -> tidy columns.

    dimensions: {output_name: (predicate, transform)} matched against
    *_code columns by member-code pattern.
    """
    period_col = _period_column(frame, period_freq)
    out = pd.DataFrame({
        period_name: [fetch.parse_period_member(c)[1]
                      for c in frame[period_col]],
        "value": _parse_values(frame["value"]),
    })
    raw_columns = {}
    for name, (predicate, transform) in dimensions.items():
        column = fetch.find_code_column(frame, predicate, name)
        raw_columns[name] = column
        out[name] = [transform(str(c)) for c in frame[column]]
    return out, raw_columns


def discover_latest(cube, rows, columns_template, candidates):
    """First candidate period (descending) that exists in the cube.

    columns_template(period_member) -> columns spec; the spec must
    include a known period alongside the candidate so the level's
    dimension is pinned under allow_unknown=True. A not-yet-published
    period surfaces as the site's "cube structure changed" error;
    anything else is a real failure and propagates.
    """
    from kshstatinfo import get_data

    for candidate in candidates:
        try:
            frame = get_data(cube, rows=rows,
                             columns=columns_template(candidate),
                             format="long", allow_unknown=True,
                             retries=1, timeout=120)
        except Exception as exc:
            if "szerkezete megváltozott" in str(exc):
                fetch.log(f"{cube} period {candidate} not yet available")
                continue
            raise
        values = pd.to_numeric(frame["value"], errors="coerce")
        period_col = fetch.find_code_column(
            frame, lambda v: fetch.parse_period_member(v) is not None,
            "period")
        present = frame.loc[values.notna(), period_col].astype(str)
        if candidate in set(present):
            return candidate
        fetch.log(f"{cube} period {candidate} present but empty")
    return None


# ---------------------------------------------------------------------------
# Goods KN tables (KA0110/KA0120/KA0130 chain)
# ---------------------------------------------------------------------------

def goods_member_lists(cube="KA0130", data_dir=None):
    frame = fetch.inventory_members(cube, data_dir=data_dir)
    partners = frame[frame.dimension_name.str.startswith("Feladó")]
    products = frame[(frame.dimension_name.str.startswith("Termék"))
                     & ((frame.depth == "1")
                        | (frame.member_code == "K921A01_TOTAL"))]
    return (partners.member_code.tolist(),
            products.member_code.tolist())


def fetch_goods(months, *, cube="KA0130", checkpoint=None, workers=1,
                data_dir=None):
    """KN-cube partner x KN2 x month EUR for the given YYYYMM months.

    Works for the chained KN tables KA0110 (2008-2015), KA0120
    (2015-2025-07) and KA0130 (2022-): identical partner/KN2/flow/EUR
    structure (verified 2026-12-13). Returns (stored_frame, info).
    Partner TOTAL/EU/HU rows are fetched for reconciliation, then
    dropped from the stored frame.
    """
    partners, products = goods_member_lists(cube, data_dir)
    known_partners = {r["ksh_code"] for r in
                      fetch.read_reference_csv("partners_goods.csv")}
    known_products = {r["ksh_code"] for r in
                      fetch.read_reference_csv("products_kn2.csv")}
    month_members = [fetch.period_member_month(m) for m in months]
    # Partner quarters x month triples: 65 x 98 x 3 x 2 flows =
    # ~38k cells (under the 40k rendered-cell limit). Chunk size
    # maximised 2026-12-13: per-chunk fixed overhead through the
    # egress proxy is ~70-90 s regardless of cell count (a 6k-cell
    # probe chunk took 77 s, a 17k-cell chunk 78-146 s), so fewer,
    # fuller chunks are far faster overall; transport failures
    # retry whole-chunk from checkpoint either way.
    partner_blocks = [partners[i::4] for i in range(4)]
    month_pairs = [month_members[i:i + 3]
                   for i in range(0, len(month_members), 3)]
    if month_pairs and len(month_pairs[-1]) < 3 and len(months) >= 3:
        # Pad the trailing block with predecessors (known member
        # pinning + overlap is de-duplicated on merge).
        month_pairs[-1] = month_members[-3:]
    chunks = []
    for bi, block in enumerate(partner_blocks):
        for pair in month_pairs:
            chunks.append(fetch.Chunk(
                chunk_id=f"goods_{cube}_p{bi}_{pair[0]}_{pair[-1]}",
                cube=cube,
                rows=[block, products],
                columns=[pair, FLOW_CODES, ["KAAC115"]]))
    raw = fetch.fetch_chunks(chunks, checkpoint=checkpoint,
                             workers=workers, data_dir=data_dir)
    frames, unknowns = [], []
    for frame in raw.values():
        tidy, raw_cols = _tidy(
            frame, period_freq="M", period_name="month", dimensions={
                "partner": (lambda v: str(v).startswith("K27"),
                            lambda c: "TOTAL" if c == "K27A004_TOTAL"
                            else c.removeprefix("K27_")),
                "product": (lambda v: str(v).startswith(("K921", "K132")),
                            lambda c: "TOTAL" if c == "K921A01_TOTAL"
                            else c.removeprefix("K921_")),
                "flow": (lambda v: str(v).startswith("K70_"), _flow_of),
            })
        unknowns += fetch.unknown_members(
            frame, raw_cols["partner"], known_partners, "goods partner")
        unknowns += fetch.unknown_members(
            frame, raw_cols["product"], known_products, "goods product")
        frames.append(tidy)
    data = pd.concat(frames, ignore_index=True)
    data = data[data.month.isin(months)].drop_duplicates(
        ["month", "partner", "product", "flow"])
    data = data.rename(columns={"value": "value_eur"})
    data["source"] = f"KSH:{cube}"

    validation = _goods_reconciliation(data)
    stored = data[~data.partner.isin(["TOTAL", "EU", "HU"])].copy()
    stored = stored[stored.value_eur.notna() & (stored.value_eur != 0)]
    stored = _finalise(stored, "goods_monthly")
    info = {"validation": validation,
            "unknown_members": _dedupe_unknowns(unknowns),
            "fetched_months": [datasets.month_str(m) for m in months]}
    return stored, info


# Chained KN history replacing the COMEXT segment (Márton
# 2026-12-13): KA0110 covers 2008-2015, KA0120 2015-2025-07,
# KA0130 2022-. Identical partner (259 incl. TOTAL), KN2 (97
# chapters + TOTAL), flow and EUR-indicator structure in all three
# (inventory-verified). Newer table wins in overlaps: KA0120 from
# 2015-01, KA0130 from 2022-01. Historical tables are static; only
# KA0130 is re-pulled by updates (full mode re-chains everything).
GOODS_CHAIN = [  # (cube, first month, last month) stored segment
    ("KA0110", 201001, 201412),
    ("KA0120", 201501, 202112),
]


def fetch_goods_history(*, checkpoint=None, workers=1, data_dir=None):
    """2010-01..2021-12 goods from KA0110+KA0120 (COMEXT replacement).

    Returns (stored_frame, info) with per-segment reconciliation.
    """
    frames, validation, unknowns = [], {}, []
    for cube, first, last in GOODS_CHAIN:
        months = list(datasets.iter_months(first, last))
        frame, info = fetch_goods(
            months, cube=cube, checkpoint=checkpoint,
            workers=workers, data_dir=data_dir)
        frames.append(frame)
        validation[cube] = info["validation"]
        unknowns += info["unknown_members"]
        fetch.log(f"goods history {cube}: {len(frame)} rows, "
                  f"{datasets.month_str(first)}.."
                  f"{datasets.month_str(last)}")
    data = pd.concat(frames, ignore_index=True)
    stored = _finalise(data, "goods_monthly")
    return stored, {"validation": {"kn_chain_segments": validation},
                    "unknown_members": _dedupe_unknowns(unknowns)}


def fetch_goods_totals(cube, months, *, checkpoint=None, workers=1,
                       data_dir=None):
    """Aggregate-only probe: world KN2 totals + partner totals.

    For overlap validation between chained tables without scraping
    the full partner x KN2 cross again. Returns tidy frame with
    partner/product/flow/month/value_eur (one of partner/product
    is TOTAL in every row).
    """
    partners, products = goods_member_lists(cube, data_dir)
    month_members = [fetch.period_member_month(m) for m in months]
    chunks = []
    for i in range(0, len(month_members), 12):
        block = month_members[i:i + 12]
        chunks.append(fetch.Chunk(
            chunk_id=f"goods_totals_{cube}_{block[0]}_{block[-1]}",
            cube=cube, rows=[["K27A004_TOTAL"], products],
            columns=[block, FLOW_CODES, ["KAAC115"]]))
        chunks.append(fetch.Chunk(
            chunk_id=f"goods_partners_{cube}_{block[0]}_{block[-1]}",
            cube=cube, rows=[partners, ["K921A01_TOTAL"]],
            columns=[block, FLOW_CODES, ["KAAC115"]]))
    raw = fetch.fetch_chunks(chunks, checkpoint=checkpoint,
                             workers=workers, data_dir=data_dir)
    frames = []
    for frame in raw.values():
        tidy, _ = _tidy(
            frame, period_freq="M", period_name="month", dimensions={
                "partner": (lambda v: str(v).startswith("K27"),
                            lambda c: "TOTAL" if c == "K27A004_TOTAL"
                            else c.removeprefix("K27_")),
                "product": (lambda v: str(v).startswith(("K921", "K132")),
                            lambda c: "TOTAL" if c == "K921A01_TOTAL"
                            else c.removeprefix("K921_")),
                "flow": (lambda v: str(v).startswith("K70_"), _flow_of),
            })
        frames.append(tidy.rename(columns={"value": "value_eur"}))
    data = pd.concat(frames, ignore_index=True)
    data = data[data.month.isin(months)].drop_duplicates(
        ["month", "partner", "product", "flow"])
    data["source"] = f"KSH:{cube}"
    return data


def _goods_reconciliation(data):
    """Partner/chapter sums vs KSH TOTAL members, per month x flow."""
    detail = data[~data.partner.isin(["TOTAL", "EU", "HU"])]
    cells = detail[detail["product"] != "TOTAL"]
    totals = data[(data.partner == "TOTAL") & (data["product"] == "TOTAL")]
    partner_sum = cells.groupby(["month", "flow"]).value_eur.sum()
    product_total_sum = detail[detail["product"] == "TOTAL"].groupby(
        ["month", "flow"]).value_eur.sum()
    chapter_totals = data[(data.partner == "TOTAL")
                          & (data["product"] != "TOTAL")].groupby(
        ["month", "flow"]).value_eur.sum()
    facts = {}
    for label, series in (("partner_chapter_sum", partner_sum),
                          ("partner_total_sum", product_total_sum),
                          ("chapter_total_sum", chapter_totals)):
        diffs = []
        for row in totals.itertuples(index=False):
            summed = series.get((row.month, row.flow))
            if summed is not None and row.value_eur:
                diffs.append(abs(summed - row.value_eur)
                             / abs(row.value_eur))
        facts[f"max_rel_diff_{label}_vs_total"] = (
            max(diffs) if diffs else None)
    facts["total_rows"] = int(len(totals))
    return facts


# ---------------------------------------------------------------------------
# Services
# ---------------------------------------------------------------------------

def _services_tidy(frame, period_freq, period_name, extra_dimensions):
    dimensions = {
        "flow": (lambda v: str(v).startswith("K70_"), _flow_of),
    }
    dimensions.update(extra_dimensions)
    tidy, raw_cols = _tidy(frame, period_freq=period_freq,
                           period_name=period_name, dimensions=dimensions)
    tidy["value_eur"] = tidy.pop("value") * 1000.0  # KDBA313: thousand EUR
    return tidy, raw_cols


def _ebops_transform(code):
    raw = str(code).removeprefix("K98_")
    return "TOTAL" if raw == "200" else raw


def _services_partner_transform(code):
    raw = str(code).removeprefix("K271_")
    # World total: W1 in EU-27_2020 tables (KDA42/KDA32_W), Z9 in
    # the older EU-28 tables (KDA22/KDA02_W).
    return "TOTAL" if raw in ("W1", "Z9") else raw


# EU-27 fixed composition (EU-27_2020 membership, Hungary is the
# reporter): UK always non-EU, Croatia always EU, every period,
# both domains (Márton 2026-12-13).  Services EU is therefore
# computed from the 26 member-country rows and stored as derived
# partner "EU27"; the published EU-28 (D1, KDA22/KDA02_W) and
# EU-27 (B6, KDA42/KDA32_W -- includes EU institutions/unspecified,
# differs from the country sum by up to ~1.7%) aggregates are kept
# in the frame for reference but never used for EU/non-EU splits.
# Non-EU is always TOTAL - EU27, so EU + non-EU = world exactly.
EU27_MEMBER_CODES = ["AT", "BE", "BG", "HR", "CY", "CZ", "DK",
                     "EE", "FI", "FR", "DE", "GR", "IE", "IT",
                     "LV", "LT", "LU", "MT", "NL", "PL", "PT",
                     "RO", "SK", "SI", "ES", "SE"]


def add_eu27_rows(data, period_column, *, category_column=None):
    """Append derived EU27 partner rows (member-country sum).

    Groups by period/flow (and category for the annual cross);
    source is carried from the contributing rows (single cube per
    period by construction of the chains).
    """
    keys = [period_column, "flow"]
    if category_column:
        keys.append(category_column)
    members = data[data.partner.isin(EU27_MEMBER_CODES)]
    if not len(members):
        return data
    derived = (members.groupby(keys + ["source"], observed=True)
               .value_eur.sum().reset_index())
    derived["partner"] = "EU27"
    if category_column is None and "category" in data.columns:
        derived["category"] = None
    return pd.concat([data, derived[data.columns]], ignore_index=True)


# Derived continent partner rows (audit 2026-12-14).  KSH continent
# aggregate codes change meaning between the EU-28-era tables
# (KDA22/KDA02_W) and the EU-27_2020 tables (KDA42/KDA32_W), and
# some continents have no published row in the quarterly marginal:
#   continent        KDA22/KDA02_W   KDA42/KDA32_W   quarterly
#   Európa           E1              E1              E1
#   Ázsia            F2              S1              F2 / S1
#   Észak-Amerika    E8 (annual)     A2 (annual)     country sum
#   Dél-Amerika      F1 (annual)     A7 (annual)     country sum
#   Afrika           XQ (annual)     F1 (annual)     country sum
#   Óceánia          --              --              country sum
# Reading the new-era codes directly returned zero (Ázsia,
# Észak-/Dél-Amerika) or Dél-Amerika for Afrika before 2019, and
# the six continents never summed to the world total because the
# published totals also contain "nem részletezett" residuals,
# institutions and the NB unspecified amount, which belong to no
# continent list.  The derived CT_* rows use the published
# continent aggregate where the source table has one and the
# country-list sum otherwise; CT_RES = TOTAL - sum(continents) is
# the explicit residual, so continents + CT_RES = TOTAL exactly
# and EU27 + (TOTAL - EU27) = TOTAL exactly, in every period.
_CONTINENT_DERIVED = (
    ("CT_EUR", "Európa"), ("CT_ASI", "Ázsia"), ("CT_AFR", "Afrika"),
    ("CT_NAM", "Észak-Amerika"), ("CT_SAM", "Dél-Amerika"),
    ("CT_OCE", "Óceánia"))
_CONTINENT_PUBLISHED = {
    # (annual, old_era) -> {derived code: published partner code}
    (False, True): {"CT_EUR": "E1", "CT_ASI": "F2"},
    (False, False): {"CT_EUR": "E1", "CT_ASI": "S1"},
    (True, True): {"CT_EUR": "E1", "CT_ASI": "F2", "CT_NAM": "E8",
                   "CT_SAM": "F1", "CT_AFR": "XQ"},
    (True, False): {"CT_EUR": "E1", "CT_ASI": "S1", "CT_NAM": "A2",
                    "CT_SAM": "A7", "CT_AFR": "F1"},
}
_OLD_ERA_SOURCES = ("KSH:KDA22", "KSH:KDA02_W")


def add_continent_rows(data, period_column, *, category_column=None):
    """Append derived CT_* continent + CT_RES residual partner rows.

    Groups by period/flow/source (and category for the annual
    cross).  Only partner-marginal rows (category empty, or every
    category in the cross) contribute; groups without a TOTAL row
    are skipped.  Idempotent: existing CT_* rows are dropped first,
    so re-running on stored data rebuilds them.
    """
    annual = category_column is not None
    data = data[~data.partner.astype(str).str.startswith("CT_")]
    partner_rows = data[data.partner.notna()]
    if annual:
        partner_rows = partner_rows[partner_rows[category_column]
                                    .notna()]
    elif "category" in data.columns:
        partner_rows = partner_rows[partner_rows.category.isna()]
    if not len(partner_rows):
        return data
    keys = [period_column, "flow", "source"]
    if annual:
        keys.append(category_column)
    country_codes = {
        derived: [PARTNER_ALIASES_SERVICES.get(code, code)
                  for code in CONTINENT_MEMBERS[name]]
        for derived, name in _CONTINENT_DERIVED}
    derived_rows = []
    grouped = partner_rows.groupby(keys, observed=True)
    for key, group in grouped:
        values = group.groupby(
            group.partner.astype(str), observed=True).value_eur.sum()
        if "TOTAL" not in values:
            continue
        old_era = key[2] in _OLD_ERA_SOURCES
        published = _CONTINENT_PUBLISHED[(annual, old_era)]
        continent_values = {}
        for derived, _name in _CONTINENT_DERIVED:
            if derived in published:
                continent_values[derived] = float(
                    values.get(published[derived], 0.0))
            else:
                continent_values[derived] = float(
                    values.reindex(country_codes[derived]).sum())
        continent_values["CT_RES"] = float(
            values["TOTAL"] - sum(continent_values.values()))
        base = dict(zip(keys, key if isinstance(key, tuple)
                        else (key,)))
        for derived, value in continent_values.items():
            row = dict(base)
            row["partner"] = derived
            row["value_eur"] = value
            if not annual and "category" in data.columns:
                row["category"] = None
            derived_rows.append(row)
    if not derived_rows:
        return data
    derived = pd.DataFrame(derived_rows)
    return pd.concat([data, derived[data.columns]],
                     ignore_index=True)


def fetch_services_quarterly(quarters, *, checkpoint=None, workers=1,
                             data_dir=None):
    """KDA12 category marginal + chained partner marginal.

    Partner history chained (Márton 2026-12-13): KDA22 (EU-28-era
    table, quarters to 2019Q4) stored to 2018Q4, KDA42
    (EU-27_2020) from 2019Q1 -- newer table wins the 2019 overlap.
    Same K271 partner codes / KDBA313 EUR indicator in both.
    """
    quarter_members = [fetch.period_member_quarter(q) for q in quarters]
    known_categories = {r["ksh_code"] for r in
                        fetch.read_reference_csv("ebops_categories.csv")}
    known_partners = {r["ksh_code"] for r in
                      fetch.read_reference_csv("partners_services.csv")}
    known_partners.add("K271_Z9")  # EU-28-era total, harmonised TOTAL

    cat_frame = fetch.inventory_members("KDA12", data_dir=data_dir)
    categories = cat_frame[cat_frame.dimension_name.str.startswith(
        "Szolgáltatás")].member_code.tolist()
    partners_by_cube = {}
    for cube in ("KDA22", "KDA42"):
        partner_frame = fetch.inventory_members(cube, data_dir=data_dir)
        partners_by_cube[cube] = partner_frame[
            partner_frame.dimension_name.str.startswith(
                "Külker")].member_code.tolist()

    # K98_260 and K98_261 share the name "Pénzügyi szolgáltatások";
    # isolate both in their own chunks (duplicate-name resolution).
    main_categories = [c for c in categories
                       if c not in ("K98_260", "K98_261")]
    chunks = []
    for i in range(0, len(quarter_members), 16):
        block = quarter_members[i:i + 16]
        chunks.append(fetch.Chunk(
            chunk_id=f"svc_cat_{block[0]}_{block[-1]}", cube="KDA12",
            rows=[main_categories],
            columns=[block, FLOW_CODES, ["KDBA313"]]))
        for code in ("K98_260", "K98_261"):
            if code in categories:
                chunks.append(fetch.Chunk(
                    chunk_id=f"svc_cat{code[-3:]}_{block[0]}_{block[-1]}",
                    cube="KDA12", rows=[[code]],
                    columns=[block, FLOW_CODES, ["KDBA313"]],
                    meta={"category_override": code[-3:]}))
    # Partner marginal chain: KDA22 to 2018Q4, KDA42 from 2019Q1.
    for cube, cube_quarters in (
            ("KDA22", [q for q in quarters if q < 20191]),
            ("KDA42", [q for q in quarters if q >= 20191])):
        members = [fetch.period_member_quarter(q)
                   for q in cube_quarters]
        for i in range(0, len(members), 8):
            block = members[i:i + 8]
            chunks.append(fetch.Chunk(
                chunk_id=(f"svc_partner_{block[0]}_{block[-1]}"
                          if cube == "KDA42" else
                          f"svc_partner22_{block[0]}_{block[-1]}"),
                cube=cube, rows=[partners_by_cube[cube]],
                columns=[block, FLOW_CODES, ["KDBA313"]],
                meta={"source": f"KSH:{cube}"}))
    raw = fetch.fetch_chunks(chunks, checkpoint=checkpoint,
                             workers=workers, data_dir=data_dir)

    chunk_meta = {c.chunk_id: c.meta for c in chunks}
    frames, unknowns = [], []
    for chunk_id, frame in raw.items():
        if chunk_id.startswith("svc_cat"):
            tidy, raw_cols = _services_tidy(frame, "Q", "quarter", {
                "category": (lambda v: str(v).startswith("K98_"),
                             _ebops_transform)})
            if chunk_meta.get(chunk_id, {}).get("category_override"):
                tidy["category"] = chunk_meta[chunk_id]["category_override"]
            tidy["partner"] = None
            tidy["source"] = "KSH:KDA12"
            unknowns += fetch.unknown_members(
                frame, raw_cols["category"], known_categories,
                "services category")
        else:
            tidy, raw_cols = _services_tidy(frame, "Q", "quarter", {
                "partner": (lambda v: str(v).startswith("K271_"),
                            _services_partner_transform)})
            tidy["category"] = None
            tidy["source"] = chunk_meta[chunk_id]["source"]
            unknowns += fetch.unknown_members(
                frame, raw_cols["partner"], known_partners,
                "services partner")
        frames.append(tidy)
    data = pd.concat(frames, ignore_index=True)
    data = data[data.quarter.isin(quarters)]
    data = data[data.value_eur.notna() & (data.value_eur != 0)]
    data = add_eu27_rows(data, "quarter")
    data = add_continent_rows(data, "quarter")
    validation = _services_reconciliation(data)
    stored = _finalise(data, "services_quarterly")
    return stored, {"validation": validation,
                    "unknown_members": _dedupe_unknowns(unknowns)}


def _services_reconciliation(data):
    facts = {}
    partition = {r["code"] for r in
                 fetch.read_reference_csv("ebops_categories.csv")
                 if r["partition"] == "1"}
    cat = data[data.source == "KSH:KDA12"] if "source" in data else data
    totals = cat[cat.category == "TOTAL"].groupby(
        ["quarter", "flow"]).value_eur.sum()
    part = cat[cat.category.isin(partition)].groupby(
        ["quarter", "flow"]).value_eur.sum()
    diffs = [abs(part.get(k, 0) - v) / abs(v)
             for k, v in totals.items() if v]
    facts["max_rel_diff_partition_vs_total"] = max(diffs) if diffs else None
    partner = data[data.source.isin(("KSH:KDA22", "KSH:KDA42"))] \
        if "source" in data else None
    # Partner marginal chained KDA22 (to 2018Q4) + KDA42 (2019Q1-);
    # a fetch covering only category quarters must not gate-fail.
    facts["partner_marginal_expected"] = bool(
        partner is not None and len(partner))
    if partner is not None and len(partner):
        p_totals = partner[partner.partner == "TOTAL"].groupby(
            ["quarter", "flow"]).value_eur.sum()
        diffs = [abs(p_totals.get(k, 0) - v) / abs(v)
                 for k, v in totals.items() if v and k in p_totals]
        facts["max_rel_diff_partner_total_vs_category_total"] = (
            max(diffs) if diffs else None)
    return facts


def fetch_services_annual(years, *, checkpoint=None, workers=1,
                          data_dir=None):
    """Partner x category annual cross, chained (Márton 2026-12-13).

    KDA02_W (2017-2019, EU-28-era) stored 2017-2018, KDA32_W
    (2019-, EU-27_2020) from 2019 -- newer table wins the 2019
    overlap.  Identical 29 EBOPS categories; partner lists differ
    only in aggregate codes (D1/X1/X2 EU-28 era vs B6/Z1/Z2
    EU-27 era, Z9 vs W1 total), country sets identical.
    """
    known_categories = {r["ksh_code"] for r in
                        fetch.read_reference_csv("ebops_categories.csv")}
    known_partners = {r["ksh_code"] for r in
                      fetch.read_reference_csv("partners_services.csv")}
    known_partners.add("K271_Z9")  # EU-28-era total, harmonised TOTAL
    chunks = []
    for cube, cube_years in (
            ("KDA02_W", [y for y in years if y < 2019]),
            ("KDA32_W", [y for y in years if y >= 2019])):
        frame_inv = fetch.inventory_members(cube, data_dir=data_dir)
        partners = frame_inv[frame_inv.dimension_name.str.startswith(
            "Külker")].member_code.tolist()
        categories = frame_inv[frame_inv.dimension_name.str.startswith(
            "Szolgáltatás")].member_code.tolist()
        for i in range(0, len(cube_years), 4):
            block = [str(y) for y in cube_years[i:i + 4]]
            chunks.append(fetch.Chunk(
                chunk_id=(f"svc_annual_{block[0]}_{block[-1]}"
                          if cube == "KDA32_W" else
                          f"svc_annual02_{block[0]}_{block[-1]}"),
                cube=cube, rows=[partners, categories],
                columns=[block, FLOW_CODES, ["KDBA313"]],
                meta={"source": f"KSH:{cube}"}))
    raw = fetch.fetch_chunks(chunks, checkpoint=checkpoint,
                             workers=workers, data_dir=data_dir)
    chunk_meta = {c.chunk_id: c.meta for c in chunks}
    frames, unknowns = [], []
    for chunk_id, frame in raw.items():
        tidy, raw_cols = _services_tidy(frame, "Y", "year", {
            "partner": (lambda v: str(v).startswith("K271_"),
                        _services_partner_transform),
            "category": (lambda v: str(v).startswith("K98_"),
                         _ebops_transform)})
        tidy["source"] = chunk_meta[chunk_id]["source"]
        unknowns += fetch.unknown_members(
            frame, raw_cols["partner"], known_partners, "services partner")
        unknowns += fetch.unknown_members(
            frame, raw_cols["category"], known_categories,
            "services category")
        frames.append(tidy)
    data = pd.concat(frames, ignore_index=True)
    data = data[data.year.isin(years)]
    data = data[data.value_eur.notna() & (data.value_eur != 0)]
    data = add_eu27_rows(data, "year", category_column="category")
    data = add_continent_rows(data, "year",
                              category_column="category")
    # Reconciliation: partition sum vs TOTAL category, per year/flow
    # at the TOTAL partner.
    partition = {r["code"] for r in
                 fetch.read_reference_csv("ebops_categories.csv")
                 if r["partition"] == "1"}
    total_partner = data[data.partner == "TOTAL"]
    totals = total_partner[total_partner.category == "TOTAL"].groupby(
        ["year", "flow"]).value_eur.sum()
    part = total_partner[total_partner.category.isin(partition)].groupby(
        ["year", "flow"]).value_eur.sum()
    diffs = [abs(part.get(k, 0) - v) / abs(v)
             for k, v in totals.items() if v]
    validation = {"max_rel_diff_partition_vs_total":
                  max(diffs) if diffs else None}
    stored = _finalise(data, "services_annual_cross")
    return stored, {"validation": validation,
                    "unknown_members": _dedupe_unknowns(unknowns)}


# ---------------------------------------------------------------------------
# KE goods price chain
# ---------------------------------------------------------------------------

KE_CUBES = [  # (cube, first month, last month or None, EU, NON_EU codes)
    ("KE1003", 200701, 201306, "K133_1011", "K133_2022"),
    ("KE1009", 201301, 202001, "K133_1013", "K133_2023"),
    ("KE1011", 202001, 202412, "K133_1014", "K133_2024"),
    ("KE1013", 202301, None, "K133_1014", "K133_2024"),
]
KE_INDICATORS = {  # code -> (flow, kind)
    "KAAD321": (1, "yoy"), "KAAD322": (2, "yoy"),
    "KAAD331": (1, "mom"), "KAAD332": (2, "mom"),
}


def fetch_price_goods(*, checkpoint=None, workers=1, data_dir=None,
                      latest_month=None):
    """Fetch all four KE cubes and chain m/m into levels.

    Primary cube per month = newest cube covering it; overlaps are
    validated (m/m agreement), not rescaled. Levels anchored at
    2021 average = 100 for storage; deflation uses ratios with the
    latest period as base. Stored from 2010-01.
    """
    groups = [r["ksh_code"] for r in
              fetch.read_reference_csv("ke_price_groups.csv")]
    # K439_5= and K439_57 share the member name "Gépek és
    # szállítóeszközök"; kshstatinfo long format cannot resolve
    # duplicate names to codes (NaN, never guessed), so each is
    # fetched in its own chunk and labelled from the chunk spec.
    ambiguous = ["K439_5=", "K439_57"]
    main_groups = [g for g in groups if g not in ambiguous]
    chunks = []
    for cube, first, last, eu, non_eu in KE_CUBES:
        end = last or latest_month
        if end is None:
            raise fetch.FetchError("latest_month required for KE1013",
                                   kind="bug")
        months = list(datasets.iter_months(first, end))
        members = [fetch.period_member_month(m) for m in months]
        for i in range(0, len(members), 24):
            block = members[i:i + 24]
            chunks.append(fetch.Chunk(
                chunk_id=f"ke_{cube}_{block[0]}_{block[-1]}", cube=cube,
                rows=[main_groups, ["K133_0000", eu, non_eu]],
                columns=[block, list(KE_INDICATORS)]))
            for code in ambiguous:
                chunks.append(fetch.Chunk(
                    chunk_id=f"ke_{cube}_{code}_{block[0]}_{block[-1]}",
                    cube=cube, rows=[[code], ["K133_0000", eu, non_eu]],
                    columns=[block, list(KE_INDICATORS)],
                    meta={"group_override": code.removeprefix(
                        "K439_").rstrip("=")}))
    raw = fetch.fetch_chunks(chunks, checkpoint=checkpoint,
                             workers=workers, data_dir=data_dir)

    records = []
    for chunk in chunks:
        frame = raw[chunk.chunk_id]
        tidy, _ = _tidy(frame, period_freq="M", period_name="month",
                        dimensions={
            "group": (lambda v: str(v).startswith("K439_"),
                      lambda c: "TOTAL" if c == "K439_9="
                      else c.removeprefix("K439_").rstrip("=")),
            "partner_group": (
                lambda v: str(v).startswith("K133_"),
                lambda c: {"K133_0000": "TOTAL"}.get(
                    c, "EU" if c in ("K133_1011", "K133_1013",
                                     "K133_1014") else "NON_EU")),
            "indicator": (lambda v: str(v).startswith("KAAD"),
                          lambda c: c),
        })
        if chunk.meta.get("group_override"):
            tidy["group"] = chunk.meta["group_override"]
        tidy["cube"] = chunk.cube
        records.append(tidy)
    data = pd.concat(records, ignore_index=True)
    data["flow"] = data.indicator.map(lambda c: KE_INDICATORS[c][0])
    data["kind"] = data.indicator.map(lambda c: KE_INDICATORS[c][1])
    pivot = data.pivot_table(
        index=["month", "flow", "partner_group", "group", "cube"],
        columns="kind", values="value", aggfunc="first").reset_index()

    # Overlap validation: m/m agreement between cubes.
    overlap_diffs = []
    for _, group_frame in pivot.groupby(
            ["month", "flow", "partner_group", "group"]):
        moms = group_frame.mom.dropna()
        if len(moms) > 1:
            overlap_diffs.append(float(moms.max() - moms.min()))
    # Overlap facts describe the y/y-vs-m/m inconsistency honestly
    # (audit M6): the max alone (38pp) is an outlier in a thin
    # group; median and the share above 1pp show the typical size.
    # These are recorded, not gated -- the construction reproduces
    # published y/y by design; chain_gap_months is the hard gate.
    sorted_diffs = sorted(overlap_diffs)
    validation = {
        "overlap_month_series": len(overlap_diffs),
        "overlap_mom_max_abs_diff_pp": (max(overlap_diffs)
                                        if overlap_diffs else None),
        "overlap_mom_median_abs_diff_pp": (
            sorted_diffs[len(sorted_diffs) // 2]
            if sorted_diffs else None),
        "overlap_mom_share_gt_1pp": (
            sum(1 for d in overlap_diffs if d > 1.0)
            / len(overlap_diffs) if overlap_diffs else None),
        "level_construction": "y/y-chained, 2021 m/m-pattern anchor "
                              "(KE1013 m/m inconsistent with y/y)",
    }

    # Primary cube per month: newest covering cube.
    def primary_cube(month):
        covering = [cube for cube, first, last, _, _ in KE_CUBES
                    if first <= month and (last is None or month <= last)]
        return covering[-1] if covering else None

    cube_order = {cube: i for i, (cube, *_rest) in enumerate(KE_CUBES)}
    pivot["cube_rank"] = pivot.cube.map(cube_order)
    # Primary = newest cube covering the month WITH data (boundary
    # months can be empty in the newer cube, e.g. KE1011 2020-01).
    pivot = pivot.sort_values("cube_rank")
    primary = (pivot[pivot.yoy.notna() | pivot.mom.notna()]
               .drop_duplicates(["month", "flow", "partner_group",
                                 "group"], keep="last").copy())

    # Level construction: y/y-chaining anchored on the 2021 monthly
    # pattern. Evidence (2026-12-12): m/m chaining is consistent with
    # published y/y in KE1003/KE1009/KE1011 (mean |diff| <= 0.11pp)
    # but NOT in KE1013 (mean 3.3pp, max 6.5pp for TOTAL exports;
    # 2025 elementary-unit-value method change). KSH derives volume
    # indices from the y/y price index, so levels here are built to
    # reproduce published y/y exactly: 2021 months from the KE1011
    # m/m chain (2021 average = 100), then level_t = level_{t-12} *
    # yoy_t/100 forward and level_{t-12} = level_t/(yoy_t/100)
    # backward, using the primary cube's y/y for each month.
    out_rows = []
    chain_gaps = []
    for (flow, partner_group, group), series in primary.groupby(
            ["flow", "partner_group", "group"]):
        series = series.sort_values("month")
        by_month = {row.month: row for row in series.itertuples(index=False)}
        # 2021 anchor pattern from m/m chain over 2020-2021.
        level = 100.0
        anchor_levels = {}
        for month in datasets.iter_months(202001, 202112):
            row = by_month.get(month)
            if row is not None and not pd.isna(row.mom):
                level = level * row.mom / 100.0
            anchor_levels[month] = level
        anchor_2021 = [v for m, v in anchor_levels.items() if m >= 202101]
        scale = 100.0 / (sum(anchor_2021) / len(anchor_2021))
        levels = {m: v * scale for m, v in anchor_levels.items()
                  if m >= 202101}
        # Forward via y/y.
        for month in datasets.iter_months(202201, max(by_month)):
            row = by_month.get(month)
            prev = levels.get(datasets.add_months(month, -12))
            if row is None or pd.isna(row.yoy) or prev is None:
                chain_gaps.append((flow, partner_group, group, month))
                continue
            levels[month] = prev * row.yoy / 100.0
        # Backward via y/y.
        month = 202012
        while month >= 201001:
            row = by_month.get(datasets.add_months(month, 12))
            nxt = levels.get(datasets.add_months(month, 12))
            if row is None or pd.isna(row.yoy) or nxt is None:
                chain_gaps.append((flow, partner_group, group, month))
            else:
                levels[month] = nxt / (row.yoy / 100.0)
            month = datasets.add_months(month, -1)
        for row in series.itertuples(index=False):
            if row.month < 201001 or row.month not in levels:
                continue
            out_rows.append({
                "month": row.month, "flow": flow,
                "partner_group": partner_group, "group": group,
                "index_level": levels[row.month],
                "mom_pct": row.mom, "yoy_pct": row.yoy,
                "source": f"KSH:{row.cube}"})
    validation["chain_gap_months"] = len(chain_gaps)
    validation["chain_gap_sample"] = [list(g) for g in chain_gaps[:10]]
    stored = _finalise(pd.DataFrame(out_rows), "price_goods_ke")
    return stored, {"validation": validation, "unknown_members": []}


# ---------------------------------------------------------------------------
# SG service output prices
# ---------------------------------------------------------------------------

SG_CUBES = [  # (cube, scope, era, indicator)
    ("SG1A01", "B-B", "old", "SGAA110"),    # 2015 = 100
    ("SG2A01", "B-ALL", "old", "SGAA110"),
    ("SG1A03", "B-B", "ebs", "SGAA112"),    # 2021 = 100
    ("SG2A03", "B-ALL", "ebs", "SGAA112"),
]


def harmonise_sg_activity(member_code):
    """Y581_* -> stored activity code. Keep in sync with
    scripts/build_reference.py:harmonise_sg_activity."""
    if member_code.endswith("_TOTAL"):
        return "TOTAL"
    raw = member_code.removeprefix("Y581_")
    if len(raw) == 5 and raw == raw[0] * 5:
        return raw[0]
    if "KJU" in raw:
        return "69+702"
    match = re.match(r"^[A-Z]+(\d[0-9]*)=*$", raw)
    return match.group(1) if match else raw.rstrip("=")


def fetch_price_services(*, checkpoint=None, workers=1, data_dir=None,
                         latest_quarter=None):
    """Fetch SG old + EBS cubes, splice on the 2016-2020 overlap.

    EBS (2021=100) is primary from 2016Q1; old levels (2015=100) are
    scaled by the mean EBS/old ratio over overlap quarters and used
    before 2016. Activities present in only one era keep that era's
    span (old-only activities scaled by the TOTAL ratio).
    """
    chunks = []
    cube_quarters = {}
    for cube, scope, era, indicator in SG_CUBES:
        inv = fetch.inventory_members(cube, data_dir=data_dir)
        activities = inv[inv.dimension_name == "Szolgáltatási "
                         "tevékenységek"].member_code.tolist()
        if era == "old":
            quarters = list(datasets.iter_quarters(20071, 20204))
        else:
            if latest_quarter is None:
                raise fetch.FetchError("latest_quarter required for SG EBS",
                                       kind="bug")
            quarters = list(datasets.iter_quarters(20161, latest_quarter))
        cube_quarters[cube] = quarters
        members = [fetch.period_member_quarter(q) for q in quarters]
        for i in range(0, len(members), 28):
            block = members[i:i + 28]
            chunks.append(fetch.Chunk(
                chunk_id=f"sg_{cube}_{block[0]}_{block[-1]}", cube=cube,
                rows=[activities], columns=[block, [indicator]]))
    raw = fetch.fetch_chunks(chunks, checkpoint=checkpoint,
                             workers=workers, data_dir=data_dir)
    cube_meta = {cube: (scope, era) for cube, scope, era, _ in SG_CUBES}
    records, unknowns = [], []
    known_activities = {r["activity_code"] for r in
                        fetch.read_reference_csv("sg_activities.csv")}
    for chunk in chunks:
        frame = raw[chunk.chunk_id]
        tidy, raw_cols = _tidy(frame, period_freq="Q",
                               period_name="quarter", dimensions={
            "group": (lambda v: str(v).startswith("Y581"),
                      harmonise_sg_activity)})
        scope, era = cube_meta[chunk.cube]
        tidy["scope"], tidy["era"], tidy["cube"] = scope, era, chunk.cube
        tidy = tidy.rename(columns={"value": "index_level"})
        records.append(tidy)
    data = pd.concat(records, ignore_index=True)
    data = data[data.index_level.notna()]
    # Unknown check on harmonised codes against the reference taxonomy.
    # Raw Y581_* codes are inventory-known TEÁOR'08 members and are
    # harmonised above; checking them against an empty set would flag
    # every known member once per chunk.
    unknowns = [{"dimension": "sg activity", "code": code, "name": code}
                for code in sorted(set(data.group) - known_activities)]
    for unknown in unknowns:
        fetch.log(f"UNKNOWN sg activity {unknown['code']} -- kept, flagged")

    out_rows, splice_facts = [], {}
    for (scope, group), series in data.groupby(["scope", "group"]):
        old = series[series.era == "old"].set_index("quarter")
        ebs = series[series.era == "ebs"].set_index("quarter")
        overlap = [q for q in old.index if q in ebs.index
                   and old.loc[q, "index_level"] > 0]
        if overlap:
            ratio = float((ebs.loc[overlap, "index_level"]
                           / old.loc[overlap, "index_level"]).mean())
        else:
            ratio = None
        splice_facts[f"{scope}/{group}"] = {
            "overlap_quarters": len(overlap), "splice_ratio": ratio}
        for quarter, row in ebs.iterrows():
            out_rows.append({"quarter": quarter, "scope": scope,
                             "group": group,
                             "index_level": row.index_level,
                             "source": f"KSH:{row.cube}"})
        for quarter, row in old.iterrows():
            if quarter >= 20161:
                continue  # EBS primary in overlap
            scale = ratio
            if scale is None:
                continue  # no overlap: cannot splice (old-only, see below)
            out_rows.append({"quarter": quarter, "scope": scope,
                             "group": group,
                             "index_level": row.index_level * scale,
                             "source": f"KSH:{row.cube}"})
    # Old-only activities (no EBS counterpart): rescale with the TOTAL
    # ratio of the same scope so levels sit on the 2021 anchor.
    spliced = {(r["scope"], r["group"]) for r in out_rows}
    for (scope, group), series in data.groupby(["scope", "group"]):
        if (scope, group) in spliced or group == "TOTAL":
            continue
        total_ratio = splice_facts.get(f"{scope}/TOTAL", {}).get(
            "splice_ratio")
        if total_ratio is None:
            continue
        for row in series[series.era == "old"].itertuples(index=False):
            out_rows.append({"quarter": row.quarter, "scope": scope,
                             "group": group,
                             "index_level": row.index_level * total_ratio,
                             "source": f"KSH:{row.cube}"})
        splice_facts[f"{scope}/{group}"]["old_only_total_ratio"] = True

    frame = pd.DataFrame(out_rows).drop_duplicates(
        ["quarter", "scope", "group"])
    # Re-anchor each series at 2021 average = 100 where 2021 exists.
    anchored = []
    for (scope, group), series in frame.groupby(["scope", "group"]):
        base = series[(series.quarter >= 20211)
                      & (series.quarter <= 20214)].index_level
        if len(base) == 4:
            series = series.assign(
                index_level=series.index_level * 100.0 / base.mean())
        anchored.append(series)
    frame = pd.concat(anchored, ignore_index=True)
    validation = {"splice": splice_facts}
    # 2010 data floor: splice above reads the old cube from 2007
    # internally, but nothing pre-2010 is stored.
    frame = datasets.apply_floor("price_services_sg", frame)
    stored = _finalise(frame, "price_services_sg")
    return stored, {"validation": validation,
                    "unknown_members": unknowns}


# ---------------------------------------------------------------------------
# GDP (STADAT 21.2.1.3) + MNB
# ---------------------------------------------------------------------------

STADAT_GDP_TABLE = "21.2.1.3"
STADAT_GDP_URL = "https://www.ksh.hu/stadat_files/gdp/hu/gdp0087.xlsx"
STADAT_GDP_SOURCE = "KSH:STADAT21.2.1.3+MNB"
# Exact header labels of the columns the GDP identity needs; any
# change here must fail loudly rather than silently mis-parse.
_STADAT_GDP_HEADERS = {
    "year": "Év",
    "quarter": "Negyedév",
    "agriculture": "Mezőgazdaság, erdőgazdálkodás, halászat",
    "industry": "Ipar",
    "construction": "Építőipar",
    "services": "Szolgáltatások összesen",
    "net_product_taxes": "Termékadók és -támogatások egyenlege",
    "gdp": "GDP összesen (piaci beszerzési áron)",
}
_ROMAN_QUARTERS = {"I.": 1, "II.": 2, "III.": 3, "IV.": 4}


def _download_stadat_gdp(retries=3):
    """One polite GET of the STADAT xlsx, retried on transport errors."""
    import time
    import urllib.request

    request = urllib.request.Request(STADAT_GDP_URL, headers={
        "User-Agent": "Mozilla/5.0 (compatible; hun_trade_dashboard/1.0)",
        "Accept-Language": "hu-HU,hu;q=0.9",
    })
    last = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=60) as resp:
                body = resp.read()
            if body[:2] != b"PK":
                raise fetch.FetchError(
                    "STADAT GDP download is not an xlsx file "
                    f"({len(body)} bytes, starts {body[:40]!r})",
                    kind="site")
            return body
        except fetch.FetchError:
            raise
        except Exception as exc:  # transport / HTTP
            last = exc
            if attempt + 1 < retries:
                time.sleep(5 * (attempt + 1))
    raise fetch.FetchError(
        f"STADAT GDP download failed after {retries} attempts: {last}",
        kind="site")


def parse_stadat_gdp(body):
    """Parse STADAT 21.2.1.3 xlsx bytes -> tidy quarterly GDP frame.

    Returns (frame, facts): frame has quarter (YYYYQ int) and
    gdp_million_huf plus the identity components; facts carries the
    identity check (industry GVA + net product taxes = GDP total).
    Cumulative rows (I–III etc.) and empty future quarters are
    excluded. Structure changes raise FetchError.
    """
    import io

    import openpyxl

    workbook = openpyxl.load_workbook(io.BytesIO(body), data_only=True,
                                      read_only=True)
    sheet = None
    for name in workbook.sheetnames:
        if name.strip().rstrip(".") == STADAT_GDP_TABLE:
            sheet = workbook[name]
            break
    if sheet is None:
        raise fetch.FetchError(
            f"STADAT GDP workbook has no {STADAT_GDP_TABLE} sheet "
            f"(sheets: {workbook.sheetnames})", kind="site")
    rows = list(sheet.iter_rows(values_only=True))
    if len(rows) < 3:
        raise fetch.FetchError("STADAT GDP sheet is truncated",
                               kind="site")
    title = str(rows[0][0] or "")
    if STADAT_GDP_TABLE not in title or "millió forint" not in title:
        raise fetch.FetchError(
            f"STADAT GDP title changed: {title!r}", kind="site")
    headers = [str(h).strip() if h is not None else ""
               for h in rows[1]]
    columns = {}
    for key, label in _STADAT_GDP_HEADERS.items():
        if label not in headers:
            raise fetch.FetchError(
                f"STADAT GDP header {label!r} missing; headers are "
                f"{headers}", kind="site")
        columns[key] = headers.index(label)

    records = []
    year = None
    for row in rows[2:]:
        raw_year = row[columns["year"]]
        if raw_year is not None and str(raw_year).strip():
            match = re.fullmatch(r"(\d{4})\.?", str(raw_year).strip())
            if not match:
                raise fetch.FetchError(
                    f"STADAT GDP year cell changed: {raw_year!r}",
                    kind="site")
            year = int(match.group(1))
        quarter_label = str(row[columns["quarter"]] or "").strip()
        if quarter_label not in _ROMAN_QUARTERS:
            continue  # cumulative (I–III) or blank separator row
        if year is None:
            raise fetch.FetchError(
                "STADAT GDP quarter row before any year", kind="site")
        values = {}
        for key in ("agriculture", "industry", "construction",
                    "services", "net_product_taxes", "gdp"):
            value = row[columns[key]]
            if value is None:
                values = None
                break
            if not isinstance(value, (int, float)):
                raise fetch.FetchError(
                    f"STADAT GDP non-numeric {key} for "
                    f"{year} {quarter_label}: {value!r}", kind="site")
            values[key] = float(value)
        if values is None:
            continue  # future quarter, not yet published
        records.append({
            "quarter": datasets.quarter_to_int(
                year, _ROMAN_QUARTERS[quarter_label]),
            **values,
        })
    if not records:
        raise fetch.FetchError("STADAT GDP table parsed to zero rows",
                               kind="site")
    frame = pd.DataFrame(records)
    if frame.quarter.duplicated().any():
        raise fetch.FetchError("STADAT GDP duplicate quarters",
                               kind="site")
    frame = frame.sort_values("quarter").reset_index(drop=True)
    quarters = frame.quarter.tolist()
    expected = list(datasets.iter_quarters(quarters[0], quarters[-1]))
    if quarters != expected:
        raise fetch.FetchError(
            "STADAT GDP quarters are not continuous: "
            f"{[q for q in expected if q not in set(quarters)]}",
            kind="site")
    identity = (frame.agriculture + frame.industry
                + frame.construction + frame.services
                + frame.net_product_taxes - frame.gdp)
    facts = {
        "stadat_table": STADAT_GDP_TABLE,
        "stadat_url": STADAT_GDP_URL,
        "stadat_quarters_parsed": int(len(frame)),
        "stadat_latest_quarter": datasets.quarter_str(quarters[-1]),
        "identity_max_abs_discrepancy_million_huf":
            float(identity.abs().max()),
    }
    if facts["identity_max_abs_discrepancy_million_huf"] > 2:
        raise fetch.FetchError(
            "STADAT GDP identity GVA + net product taxes != GDP, "
            f"max discrepancy "
            f"{facts['identity_max_abs_discrepancy_million_huf']} "
            "millió Ft", kind="site")
    return frame, facts


def fetch_gdp(quarters=None, *, checkpoint=None, workers=1,
              data_dir=None, mnb_rows=None):
    """STADAT 21.2.1.3 quarterly GDP (current prices, millió Ft).

    Source switched from Statinfo GPK105 (sector accounts, loads
    ~t+93) to STADAT 21.2.1.3 (detailed/second-estimate vintage,
    t+62/63) on 2026-12-13. HUF -> EUR at MNB quarterly average;
    fetches its own MNB rates (from the 2010 data floor) so it
    never depends on the MNB dataset being same-day fresh.
    ``quarters`` optionally restricts the stored quarters; by
    default every quarter from the 2010 floor to the table's
    latest is stored (full-history re-pull each update, the table
    is one small file and revisions ride along).
    """
    parsed, facts = parse_stadat_gdp(_download_stadat_gdp())
    data = parsed[parsed.quarter >= datasets.DATA_FLOOR_QUARTER].copy()
    if quarters is not None:
        data = data[data.quarter.isin(quarters)]
        missing = [q for q in quarters if q not in set(data.quarter)]
        if missing:
            raise fetch.FetchError(
                f"STADAT GDP missing requested quarters {missing}",
                kind="site")
    data["gdp_huf"] = data.pop("gdp") * 1e6  # table: millió forint

    if mnb_rows is None:
        start = date(int(data.quarter.min()) // 10, 1, 1)
        mnb_rows = mnb_client.fetch_exchange_rates_chunked(
            start, date.today(), sleep=0.5)
    averages = mnb_client.period_averages(mnb_rows)
    rates = []
    for quarter in data.quarter:
        key = ("Q", datasets.quarter_str(quarter))
        if key not in averages:
            raise fetch.FetchError(f"no MNB rate for {key[1]}", kind="site")
        rates.append(averages[key])
    data["eur_huf_rate"] = rates
    data["gdp_eur"] = data.gdp_huf / data.eur_huf_rate
    data["source"] = STADAT_GDP_SOURCE
    stored = _finalise(data[["quarter", "gdp_eur", "gdp_huf",
                             "eur_huf_rate", "source"]], "gdp_quarterly")
    validation = {**facts, "mnb_fixings_used": len(mnb_rows)}
    return stored, {"validation": validation, "unknown_members": []}


def fetch_mnb(start, end):
    """MNB daily EUR/HUF fixings as a stored-format frame."""
    rows = mnb_client.fetch_exchange_rates_chunked(start, end, sleep=0.5)
    frame = pd.DataFrame({
        "date": pd.to_datetime([d for d, _ in rows]).date,
        "eur_huf": [v for _, v in rows],
        "source": "MNB",
    })
    gaps = mnb_client.business_day_gaps(rows)
    validation = {
        "fixings": len(rows),
        "weekday_gaps_holidays": len(gaps),
        "longest_calendar_gap_days": mnb_client.longest_gap_run(rows),
    }
    if validation["longest_calendar_gap_days"] > 12:
        raise fetch.FetchError(
            f"MNB series has a {validation['longest_calendar_gap_days']}-day "
            "gap; fetch looks truncated", kind="site")
    stored = _finalise(frame, "mnb_eur_huf")
    return stored, {"validation": validation, "unknown_members": []}


# ---------------------------------------------------------------------------
# Shared finalisation / merge
# ---------------------------------------------------------------------------

_CATEGORICAL = {
    "goods_monthly": ["partner", "product", "source"],
    "services_quarterly": ["partner", "category", "source"],
    "services_annual_cross": ["partner", "category", "source"],
    "price_goods_ke": ["partner_group", "group", "source"],
    "price_services_sg": ["scope", "group", "source"],
    "gdp_quarterly": ["source"],
    "mnb_eur_huf": ["source"],
}
_INT_DTYPES = {"month": "int32", "quarter": "int32", "year": "int16",
               "flow": "int8"}


def _finalise(frame, dataset_id):
    cfg = datasets.DATASETS[dataset_id]
    frame = frame.copy()
    for column, dtype in _INT_DTYPES.items():
        if column in frame.columns:
            frame[column] = frame[column].astype(dtype)
    for column in ("value_eur", "index_level", "mom_pct", "yoy_pct",
                   "gdp_eur", "gdp_huf", "eur_huf_rate", "eur_huf"):
        if column in frame.columns:
            frame[column] = frame[column].astype("float64")
    if "date" in frame.columns:
        frame["date"] = pd.to_datetime(frame["date"]).dt.date
    for column in _CATEGORICAL[dataset_id]:
        if column in frame.columns:
            frame[column] = frame[column].astype("category")
    frame = frame.sort_values(cfg["sort_columns"],
                              na_position="first").reset_index(drop=True)
    return frame


def merge_overwrite(existing, fresh, dataset_id):
    """Replace fresh periods in existing; keep everything else.

    Goods: historical KN-chain months are kept from ``existing``;
    fresh KA0130 months overwrite their months.
    """
    cfg = datasets.DATASETS[dataset_id]
    period_col = cfg["period_column"]
    if existing is None or existing.empty:
        return _finalise(fresh, dataset_id)
    fresh_periods = set(fresh[period_col].unique())
    kept = existing[~existing[period_col].isin(fresh_periods)]
    merged = pd.concat([kept, fresh], ignore_index=True)
    # Categorical categories may differ between frames; concat keeps
    # object dtype, _finalise re-categorises.
    return _finalise(merged, dataset_id)


def _dedupe_unknowns(unknowns):
    seen = {}
    for unknown in unknowns:
        seen[(unknown["dimension"], unknown["code"])] = unknown
    return [seen[key] for key in sorted(seen)]
