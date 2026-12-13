"""Tests for the KSH migration: analysis rules + tolerant data access.

Synthetic fixtures follow the design-plan schemas (goods_monthly,
services_quarterly marginals, services_annual_cross, price indices,
GDP, MNB, vintage JSON) so the app logic is verified before the real
datasets land.
"""

import json
import os
import tempfile
import unittest

import pandas as pd

from src import data_access as da
from src.analysis import (
    VALUE_CONSTANT,
    VALUE_CURRENT,
    VALUE_GDP,
    VALUE_SHARE,
    allowed_frequencies,
    allowed_value_types,
    availability_lines,
    constant_price_label,
    crosses_seam,
    deflate_value,
    latest_common_period,
    provisional_periods,
    provisional_warning_hu,
)
from src.overview import eu_zone, flow_totals, kpi_summary, ranked_items
from src.product_taxonomy import (
    TAXONOMY_LEVELS,
    product_categories,
    product_category_names,
    product_codes_for_categories,
)
from src.reference import KN2_NAMES


def write_parquet(frame, path):
    frame.to_parquet(path, index=False)


class TaxonomyTests(unittest.TestCase):
    def test_kn2_taxonomy_drops_confidential_00(self):
        self.assertEqual(TAXONOMY_LEVELS, ("Áttekintő szint", "Részletes (KN2)"))
        self.assertNotIn("00", KN2_NAMES)
        detailed = product_category_names("Részletes (KN2)")
        self.assertNotIn("00", detailed)
        self.assertEqual(len(product_categories("Áttekintő szint")), 26)
        overview = product_category_names("Áttekintő szint")
        self.assertEqual(set(overview), set(detailed))
        self.assertEqual(overview["97"], "Művészeti és egyéb termékadatok")
        # Legacy level name still accepted.
        self.assertEqual(
            product_category_names("Részletes (HS2)"), detailed)
        self.assertEqual(
            product_codes_for_categories(
                "Áttekintő szint", ["Vasúti és közúti járművek"]),
            {"86", "87"},
        )


class AnalysisRuleTests(unittest.TestCase):
    def test_control_matrix(self):
        self.assertEqual(
            allowed_frequencies("Termékek", "Földrajzi bontás"),
            ("Havi", "Negyedéves", "Éves"))
        self.assertEqual(
            allowed_frequencies("Szolgáltatások", "Földrajzi bontás"),
            ("Éves",))
        self.assertEqual(
            allowed_frequencies("Szolgáltatások", "Áttekintés"),
            ("Negyedéves", "Éves"))
        self.assertEqual(
            allowed_frequencies("Együtt", "Összehasonlítás"), ("Éves",))

    def test_value_types_gdp_quarterly_yearly_only(self):
        self.assertNotIn(VALUE_GDP, allowed_value_types("Havi"))
        self.assertIn(VALUE_GDP, allowed_value_types("Negyedéves"))
        self.assertIn(VALUE_GDP, allowed_value_types("Éves"))
        self.assertNotIn(
            VALUE_CONSTANT,
            allowed_value_types("Éves", has_deflator=False))
        self.assertEqual(
            allowed_value_types("Havi", has_deflator=False, has_gdp=False),
            [VALUE_CURRENT, VALUE_SHARE])

    def test_constant_price_label_is_dynamic_todays_prices(self):
        self.assertEqual(
            constant_price_label("2026-10", "Havi"), "2026-10")
        self.assertEqual(
            constant_price_label("2026-01", "Havi"), "2026-01")
        self.assertEqual(
            constant_price_label("2026-Q3", "Negyedéves"),
            "2026 Q3")

    def test_deflate_value_fx_adjusted_base_is_identity(self):
        # At the base period constant == current.
        self.assertAlmostEqual(
            deflate_value(100.0, 120.0, 120.0, 400.0, 400.0), 100.0)
        # HUF index doubled, HUF weakened 300->400: EUR constant value
        # = 100 * (300/400) / (60/120) = 150.
        self.assertAlmostEqual(
            deflate_value(100.0, 60.0, 120.0, 300.0, 400.0), 150.0)

    def test_common_period_and_provisional_and_seam(self):
        self.assertEqual(
            latest_common_period(
                ["2026-Q2", "2026-Q3", "2026-Q4"], ["2026-Q2", "2026-Q3"]),
            "2026-Q3")
        self.assertEqual(
            provisional_periods(["2026-Q2", "2026-Q3"], ["2026-Q1", "2026-Q2"]),
            ["2026-Q3"])
        self.assertTrue(crosses_seam("2022-06", "Havi"))
        self.assertFalse(crosses_seam("2023-06", "Havi"))
        warning = provisional_warning_hu(
            "Szolgáltatások", "2026-Q3", "Negyedéves", "2026-Q2")
        self.assertIn("előzetes", warning)
        self.assertIn("2026. II. negyedév", warning)

    def test_availability_lines_skip_missing_and_flag_provisional(self):
        lines = availability_lines({
            "goods_monthly": ("2010-01", "2026-10"),
            "services_annual": ("2019", "2025"),
            "constant_services": ("2008-Q1", ("2026-Q3", True)),
            "gdp_quarterly": None,
        })
        labels = [label for label, _ in lines]
        self.assertEqual(labels[0], "Termékek — havi")
        self.assertIn("Szolgáltatások — éves bontás (ország és kategória szerint)", labels)
        self.assertNotIn("GDP %-ában — negyedéves", labels)
        self.assertTrue(lines[-1][1].endswith("(előzetes)"))


class OverviewHelperTests(unittest.TestCase):
    def test_eu_zone_services_alias(self):
        self.assertEqual(eu_zone("DE"), "EU-n belüli")
        self.assertEqual(eu_zone("RS", domain="services"), "EU-n kívüli")
        self.assertIsNone(eu_zone("ZZ"))

    def test_flow_totals_rankings_kpi(self):
        frame = pd.DataFrame([
            ("2026-Q3", 2, "DE", 60.0),
            ("2026-Q3", 2, "AT", 40.0),
            ("2026-Q3", 1, "DE", 30.0),
        ], columns=["idoszak", "flow", "partner", "value_eur"])
        totals = flow_totals(frame, ["2026-Q3"])
        self.assertEqual(totals["2026-Q3"]["balance"], 70.0)
        items = ranked_items(frame, "2026-Q3", 2, "partner", 1,
                             {"DE": "Németország"})
        self.assertEqual(items[0], ("Németország", 60.0, 60.0))
        self.assertEqual(items[1][0], "Egyéb")
        kpi = kpi_summary(totals["2026-Q3"], {1: 20.0, 2: 50.0, "balance": 30.0})
        self.assertAlmostEqual(kpi["kivitel_delta"], 100.0)
        self.assertEqual(kpi["egyenleg_valtozas"], 40.0)


class DataAccessFixtureTests(unittest.TestCase):
    """Synthetic plan-schema datasets in a temp data/ directory."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        data = cls.tmp.name
        goods = pd.DataFrame([
            # month as int YYYYMM, source column present
            (202110, "DE", "87", 2, 100.0, "COMEXT"),
            (202110, "DE", "00", 2, 999.0, "COMEXT"),      # dropped
            (202110, "QP", "87", 2, 999.0, "COMEXT"),      # special partner
            (202110, "DE", "TOTAL", 2, 999.0, "COMEXT"),   # recomputed
            (202610, "DE", "87", 2, 200.0, "KSH:KA0130"),
            (202610, "AT", "85", 1, 50.0, "KSH:KA0130"),
        ], columns=["month", "partner", "product", "flow", "value_eur", "source"])
        write_parquet(goods, os.path.join(data, "goods_monthly.parquet"))

        services_q = pd.DataFrame([
            # category marginal (partner NULL), partner marginal (category NULL)
            ("2026Q3", None, "SD", 2, 300.0, "KSH:KDA12"),
            ("2026Q3", None, "SC", 2, 100.0, "KSH:KDA12"),
            ("2026Q3", None, "TOTAL", 2, 400.0, "KSH:KDA12"),
            ("2026Q3", "DE", None, 2, 250.0, "KSH:KDA42"),
            ("2026Q3", "AT", None, 2, 150.0, "KSH:KDA42"),
            ("2026Q3", "QP", None, 2, 999.0, "KSH:KDA42"),
        ], columns=["period", "partner", "category", "flow", "value_eur", "source"])
        write_parquet(services_q, os.path.join(data, "services_quarterly.parquet"))

        services_a = pd.DataFrame([
            (2025, "DE", "SD", 2, 1000.0, "KSH:KDA32_W"),
            (2025, "DE", "SC", 1, 400.0, "KSH:KDA32_W"),
            (2025, "RS", "SD", 2, 10.0, "KSH:KDA32_W"),
            # Published totals exceed the listed detail (truncated
            # partner universe in the real KDA32_W cross).
            (2025, "TOTAL", "SD", 2, 1500.0, "KSH:KDA32_W"),
            (2025, "TOTAL", "TOTAL", 2, 1600.0, "KSH:KDA32_W"),
            (2025, "DE", "TOTAL", 2, 1100.0, "KSH:KDA32_W"),
        ], columns=["period", "partner", "category", "flow", "value_eur", "source"])
        write_parquet(services_a,
                      os.path.join(data, "services_annual_cross.parquet"))

        prices = pd.DataFrame([
            ("2026-09", 2, "57", 110.0),
            ("2026-10", 2, "57", 121.0),
            ("2026-09", 2, "TOTAL", 100.0),
            ("2026-10", 2, "TOTAL", 110.0),
        ], columns=["period", "flow", "group", "index_level"])
        write_parquet(prices, os.path.join(data, "price_indices_goods.parquet"))

        gdp = pd.DataFrame([
            ("2026Q2", 50_000_000_000.0),
            ("2025Q1", 40_000_000_000.0), ("2025Q2", 40_000_000_000.0),
            ("2025Q3", 40_000_000_000.0), ("2025Q4", 40_000_000_000.0),
        ], columns=["period", "gdp_eur"])
        write_parquet(gdp, os.path.join(data, "gdp_quarterly.parquet"))

        mnb = pd.DataFrame([
            ("2026-09-01", 390.0), ("2026-09-02", 392.0),
            ("2026-10-01", 400.0),
        ], columns=["date", "eur_huf"])
        write_parquet(mnb, os.path.join(data, "mnb_eur_huf_daily.parquet"))

        os.makedirs(os.path.join(data, "vintage"))
        with open(os.path.join(data, "vintage", "goods_monthly.json"),
                  "w", encoding="utf-8") as fh:
            json.dump({"dataset_id": "goods_monthly",
                       "content_hash": "abc123",
                       "coverage_start": "2010-01",
                       "coverage_end": "2026-10",
                       "fetched_at": "2026-12-09"}, fh)

        cls.con = da.connect()
        cls.infos = da.discover_datasets(cls.con, data)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_discovery_and_version_stamp_from_vintage(self):
        info = self.infos["goods_monthly"]
        self.assertTrue(info.exists)
        self.assertTrue(info.path.endswith("goods_monthly.parquet"))
        # Stamp = vintage hash + mapping + file mtime/size + reference
        # hash (audit M11); it must start with the vintage hash and
        # change when the file changes.
        self.assertTrue(info.version_stamp.startswith("abc123:"))
        self.assertGreater(len(info.version_stamp), len("abc123:"))
        self.assertFalse(self.infos["price_services_sg"].exists)

    def test_goods_slice_pushdown_exclusions_and_source(self):
        info = self.infos["goods_monthly"]
        frame = da.goods_slice(
            self.con, info, ["2021-10", "2026-10"], include_source=True)
        self.assertEqual(
            sorted(frame["source"].unique()), ["COMEXT", "KSH:KA0130"])
        # 00, TOTAL and special partner excluded from detail sums.
        total_2021 = frame[frame["month"] == "2021-10"]["value_eur"].sum()
        self.assertEqual(total_2021, 100.0)
        self.assertEqual(str(frame["partner"].dtype), "category")
        filtered = da.goods_slice(
            self.con, info, ["2026-10"], partners={"DE"}, grain=("product",))
        self.assertEqual(filtered["value_eur"].sum(), 200.0)

    def test_goods_slice_bucket_and_group_grains(self):
        info = self.infos["goods_monthly"]
        bucketed = da.goods_slice(
            self.con, info, ["2026-10"], grain=(),
            bucket_map={"2026-10": "2026-Q4"})
        self.assertEqual(sorted(bucketed["month"].unique()), ["2026-Q4"])
        self.assertEqual(bucketed["value_eur"].sum(), 250.0)
        grouped = da.goods_slice(
            self.con, info, ["2026-10"], grain=(),
            product_groups=[("Járművek", ("87",)), ("Gépek", ("85",))],
            eu_codes=["DE", "AT"])
        self.assertEqual(
            set(grouped["termekkategoria"]), {"Járművek", "Gépek"})
        self.assertEqual(set(grouped["eu_zone"]), {"EU-n belüli"})

    def test_services_marginals_never_crossed(self):
        info = self.infos["services_quarterly"]
        categories = da.services_quarterly_slice(
            self.con, info, ["2026-Q3"], "category")
        # Safe default: TOTAL category excluded (explicit selection
        # overrides); detail categories only.
        self.assertEqual(set(categories["category"]), {"SD", "SC"})
        partners = da.services_quarterly_slice(
            self.con, info, ["2026-Q3"], "partner")
        self.assertEqual(set(partners["partner"]), {"DE", "AT"})
        totals = da.services_quarterly_slice(
            self.con, info, ["2026-Q3"], "total")
        self.assertEqual(totals["value_eur"].sum(), 400.0)

    def test_services_annual_cross(self):
        info = self.infos["services_annual_cross"]
        frame = da.services_annual_slice(self.con, info, ["2025"])
        self.assertEqual(frame["value_eur"].sum(), 1410.0)
        partners = da.services_annual_slice(
            self.con, info, ["2025"], partners={"DE"}, grain=("category",))
        self.assertEqual(partners["value_eur"].sum(), 1400.0)

    def test_services_annual_explicit_total_partner(self):
        # Published annual totals come from the TOTAL partner row; an
        # explicit selection overrides the TOTAL exclusion.
        info = self.infos["services_annual_cross"]
        frame = da.services_annual_slice(
            self.con, info, ["2025"], partners={"TOTAL"},
            categories={"SD"}, grain=())
        self.assertEqual(frame["value_eur"].sum(), 1500.0)
        frame = da.services_annual_slice(
            self.con, info, ["2025"], partners={"TOTAL"},
            categories={"TOTAL"}, grain=())
        self.assertEqual(frame["value_eur"].sum(), 1600.0)

    def test_deflator_todays_prices_and_provisional_carry(self):
        indices = da.load_price_indices(
            self.con, self.infos["price_goods_ke"], "Havi")
        fx = da.load_mnb_period_averages(
            self.con, self.infos["mnb_eur_huf"])["Havi"]
        self.assertEqual(fx["2026-09"], 391.0)
        deflator = da.goods_deflator(indices, {"goods": {}}, fx)
        self.assertEqual(deflator.base_period, "2026-10")
        # Base period: identity. September: 110 EUR at Sep prices ->
        # 110 * (391/400) / (110/121) = 118.28 at October prices.
        factor, provisional = deflator.factor("2026-10", 2, "87")
        self.assertAlmostEqual(factor, 1.0)
        self.assertFalse(provisional)
        factor, provisional = deflator.factor("2026-09", 2, "87")
        self.assertAlmostEqual(110.0 * factor, 110.0 * (391 / 400) * (121 / 110))
        # November trade, October index: carried, provisional, value
        # stays at base-period prices (factor 1 with carried index).
        factor, provisional = deflator.factor("2026-11", 2, "87")
        self.assertTrue(provisional)
        self.assertAlmostEqual(factor, 1.0)
        # Before index start: no extrapolation.
        factor, _ = deflator.factor("2020-01", 2, "87")
        self.assertTrue(pd.isna(factor))

    def test_gdp_quarterly_and_annual_complete_years_only(self):
        quarterly, annual = da.load_gdp(self.con, self.infos["gdp_quarterly"])
        self.assertEqual(quarterly["2026-Q2"], 50_000_000_000.0)
        self.assertEqual(annual, {"2025": 160_000_000_000.0})


class ReferenceMappingTests(unittest.TestCase):
    def test_real_reference_csvs_if_present(self):
        mappings = da.load_reference_mappings("data")
        if not mappings["goods"]:
            self.skipTest("data/reference not present yet")
        self.assertEqual(mappings["goods"].get("27"), "33")
        self.assertTrue(mappings["ebops_partition"])
        self.assertTrue(mappings["ebops_names"])
        self.assertTrue(mappings["partner_names"])
        # Services mapping values carry SG scope, e.g. "B-B:H".
        self.assertTrue(any(
            ":" in v[0] for v in mappings["services"].values()
            if isinstance(v, tuple)))
        # Residual "(nem részletezett)" partner buckets are detail,
        # not overlapping aggregates.
        kinds = mappings["partner_kinds"]
        self.assertEqual(kinds.get("99"), "residual")
        self.assertEqual(kinds.get("Z2"), "residual")
        self.assertEqual(kinds.get("E1"), "aggregate")
        self.assertEqual(kinds.get("TOTAL"), "total")

    def test_deflator_scoped_groups(self):
        indices = pd.DataFrame([
            ("2026-Q2", None, "B-B:TOTAL", 110.0),
            ("2026-Q2", None, "B-B:62", 120.0),
            ("2026-Q1", None, "B-B:TOTAL", 100.0),
            ("2026-Q1", None, "B-B:62", 100.0),
        ], columns=["period", "flow", "group", "level"])
        deflator = da.Deflator(indices, {"SIB": "62"}, {})
        factor, provisional = deflator.factor("2026-Q1", 2, "SIB")
        self.assertAlmostEqual(factor, 1.2)
        self.assertFalse(provisional)
        factor, provisional = deflator.factor("2026-Q3", 2, "SIB")
        self.assertTrue(provisional)


if __name__ == "__main__":
    unittest.main()
