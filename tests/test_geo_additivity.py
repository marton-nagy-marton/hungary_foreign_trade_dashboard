"""Geo-aggregate additivity: continents + residual = world, EU + non-EU = world, era-code regressions."""

import os

import pandas as pd
from conftest import *  # noqa: F401,F403  (ROOT, APP_SOURCE, run_app, ...)

from src.reference import AGGREGATES, CONTINENT_MEMBERS, SERVICES_PUBLISHED_AGGREGATES  # noqa: E402

CONTINENTS = ["Európa", "Ázsia", "Afrika", "Észak-Amerika", "Dél-Amerika", "Óceánia"]


CT_CODES = ["CT_EUR", "CT_ASI", "CT_AFR", "CT_NAM", "CT_SAM", "CT_OCE", "CT_RES"]


def _services_quarterly():
    frame = pd.read_parquet(os.path.join(ROOT, "data", "services_quarterly.parquet"))
    frame = frame[frame.partner.notna()].copy()
    frame["partner"] = frame.partner.astype(str)
    return frame


def _services_annual():
    frame = pd.read_parquet(os.path.join(ROOT, "data", "services_annual_cross.parquet"))
    frame["partner"] = frame.partner.astype(str)
    frame["category"] = frame.category.astype(str)
    return frame


def test_continent_aggregates_read_derived_rows():
    for name in CONTINENTS + ["Egyéb és nem részletezett országok"]:
        terms = SERVICES_PUBLISHED_AGGREGATES[name]
        assert len(terms) == 1 and terms[0][1].startswith("CT_"), name
    # Raw era-dependent codes must never be read directly again.
    read_codes = {
        code
        for terms in SERVICES_PUBLISHED_AGGREGATES.values()
        for _coeff, code in terms
    }
    assert not read_codes & {"S1", "F1", "F2", "A2", "A7", "E1", "E8", "XQ"}


def test_services_quarterly_continents_plus_residual_equals_total():
    frame = _services_quarterly()
    grouped = (
        frame[frame.partner.isin(CT_CODES + ["TOTAL"])]
        .groupby(["quarter", "flow", "partner"])
        .value_eur.sum()
        .unstack(fill_value=0)
    )
    assert set(CT_CODES) <= set(grouped.columns)
    diff = grouped[CT_CODES].sum(axis=1) - grouped["TOTAL"]
    assert diff.abs().max() < 1.0


def test_services_annual_continents_plus_residual_equals_total():
    frame = _services_annual()
    grouped = (
        frame[frame.partner.isin(CT_CODES + ["TOTAL"])]
        .groupby(["year", "flow", "category", "partner"])
        .value_eur.sum()
        .unstack(fill_value=0)
    )
    assert set(CT_CODES) <= set(grouped.columns)
    diff = grouped[CT_CODES].sum(axis=1) - grouped["TOTAL"]
    assert diff.abs().max() < 1.0


def test_asia_nonzero_before_2019():
    # Regression: S1 does not exist in KDA22; Ázsia was zero
    # 2010-2018.  Derived CT_ASI reads F2 there.
    frame = _services_quarterly()
    asia = frame[(frame.partner == "CT_ASI") & (frame.quarter < 20191)]
    assert len(asia)
    per_period = asia.groupby(["quarter", "flow"]).value_eur.sum()
    assert (per_period != 0).all()
    annual = _services_annual()
    asia_annual = annual[
        (annual.partner == "CT_ASI")
        & (annual.year < 2019)
        & (annual.category == "TOTAL")
    ]
    assert len(asia_annual)
    assert (asia_annual.groupby(["year", "flow"]).value_eur.sum() > 0).all()


def test_africa_is_not_south_america_before_2019():
    # Regression: annual F1 meant Dél-Amerika in KDA02_W.
    annual = _services_annual()
    total = annual[annual.category == "TOTAL"]
    grouped = (
        total.groupby(["year", "flow", "partner"]).value_eur.sum().unstack(fill_value=0)
    )
    for year in (2017, 2018):
        for flow in (1, 2):
            # Africa must not be the South-America series (era-code
            # regression); exact ordering is not the invariant.
            assert (
                grouped.loc[(year, flow), "CT_AFR"]
                != grouped.loc[(year, flow), "CT_SAM"]
            )
            assert grouped.loc[(year, flow), "CT_AFR"] > 0


def test_goods_continents_plus_residual_equals_world():
    frame = pd.read_parquet(os.path.join(ROOT, "data", "goods_monthly.parquet"))
    frame["partner"] = frame.partner.astype(str)
    frame["product"] = frame["product"].astype(str)
    frame["year"] = frame.month // 100
    totals = frame[frame["product"] == "TOTAL"]
    world_codes = [c for c in AGGREGATES["Világ összesen"] if c not in ("QY", "QZ")]
    continent_codes = [c for name in CONTINENTS for c in AGGREGATES[name]]
    residual_codes = [
        c
        for c in AGGREGATES["Egyéb és nem részletezett országok"]
        if c not in ("QY", "QZ")
    ]
    # Partition: disjoint and covering the world code set.
    assert not set(continent_codes) & set(residual_codes)
    assert set(continent_codes) | set(residual_codes) == set(world_codes)
    grouped = (
        totals.groupby(["year", "flow", "partner"])
        .value_eur.sum()
        .unstack(fill_value=0)
    )
    world = grouped.reindex(columns=world_codes).sum(axis=1)
    parts = grouped.reindex(columns=continent_codes + residual_codes).sum(axis=1)
    assert (world - parts).abs().max() < 1.0
    eu = grouped.reindex(
        columns=[c for c in AGGREGATES["Európai Unió"] if c != "QY"]
    ).sum(axis=1)
    non_eu = grouped.reindex(
        columns=[c for c in AGGREGATES["EU-n kívüli országok"] if c != "QZ"]
    ).sum(axis=1)
    assert (world - eu - non_eu).abs().max() < 1.0


def test_add_continent_rows_era_mapping_and_idempotent():
    import fetchers

    rows = []
    # Old era (KDA22): Ázsia=F2; new era (KDA42): Ázsia=S1, and
    # F2 there would be a different (African residual) code that
    # must not leak into Ázsia.
    for source, asia_code in (("KSH:KDA22", "F2"), ("KSH:KDA42", "S1")):
        extra = (("F2", 3.0),) if source == "KSH:KDA42" else ()
        for partner, value in (
            (("TOTAL", 100.0), ("E1", 40.0), (asia_code, 10.0))
            + extra
            + (("US", 20.0), ("BR", 5.0), ("ZA", 2.0), ("AU", 1.0))
        ):
            rows.append(
                {
                    "quarter": 20181,
                    "flow": 2,
                    "partner": partner,
                    "category": None,
                    "value_eur": value,
                    "source": source,
                }
            )
    frame = pd.DataFrame(rows)
    out = fetchers.add_continent_rows(frame, "quarter")
    asia = out[out.partner == "CT_ASI"].set_index("source").value_eur
    assert asia["KSH:KDA22"] == 10.0
    assert asia["KSH:KDA42"] == 10.0
    residual = out[out.partner == "CT_RES"].set_index("source").value_eur
    # 100 - (40+10+20+5+2+1) = 22 in both eras.
    assert (residual == 22.0).all()
    again = fetchers.add_continent_rows(out, "quarter")
    assert len(again) == len(out)


def test_continent_member_lists_cover_services_countries():
    # Every services country code belongs to exactly one continent
    # list, except NB (unspecified by construction).
    reference = pd.read_csv(
        os.path.join(ROOT, "data", "reference", "partners_services.csv")
    )
    countries = set(
        reference[reference.kind == "country"].partner_code.dropna().astype(str)
    )
    union = set()
    for members in CONTINENT_MEMBERS.values():
        assert not union & set(members)
        union |= set(members)
    # XS is the goods alias of RS (Serbia) in the member lists.
    union.discard("XS")
    if "RS" in countries:
        union.add("RS")
    uncovered = countries - union
    # Only unspecified-by-construction codes may be uncovered; a new
    # real country must be added to a continent list (tripwire).
    unspecified = set(
        reference[
            reference.name_hu.str.contains(
                "nem bontható|nem részletezett", case=False, na=False
            )
        ]
        .partner_code.dropna()
        .astype(str)
    )
    assert uncovered <= unspecified, uncovered
