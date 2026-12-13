# -*- coding: utf-8 -*-
"""Constant-price (deflation) logic for goods and services.

Base period = ONE common base quarter for goods and services: the
latest quarter observed in both deflators (KE monthly frontier and
SG quarterly frontier otherwise differ, e.g. 2026-10 vs 2026Q2,
which mixed two price bases in Együtt sums -- Márton 2026-12-13).
For goods the base level/FX are the base quarter's averages. For a
nominal EUR value V in period t:

    V_const = V * (E_t / E_base) / (P_t / P_base)

where P is the HUF-based price index level (KE chain for goods, SG
output-price proxy for services) and E is the MNB period-average
EUR/HUF rate. The FX ratio converts EUR->HUF at the period rate,
deflates by the HUF index, and converts back at the latest-period
rate; deflating EUR values directly with a HUF index would misstate
volume growth by several percentage points in high-FX-move years
(findings §2).

Provisional carry-last (decision D5b): when the trade period is newer
than the index FRONTIER (routine for services, where SG lags one
quarter; exceptional for goods), the last index level is carried over
and the result is flagged ``provisional``. Periods after the base
quarter but with an observed index deflate exactly and are not
provisional. The FX ratio for carried periods is frozen at the base
period until the real index lands.

Mappings are manual reference tables (data/reference/*.csv):
KN2 chapter -> SITC subgroup (KE), EBOPS category -> SG activity +
scope. Categories with no proxy map to the SG TOTAL index and are
flagged ``quality=no_proxy_total_fallback`` in the mapping table --
never silently.
"""

from __future__ import annotations

import csv
import os

from src import datasets


def _read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def load_goods_mapping(root=None):
    """{kn2_chapter: sitc_subgroup} from the reference CSV."""
    path = os.path.join(datasets.reference_dir(root),
                        "deflator_goods_sitc_mapping.csv")
    return {row["kn2"].strip().zfill(2): row["sitc"].strip()
            for row in _read_csv(path)}


def load_services_mapping(root=None):
    """{ebops_code: {"sg": activity, "scope": scope, "quality": q}}."""
    path = os.path.join(datasets.reference_dir(root),
                        "deflator_services_sg_mapping.csv")
    return {row["ebops"].strip(): {
                "sg": row["sg"].strip(),
                "sg_fallback": (row.get("sg_fallback") or "TOTAL").strip(),
                "scope": row["scope"].strip(),
                "quality": row.get("quality", "").strip()}
            for row in _read_csv(path)}


class _Index:
    """Level lookup with common-base-quarter base + carry-last."""

    def __init__(self, levels, base_period=None, base_levels=None,
                 base_fx=None):
        # levels: {(period_int, series_key): level}
        # base_levels: {series_key: level} overriding the base-period
        # level (goods: base-quarter average of monthly levels).
        self.levels = levels
        self.periods = sorted({p for p, _ in levels})
        self.frontier_period = self.periods[-1] if self.periods else None
        self.base_period = (base_period if base_period in self.periods
                            else self.frontier_period)
        self.base_levels = base_levels or {}
        self.base_fx = base_fx

    def level(self, period, key):
        """(level, carried) -- carry last available <= period."""
        if (period, key) in self.levels:
            return self.levels[(period, key)], False
        earlier = [p for p in self.periods
                   if p < period and (p, key) in self.levels]
        if not earlier:
            return None, False
        return self.levels[(max(earlier), key)], True

    def factor(self, period, key, fx_by_period):
        """(multiplier, provisional) for one period/series.

        fx_by_period: {period_int: MNB period-average rate}. Periods
        before the index starts return (nan, False): no backward
        extrapolation.
        """
        if not self.periods or period < self.periods[0]:
            return float("nan"), False
        level_t, carried = self.level(period, key)
        level_base = self.base_levels.get(key)
        if not level_base:
            level_base, _ = self.level(self.base_period, key)
        if not level_t or not level_base:
            return float("nan"), carried
        provisional = carried or period > self.frontier_period
        factor = level_base / level_t
        fx_t = fx_by_period.get(period)
        fx_base = self.base_fx or fx_by_period.get(self.base_period)
        if provisional:
            pass  # FX frozen at base along with the carried index
        elif fx_t and fx_base:
            factor *= fx_t / fx_base
        return factor, provisional


def _fx_lookup(fx_rows, freq):
    """{period_int: rate} from daily MNB rows.

    Accepts [(date, rate)] pairs or the mnb_eur_huf_daily DataFrame
    (date / eur_huf columns).
    """
    from src.mnb import period_averages

    if hasattr(fx_rows, "itertuples"):
        fx_rows = [(row.date, float(row.eur_huf))
                   for row in fx_rows.itertuples(index=False)]

    averages = period_averages(fx_rows)
    lookup = {}
    for (kind, period), rate in averages.items():
        if kind != freq:
            continue
        if freq == "M":
            lookup[datasets.parse_month_str(period)] = rate
        elif freq == "Q":
            lookup[datasets.parse_quarter_str(period)] = rate
    return lookup


def deflate_goods(frame, price_frame, fx_rows, *, mapping=None,
                  partner_groups=None, base_quarter=None):
    """Add value_const_eur / provisional / deflator_group to a goods frame.

    frame: month (YYYYMM int), product (KN2 or TOTAL), flow, value_eur;
    optional partner column -- when ``partner_groups`` ({partner:
    TOTAL/EU/NON_EU}) is given, the partner-group index dimension is
    used, otherwise the TOTAL partner group. Product TOTAL and
    unmapped chapters use the SITC TOTAL index.
    """
    mapping = mapping if mapping is not None else load_goods_mapping()
    levels = {}
    for row in price_frame.itertuples(index=False):
        levels[(int(row.month),
                (int(row.flow), str(row.partner_group), str(row.group)))] = \
            float(row.index_level)
    base_levels, base_fx = {}, None
    if base_quarter:
        year, q = divmod(int(base_quarter), 10)
        months = [year * 100 + m for m in range(3 * q - 2, 3 * q + 1)]
        by_key = {}
        for (period, key), level in levels.items():
            if period in months:
                by_key.setdefault(key, []).append(level)
        base_levels = {k: sum(v) / len(v) for k, v in by_key.items()
                       if len(v) == 3}
        base_fx = _fx_lookup(fx_rows, "Q").get(int(base_quarter))
    index = _Index(levels, base_levels=base_levels or None,
                   base_fx=base_fx)
    fx = _fx_lookup(fx_rows, "M")

    result = frame.copy()
    factors, flags, groups = [], [], []
    for row in result.itertuples(index=False):
        data = row._asdict()
        product = str(data.get("product", "TOTAL"))
        group = mapping.get(product, "TOTAL")
        partner_group = "TOTAL"
        if partner_groups and data.get("partner") is not None:
            partner_group = partner_groups.get(str(data["partner"]), "TOTAL")
        key = (int(data["flow"]), partner_group, group)
        factor, provisional = index.factor(int(data["month"]), key, fx)
        if factor != factor:  # NaN: fall back to TOTAL/TOTAL index
            factor, provisional = index.factor(
                int(data["month"]), (int(data["flow"]), "TOTAL", "TOTAL"), fx)
            group = "TOTAL"
        factors.append(factor)
        flags.append(provisional)
        groups.append(group)
    result["value_const_eur"] = result["value_eur"] * factors
    result["provisional"] = flags
    result["deflator_group"] = groups
    result["deflator_base_period"] = (
        datasets.quarter_str(base_quarter) if base_quarter
        else datasets.month_str(index.base_period)
        if index.base_period else None)
    return result


def deflate_services(frame, price_frame, fx_rows, *, mapping=None,
                     base_quarter=None):
    """Add value_const_eur / provisional / deflator_group to services frame.

    frame: quarter (YYYYQ int), category (EBOPS code), value_eur
    (flow is not used: the SG proxy has no flow dimension, the same
    index deflates exports and imports -- an explicit approximation).
    Unmapped categories use the SG TOTAL index per the mapping table.
    """
    mapping = mapping if mapping is not None else load_services_mapping()
    levels = {}
    for row in price_frame.itertuples(index=False):
        levels[(int(row.quarter), (str(row.scope), str(row.group)))] = \
            float(row.index_level)
    index = _Index(levels, base_period=base_quarter)
    fx = _fx_lookup(fx_rows, "Q")

    result = frame.copy()
    factors, flags, groups = [], [], []
    for row in result.itertuples(index=False):
        data = row._asdict()
        category = str(data.get("category", "TOTAL"))
        entry = mapping.get(category, {"sg": "TOTAL", "scope": "B-B"})
        factor, provisional = float("nan"), False
        for activity in (entry["sg"], entry.get("sg_fallback", "TOTAL"),
                         "TOTAL"):
            factor, provisional = index.factor(
                int(data["quarter"]), (entry["scope"], activity), fx)
            if factor == factor:
                entry = {"sg": activity, "scope": entry["scope"]}
                break
        factors.append(factor)
        flags.append(provisional)
        groups.append(entry["sg"])
    result["value_const_eur"] = result["value_eur"] * factors
    result["provisional"] = flags
    result["deflator_group"] = groups
    result["deflator_base_period"] = (
        datasets.quarter_str(index.base_period) if index.base_period else None)
    return result
