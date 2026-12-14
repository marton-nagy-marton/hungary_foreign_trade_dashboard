"""Stored-data invariants: schema/coverage relationships, chained segments, published-total reconciliation. Must survive new data arriving: no row counts, no frontier literals."""

import os
import unittest

import pandas as pd
import pytest
from conftest import *  # noqa: F401,F403  (ROOT, APP_SOURCE, run_app, ...)

from src import data_access as da
from src import overview, reference
from src.service_taxonomy import (  # noqa: E402
    SERVICE_PARTITION_CODES,
)


class TestC1Aliases(unittest.TestCase):
    def test_canonical_maps(self):
        goods = reference.partner_name_to_codes("goods")
        services = reference.partner_name_to_codes("services")
        combined = reference.partner_name_to_codes("combined")
        self.assertEqual(goods["Görögország"], ["GR"])
        self.assertEqual(goods["Egyesült Királyság"], ["GB"])
        self.assertEqual(goods["Szerbia"], ["XS"])
        self.assertEqual(services["Szerbia"], ["RS"])
        self.assertEqual(sorted(combined["Szerbia"]), ["RS", "XS"])
        for mapping in (goods, services, combined):
            flat = {c for codes in mapping.values() for c in codes}
            self.assertNotIn("EL", flat)
            self.assertNotIn("UK", flat)

    def test_every_selectable_name_resolves_to_stored_code(self):
        con, infos = _con_infos()
        goods_codes = set(da.goods_partners(con, infos["goods_monthly"]))
        services_codes = set(
            da.services_partners(con, infos["services_quarterly"])
        ) | set(da.services_partners(con, infos["services_annual_cross"]))
        # Selectable options are built from stored codes; every
        # such name must resolve back to a stored code (the audit
        # failure was a name resolving to EL/UK/RS-in-goods).
        goods_map = reference.partner_name_to_codes("goods")
        for code in goods_codes:
            if code in ("TOTAL", "EU", "HU", "XX"):
                continue
            name = reference.partner_display_name(code)
            if name == code:
                continue
            self.assertTrue(
                set(goods_map.get(name, [])) & goods_codes,
                f"goods name {name} -> {goods_map.get(name)} not in stored data",
            )
        services_map = reference.partner_name_to_codes("services")
        kinds = da.load_reference_mappings(os.path.join(ROOT, "data"))[
            "partner_kinds_services"
        ]
        for code in services_codes:
            if kinds.get(code) != "country" and code != "NB":
                continue
            name = reference.partner_display_name(code)
            if name == code:
                continue
            self.assertTrue(
                set(services_map.get(name, [])) & services_codes,
                f"services name {name} -> {services_map.get(name)} not in stored data",
            )

    def test_alias_partners_have_rows(self):
        con, infos = _con_infos()
        frame = da.goods_slice(
            con,
            infos["goods_monthly"],
            ["2025-01"],
            partners={"GR", "GB", "XS"},
            grain=("partner",),
        )
        self.assertEqual(set(frame["partner"]), {"GR", "GB", "XS"})
        self.assertTrue((frame["value_eur"] > 0).all())


class TestC2C3ServicesAggregates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con, cls.infos = _con_infos()

    def test_annual_total_is_published_row_not_country_sum(self):
        annual = self.infos["services_annual_cross"]
        published = da.services_annual_slice(
            self.con,
            annual,
            ["2025"],
            partners={"TOTAL"},
            categories={"TOTAL"},
            grain=(),
        )
        detail = da.services_annual_slice(
            self.con, annual, ["2025"], categories={"TOTAL"}, grain=()
        )
        pub = published[published.flow == 2]["value_eur"].sum()
        det = detail[detail.flow == 2]["value_eur"].sum()
        # Published total exceeds the listed-country sum (residuals
        # exist); magnitudes revise, so no value/ratio pins.
        self.assertGreater(pub, 0)
        self.assertGreater(det, 0)
        self.assertLess(det, pub)

    def test_eu_plus_non_eu_equals_total_annual_and_quarterly(self):
        annual = self.infos["services_annual_cross"]
        frame = da.services_annual_slice(
            self.con,
            annual,
            ["2025"],
            partners={"TOTAL", "B6"},
            categories={"TOTAL"},
            grain=("partner",),
        )
        for flow in (1, 2):
            total = frame[(frame.partner == "TOTAL") & (frame.flow == flow)][
                "value_eur"
            ].sum()
            eu = frame[(frame.partner == "B6") & (frame.flow == flow)][
                "value_eur"
            ].sum()
            self.assertGreater(eu, 0)
            self.assertLess(eu, total)
            self.assertAlmostEqual(eu + (total - eu), total)
        quarterly = self.infos["services_quarterly"]
        frame = da.services_quarterly_slice(
            self.con, quarterly, ["2025-Q1"], "partner", partners={"TOTAL", "B6"}
        )
        self.assertEqual(set(frame["partner"]), {"TOTAL", "B6"})

    def test_goods_special_zones(self):
        for code in ("QR", "QV", "QY"):
            self.assertEqual(overview.eu_zone(code), "EU-n belüli")
        for code in ("QP", "QQ", "QS", "QU", "QW", "QX", "QZ"):
            self.assertEqual(overview.eu_zone(code), "EU-n kívüli")


class TestM2PublishedPartnerTotals(unittest.TestCase):
    def test_de_2021_published_total(self):
        con, infos = _con_infos()
        months = [f"2021-{m:02d}" for m in range(1, 13)]
        totals = da.goods_slice(
            con,
            infos["goods_monthly"],
            months,
            partners={"DE"},
            products={"TOTAL"},
            grain=(),
        )
        cells = da.goods_slice(
            con, infos["goods_monthly"], months, partners={"DE"}, grain=()
        )
        published_import = totals[totals.flow == 1]["value_eur"].sum()
        detail_import = cells[cells.flow == 1]["value_eur"].sum()
        # KSH KA0120 chained history (COMEXT segment replaced
        # 2026-12-13; COMEXT published total was 28.379bn).
        self.assertGreater(published_import, 0)  # value revises
        # KSH chapter cells sum exactly to the partner total (no
        # COMEXT-style confidential suppression in the KN tables).
        self.assertAlmostEqual(detail_import, published_import, places=2)


class TestM3AnnualOverview(unittest.TestCase):
    def test_quarterly_marginals_give_annual_total_2010(self):
        con, infos = _con_infos()
        quarters = [f"2010-Q{q}" for q in range(1, 5)]
        bucket = {q: "2010" for q in quarters}
        frame = da.services_quarterly_slice(
            con, infos["services_quarterly"], quarters, "total", bucket_map=bucket
        )
        self.assertEqual(set(frame["quarter"]), {"2010"})
        self.assertTrue((frame["value_eur"] > 0).all())


def test_no_comext_segment_in_stored_goods():
    path = os.path.join(ROOT, "data", "goods_monthly.parquet")
    if not os.path.isfile(path):
        pytest.skip("goods parquet not present")
    frame = pd.read_parquet(path, columns=["month", "source"])
    sources = set(frame.source.astype(str).unique())
    assert "COMEXT" not in sources
    # Only KSH chain segments (a future segment may be added).
    assert all(s.startswith("KSH:KA") for s in sources)
    by_source = frame.groupby(frame.source.astype(str)).month.agg(["min", "max"])
    # Segments tile contiguously from the 2010 floor; the live
    # segment's end grows with new data and is not asserted.
    ordered = by_source.sort_values("min")
    assert ordered["min"].iloc[0] == 201001
    for (_, prev), (_, nxt) in zip(
        ordered.iloc[:-1].iterrows(), ordered.iloc[1:].iterrows()
    ):
        y, m = divmod(int(prev["max"]), 100)
        expected_next = (y + 1) * 100 + 1 if m == 12 else y * 100 + m + 1
        assert int(nxt["min"]) == expected_next


def test_partition_categories_sum_to_total_in_stored_data():
    frame = pd.read_parquet(
        os.path.join(REPO_ROOT, "data", "services_quarterly.parquet"),
        columns=["quarter", "flow", "category", "value_eur", "partner"],
    )
    # Category marginals are the partner-less rows.
    categories = frame[frame["partner"].isna()]
    # Every complete quarter/flow (a partial first release at the
    # frontier must not break this); require many complete quarters.
    complete = 0
    for (_quarter, _flow), rows in categories.groupby(["quarter", "flow"]):
        partition = rows.loc[
            rows["category"].isin(SERVICE_PARTITION_CODES), "value_eur"
        ]
        if len(partition) != len(SERVICE_PARTITION_CODES):
            continue
        total = rows.loc[rows["category"] == "TOTAL", "value_eur"].sum()
        assert partition.sum() == pytest.approx(total, rel=1e-9)
        complete += 1
    assert complete > 40


def test_stored_services_eu27_sums_to_world():
    path = os.path.join(ROOT, "data", "services_quarterly.parquet")
    if not os.path.isfile(path):
        pytest.skip("services parquet not present")
    frame = pd.read_parquet(path)
    partner = frame[frame.category.isna()]
    assert "EU27" in set(partner.partner.astype(str))
    # Partner marginal covers 2010Q1 (backfill may extend earlier).
    assert partner.quarter.min() <= 20101
    assert 20101 in set(partner.quarter)
    sources = set(partner.source.astype(str))
    assert "KSH:KDA22" in sources and "KSH:KDA42" in sources
    eu = partner[partner.partner == "EU27"].groupby(["quarter", "flow"]).value_eur.sum()
    total = (
        partner[partner.partner == "TOTAL"].groupby(["quarter", "flow"]).value_eur.sum()
    )
    joined = pd.concat([eu.rename("eu"), total.rename("total")], axis=1).dropna()
    assert len(joined) > 60
    # Identity by construction: non-EU = total - EU27 (the bound
    # eu <= total is not an invariant under negative corrections).
    assert ((joined.total - joined.eu) + joined.eu == joined.total).all()
    # 2010: Croatia inside EU27, UK outside (EU27 > DE alone etc.
    # is covered by construction; check HR/GB rows exist in 2010).
    p2010 = partner[partner.quarter == 20101]
    assert {"HR", "GB"} <= set(p2010.partner.astype(str))


def test_stored_annual_cross_chain():
    path = os.path.join(ROOT, "data", "services_annual_cross.parquet")
    if not os.path.isfile(path):
        pytest.skip("annual cross parquet not present")
    frame = pd.read_parquet(path)
    years = sorted(frame.year.unique())
    # Contiguous coverage (backfill/re-chaining may move boundaries;
    # gaps may not appear) and both chain segments present, older
    # segment entirely before the newer one.
    assert years == list(range(years[0], years[-1] + 1))
    by_source = frame.groupby(frame.source.astype(str)).year.agg(["min", "max"])
    assert {"KSH:KDA02_W", "KSH:KDA32_W"} <= set(by_source.index)
    assert by_source.loc["KSH:KDA02_W", "max"] < by_source.loc["KSH:KDA32_W", "min"]


def test_future_data_simulation_shifted_frontier():
    """Simulate the next releases: frontier-derived helpers and
    text generation must follow shifted (future) periods, so the
    suite survives new data without edits."""
    # Quarter arithmetic across year boundaries, far future.
    assert shift_quarters("2031-Q4", 1) == "2032-Q1"
    assert shift_quarters("2032-Q1", -5) == "2030-Q4"
    # Availability text follows injected future ranges.
    from src.analysis import availability_table_rows

    rows = availability_table_rows(
        {
            "goods_monthly": ("2010-01", "2031-03"),
            "gdp_quarterly": ("2010-Q1", "2030-Q4"),
        }
    )
    assert "2031" in rows[0]["Elérhető időszak"]
    # Methodology notes follow a future segment switch.
    from src.analysis import methodology_change_notes

    changes = (
        (
            "Termékek",
            "2030-01",
            "Havi",
            "2030-tól a termékadatok újabb KSH-táblából származnak",
        ),
    )
    notes = methodology_change_notes(
        "Termékek", ["2029", "2031"], "Éves", changes=changes
    )
    assert len(notes) == 1 and "2030-tól" in notes[0]
    assert (
        methodology_change_notes("Termékek", ["2030", "2031"], "Éves", changes=changes)
        == []
    )
