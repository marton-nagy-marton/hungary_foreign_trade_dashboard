# -*- coding: utf-8 -*-
"""Services chaining + EU-27 fixed composition (Márton 2026-12-13).

EU/non-EU always EU-27_2020 membership: UK non-EU, Croatia EU,
every period, both domains.  Services EU is the derived EU27
country-sum row; non-EU = TOTAL - EU27.
"""
import os
import pathlib
import sys

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import fetchers  # noqa: E402
from src.reference import (  # noqa: E402
    AGGREGATES, EU_MEMBERS_HU_NELKUL, SERVICES_PUBLISHED_AGGREGATES)


def test_eu27_membership_fixed():
    assert "HR" in EU_MEMBERS_HU_NELKUL
    assert "GB" not in EU_MEMBERS_HU_NELKUL
    assert set(fetchers.EU27_MEMBER_CODES) == set(EU_MEMBERS_HU_NELKUL)
    assert "GB" in AGGREGATES["EU-n kívüli országok"]
    assert "HR" in AGGREGATES["Európai Unió"]


def test_services_eu_uses_derived_eu27_not_published():
    assert SERVICES_PUBLISHED_AGGREGATES["Európai Unió"] == ((1, "EU27"),)
    assert SERVICES_PUBLISHED_AGGREGATES["EU-n kívüli országok"] == (
        (1, "TOTAL"), (-1, "EU27"))


def test_add_eu27_rows_uk_out_hr_in_2010():
    frame = pd.DataFrame({
        "quarter": [20101] * 5, "flow": [2] * 5,
        "partner": ["DE", "HR", "GB", "US", "TOTAL"],
        "category": [None] * 5,
        "value_eur": [100.0, 10.0, 50.0, 40.0, 200.0],
        "source": ["KSH:KDA22"] * 5})
    out = fetchers.add_eu27_rows(frame, "quarter")
    eu27 = out[out.partner == "EU27"]
    assert len(eu27) == 1
    assert eu27.value_eur.iloc[0] == 110.0  # DE + HR, not GB
    total = out[out.partner == "TOTAL"].value_eur.iloc[0]
    assert eu27.value_eur.iloc[0] + (total - 110.0) == total


def test_partner_transform_total_codes():
    assert fetchers._services_partner_transform("K271_W1") == "TOTAL"
    assert fetchers._services_partner_transform("K271_Z9") == "TOTAL"
    assert fetchers._services_partner_transform("K271_GB") == "GB"


def test_stored_services_eu27_sums_to_world():
    path = os.path.join(ROOT, "data", "services_quarterly.parquet")
    if not os.path.isfile(path):
        pytest.skip("services parquet not present")
    frame = pd.read_parquet(path)
    partner = frame[frame.category.isna()]
    if "EU27" not in set(partner.partner.astype(str)):
        pytest.skip("EU27 derived rows not built yet")
    # Partner marginal from 2010Q1 (KDA22 chain).
    assert partner.quarter.min() == 20101
    sources = set(partner.source.astype(str))
    assert "KSH:KDA22" in sources and "KSH:KDA42" in sources
    eu = partner[partner.partner == "EU27"].groupby(
        ["quarter", "flow"]).value_eur.sum()
    total = partner[partner.partner == "TOTAL"].groupby(
        ["quarter", "flow"]).value_eur.sum()
    joined = pd.concat([eu.rename("eu"), total.rename("total")],
                       axis=1).dropna()
    assert len(joined) > 60
    assert (joined.eu <= joined.total).all()
    # 2010: Croatia inside EU27, UK outside (EU27 > DE alone etc.
    # is covered by construction; check HR/GB rows exist in 2010).
    p2010 = partner[partner.quarter == 20101]
    assert {"HR", "GB"} <= set(p2010.partner.astype(str))


def test_stored_annual_cross_chain():
    path = os.path.join(ROOT, "data", "services_annual_cross.parquet")
    if not os.path.isfile(path):
        pytest.skip("annual cross parquet not present")
    frame = pd.read_parquet(path)
    if frame.year.min() > 2017:
        pytest.skip("KDA02_W segment not built yet")
    assert frame.year.min() == 2017
    by_source = frame.groupby(frame.source.astype(str)).year.agg(
        ["min", "max"])
    assert by_source.loc["KSH:KDA02_W", "max"] == 2018
    assert by_source.loc["KSH:KDA32_W", "min"] == 2019


def test_methodology_source_descriptions_cover_chained_tables():
    # Generated from chain/vintage metadata in app.py, not hardcoded.
    app_text = pathlib.Path(ROOT, "app.py").read_text(encoding="utf-8")
    assert "def source_descriptions()" in app_text
    assert "segment_range_text(GOODS_SEGMENTS)" in app_text
    assert "segment_range_text(SERVICES_PARTNER_SEGMENTS)" in app_text
    assert "segment_range_text(SERVICES_ANNUAL_SEGMENTS)" in app_text
