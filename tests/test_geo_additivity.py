"""Geo-aggregate additivity: continents + residual = world, EU + non-EU = world, era-code regressions."""

import os

import pandas as pd
import pytest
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


# --- Overlapping geo selections are a union (bug 2026-12-14) --------
# EU + non-EU gave non-EU alone in one selection order and
# world + EU in the other: signed terms were collapsed into a dict
# by partner code, last coefficient winning.  Selections must be
# order-independent unions with no double-counting.

def test_services_aggregate_union_is_order_independent():
    import itertools

    from src.reference import (
        combine_partner_terms,
        services_aggregate_union_terms,
    )

    # Coefficients cancel, never overwrite.
    assert combine_partner_terms([(1, "EU27"), (-1, "EU27")]) == ()
    assert combine_partner_terms([(-1, "EU27"), (1, "EU27")]) == ()

    world = ((1, "TOTAL"),)
    cases = [
        (["Európai Unió", "EU-n kívüli országok"], world),
        (["Világ összesen", "Európai Unió"], world),
        (["Világ összesen", "EU-n kívüli országok"], world),
        (["Európa", "EU-n kívüli országok"], world),
        (CONTINENTS + ["Egyéb és nem részletezett országok"], world),
        (["Európa", "Európai Unió"], ((1, "CT_EUR"),)),
        (["Európai Unió"], ((1, "EU27"),)),
        (["EU-n kívüli országok"], ((1, "TOTAL"), (-1, "EU27"))),
    ]
    for selection, expected in cases:
        for permutation in itertools.permutations(selection):
            terms = services_aggregate_union_terms(list(permutation))
            assert combine_partner_terms(terms) == \
                combine_partner_terms(expected), permutation
    # Disjoint aggregates simply add.
    terms = services_aggregate_union_terms(["Ázsia", "Európai Unió"])
    assert combine_partner_terms(terms) == \
        combine_partner_terms([(1, "CT_ASI"), (1, "EU27")])


def test_services_aggregate_union_values_on_stored_data():
    # Evaluate union terms against the stored rows (latest complete
    # year derived from the data, never pinned): quarterly marginal
    # and annual cross must both give world for EU + non-EU in
    # either order, and Europe for Európa + EU.
    from src.reference import services_aggregate_union_terms

    def evaluate(totals, selection):
        return sum(
            coeff * totals.get(code, 0.0)
            for coeff, code in services_aggregate_union_terms(selection)
        )

    quarterly = _services_quarterly()
    partner = quarterly[quarterly.category.isna()]
    years = partner[partner.partner == "TOTAL"].groupby(
        partner.quarter // 10).quarter.nunique()
    year = int(years[years == 4].index.max())
    for flow in (1, 2):
        totals = partner[
            (partner.quarter // 10 == year) & (partner.flow == flow)
        ].groupby("partner").value_eur.sum()
        world = totals["TOTAL"]
        for selection in (
            ["Európai Unió", "EU-n kívüli országok"],
            ["EU-n kívüli országok", "Európai Unió"],
            ["Világ összesen", "Európai Unió"],
            CONTINENTS + ["Egyéb és nem részletezett országok"],
        ):
            assert evaluate(totals, selection) == \
                pytest.approx(world, rel=1e-9), selection
        assert evaluate(totals, ["Európa", "Európai Unió"]) == \
            pytest.approx(totals["CT_EUR"], rel=1e-9)

    annual = _services_annual()
    cross = annual[annual.category == "TOTAL"]
    year = int(cross.year.max())
    for flow in (1, 2):
        totals = cross[
            (cross.year == year) & (cross.flow == flow)
        ].groupby("partner").value_eur.sum()
        for selection in (
            ["Európai Unió", "EU-n kívüli országok"],
            ["EU-n kívüli országok", "Európai Unió"],
        ):
            assert evaluate(totals, selection) == \
                pytest.approx(totals["TOTAL"], rel=1e-9), selection


def test_services_aggregate_coverage_for_detail_codes():
    from src.reference import services_aggregate_covers_code as covers

    # Member country: inside EU and Európa, outside non-EU/residual.
    assert covers("Európai Unió", "DE")
    assert covers("Európa", "DE")
    assert not covers("EU-n kívüli országok", "DE")
    assert not covers("Egyéb és nem részletezett országok", "DE")
    # V4 members are not inside non-EU: V4 + non-EU must keep them.
    for code in ("CZ", "SK", "PL"):
        assert not covers("EU-n kívüli országok", code)
    # Non-member: inside non-EU, outside EU.
    assert covers("EU-n kívüli országok", "GB")
    assert not covers("Európai Unió", "GB")
    # Unspecified amount: inside world/non-EU/residual only.
    assert covers("Világ összesen", "NB")
    assert covers("EU-n kívüli országok", "NB")
    assert covers("Egyéb és nem részletezett országok", "NB")
    assert not covers("Európai Unió", "NB")


def test_goods_aggregate_code_union_is_order_independent():
    # Goods selections resolve to a plain code set union.
    world = set(AGGREGATES["Világ összesen"])
    assert set(AGGREGATES["Európai Unió"]) | \
        set(AGGREGATES["EU-n kívüli országok"]) == world
    continents = set().union(*(set(AGGREGATES[name]) for name in CONTINENTS))
    assert continents | set(
        AGGREGATES["Egyéb és nem részletezett országok"]) == world
    # Európa + EU = Európa plus the intra-EU special codes, which
    # are in the EU aggregate but in no continent list.
    assert set(AGGREGATES["Európa"]) | \
        set(AGGREGATES["Európai Unió"]) == \
        set(AGGREGATES["Európa"]) | {"QR", "QV", "QY"}


def _first_kpi_value(at):
    import re

    for element in at.markdown:
        if 'class="kpi-cim"' in element.value:
            match = re.search(r'kpi-ertek">([^<]+)<', element.value)
            assert match, element.value
            return match.group(1)
    raise AssertionError("no KPI card rendered")


def test_geo_selection_order_does_not_change_kpi():
    # Live bug repro: services, EU + non-EU vs non-EU + EU must both
    # equal the world KPI; same for the pooled domain.
    year = str(latest_complete_year())
    for domain in ("Szolgáltatások", "Együtt"):
        values = {}
        for label, selection in (
            ("world", ["Világ összesen"]),
            ("eu_first", ["Európai Unió", "EU-n kívüli országok"]),
            ("noneu_first", ["EU-n kívüli országok", "Európai Unió"]),
            ("world_eu", ["Világ összesen", "Európai Unió"]),
        ):
            at = run_app(base_state(
                domain, "Földrajzi bontás", "Éves", year, year,
                geo_selected_partners=selection))
            values[label] = _first_kpi_value(at)
        assert values["eu_first"] == values["world"], (domain, values)
        assert values["noneu_first"] == values["world"], (domain, values)
        assert values["world_eu"] == values["world"], (domain, values)


def _country_absent_from_services_annual():
    goods = pd.read_parquet(os.path.join(ROOT, "data", "goods_monthly.parquet"))
    annual = _services_annual()
    absent = sorted(set(goods.partner.astype(str)) - set(annual.partner))
    # A real selectable country, not a special/aggregate code.
    from src.reference import partner_display_name

    for code in absent:
        name = partner_display_name(code)
        if len(code) == 2 and name != code:
            return code, name
    raise AssertionError("no goods country absent from services annual cross")


def test_country_absent_from_services_annual_renders_kpi():
    # Live crash: pooled annual geo filter to a country not
    # reported separately in the services files raised TypeError
    # (string multiply) in _apply_terms on the empty services slice.
    _code, name = _country_absent_from_services_annual()
    year = str(latest_complete_year())
    for domain in ("Együtt", "Szolgáltatások"):
        at = run_app(base_state(
            domain, "Földrajzi bontás", "Éves", year, year,
            geo_selected_partners=[name]))
        assert not at.exception, (domain, name, at.exception)
        _first_kpi_value(at)


def test_absent_country_selection_order_does_not_change_kpi():
    _code, name = _country_absent_from_services_annual()
    year = str(latest_complete_year())
    values = {}
    for label, selection in (
        ("absent_first", [name, "Európai Unió"]),
        ("eu_first", ["Európai Unió", name]),
        ("noneu_first", ["EU-n kívüli országok", name]),
        ("absent_noneu", [name, "EU-n kívüli országok"]),
    ):
        at = run_app(base_state(
            "Együtt", "Földrajzi bontás", "Éves", year, year,
            geo_selected_partners=selection))
        assert not at.exception, (label, at.exception)
        values[label] = _first_kpi_value(at)
    assert values["absent_first"] == values["eu_first"], values
    assert values["noneu_first"] == values["absent_noneu"], values


def test_empty_services_slice_has_numeric_value_dtype():
    from src import data_access as da

    code, _name = _country_absent_from_services_annual()
    con, infos = con_infos()
    year = str(latest_complete_year())
    frame = da.services_annual_slice(
        con, infos["services_annual_cross"], [year],
        partners={code}, categories={"TOTAL"}, grain=("partner",))
    assert frame.empty
    assert pd.api.types.is_numeric_dtype(frame["value_eur"])
    assert pd.api.types.is_bool_dtype(frame["provisional"])
