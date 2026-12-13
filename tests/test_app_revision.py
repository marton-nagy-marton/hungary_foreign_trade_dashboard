"""Revision round 2: app syntax guard + widget-state transitions."""

import compileall
import pathlib
import unittest

from src.analysis import VALUE_CURRENT, VALUE_GDP, VALUE_SHARE
from src.product_taxonomy import product_categories
from src.service_taxonomy import service_categories
from src.ui_state import (
    convert_category_for_domain,
    convert_period,
    gdp_missing_periods,
    goods_level_for,
    normalize_goods_level,
    pooled_category_options,
    reconcile_period_range,
    reconcile_selection,
    reconcile_single,
    reconcile_value_type,
    remap_goods_selection,
    remap_pooled_selection,
    remap_service_selection,
    value_type_options,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP_SOURCE = (ROOT / "app.py").read_text(encoding="utf-8")


class TestAppCompiles(unittest.TestCase):
    def test_app_py_compiles(self):
        # Regression guard: an unterminated string once shipped in
        # app.py and broke the whole dashboard.
        self.assertTrue(compileall.compile_file(
            str(ROOT / "app.py"), quiet=1, force=True))
        compile(APP_SOURCE, "app.py", "exec")  # raises SyntaxError

    def test_no_scattered_warnings_or_notes(self):
        # All warnings/notes live in the single block above the title.
        for call in ("st.warning(", "st.info(", "st.caption(",
                     "st.error("):
            self.assertNotIn(call, APP_SOURCE)
        self.assertLess(APP_SOURCE.index("figyelmeztetes-blokk"),
                        APP_SOURCE.index('class="focim"'))

    def test_no_update_dates_or_jargon_in_user_text(self):
        for banned in ("frissítve", "Frissítve", "marginál",
                       "szezonális", "naptári kiigazítás",
                       "Adatok frissítve", "legutóbbi közös időszak ·"):
            self.assertNotIn(banned, APP_SOURCE)

    def test_egyutt_overview_has_three_time_series_charts(self):
        overview = APP_SOURCE.split("# ---------- Áttekintés")[1].split(
            "# ---------- Földrajzi")[0]
        for key in ("overview-combined-trade", "overview-domain-balance",
                    "overview-eu-balance"):
            self.assertIn(key, overview)
        self.assertIn("overview-export-categories-pooled", overview)
        self.assertIn("overview-import-categories-pooled", overview)


class TestGoodsLevel(unittest.TestCase):
    def test_level_mapping(self):
        self.assertEqual(normalize_goods_level("Részletes (KN2)"),
                         "Részletes szint")
        self.assertEqual(goods_level_for("Részletes szint"),
                         "Részletes (KN2)")
        self.assertEqual(goods_level_for("Áttekintő szint"),
                         "Áttekintő szint")

    def test_goods_selection_remaps_both_ways(self):
        detailed = product_categories("Részletes (KN2)")
        overview = remap_goods_selection(
            [detailed[0]], "Részletes szint", "Áttekintő szint")
        self.assertEqual(len(overview), 1)
        self.assertIn(overview[0], product_categories("Áttekintő szint"))
        back = remap_goods_selection(
            overview, "Áttekintő szint", "Részletes szint")
        self.assertIn(detailed[0], back)

    def test_service_selection_ignores_goods_level(self):
        # Services have no level: a goods-level change leaves a
        # detailed service selection untouched, either way.
        detailed = ["Távközlési szolgáltatások", "Turizmus"]
        for old, new in (("Részletes szint", "Áttekintő szint"),
                         ("Áttekintő szint", "Részletes szint")):
            self.assertEqual(
                set(remap_service_selection(detailed, old, new)),
                set(detailed))

    def test_legacy_service_selection_expands_to_detailed(self):
        self.assertEqual(
            remap_service_selection(
                ["Távközlési, számítástechnikai és információs "
                 "szolgáltatások"],
                "Áttekintő szint", "Részletes szint"),
            ["Távközlési szolgáltatások",
             "Számítástechnikai és információs szolgáltatások"])
        self.assertEqual(
            remap_service_selection(
                "Gyártáshoz kapcsolódó szolgáltatások",
                "Áttekintő szint", "Áttekintő szint"),
            "Javítási és karbantartási szolgáltatások")

    def test_pooled_selection_remaps_goods_only(self):
        # Pooled Együtt labels: goods follow the goods level,
        # services stay at their detailed category.
        mapped = remap_pooled_selection(
            ["Szolgáltatás: Távközlési szolgáltatások"],
            "Részletes szint", "Áttekintő szint")
        self.assertEqual(
            mapped, ["Szolgáltatás: Távközlési szolgáltatások"])
        legacy = remap_pooled_selection(
            ["Szolgáltatás: Gyártáshoz kapcsolódó szolgáltatások"],
            "Áttekintő szint", "Részletes szint")
        self.assertEqual(
            legacy,
            ["Szolgáltatás: Javítási és karbantartási szolgáltatások"])


class TestDomainSwitchCategories(unittest.TestCase):
    def setUp(self):
        self.goods = product_categories("Részletes (KN2)")
        self.services = service_categories()

    def test_plain_to_pooled_and_back(self):
        pooled = convert_category_for_domain(
            self.goods[0], "Termékek", "Együtt",
            self.goods, self.services)
        self.assertEqual(pooled, f"Termék: {self.goods[0]}")
        self.assertEqual(
            convert_category_for_domain(
                pooled, "Együtt", "Termékek", self.goods, self.services),
            self.goods[0])

    def test_service_pooled_round_trip(self):
        pooled = convert_category_for_domain(
            "Turizmus", "Szolgáltatások", "Együtt",
            self.goods, self.services)
        self.assertEqual(pooled, "Szolgáltatás: Turizmus")
        self.assertEqual(
            convert_category_for_domain(
                pooled, "Együtt", "Szolgáltatások",
                self.goods, self.services),
            "Turizmus")

    def test_incompatible_label_defaults(self):
        self.assertIsNone(convert_category_for_domain(
            "Szolgáltatás: Turizmus", "Együtt", "Termékek",
            self.goods, self.services))

    def test_pooled_options_cover_both_domains(self):
        options = pooled_category_options(self.goods, self.services)
        self.assertEqual(len(options),
                         len(self.goods) + len(self.services))


class TestGdpAvailability(unittest.TestCase):
    GDP_Q = {f"{year}-Q{q}" for year in range(2010, 2027)
             for q in range(1, 5)} - {"2026-Q4"}
    GDP_A = {str(year) for year in range(2010, 2026)}

    def test_missing_periods(self):
        self.assertEqual(
            gdp_missing_periods(["2026-Q3", "2026-Q4"], "Negyedéves",
                                self.GDP_Q, self.GDP_A),
            ["2026-Q4"])
        self.assertEqual(
            gdp_missing_periods(["2025", "2026"], "Éves",
                                self.GDP_Q, self.GDP_A),
            ["2026"])
        self.assertEqual(
            gdp_missing_periods(["2026-10"], "Havi",
                                self.GDP_Q, self.GDP_A),
            ["2026-10"])

    def test_gdp_option_removed_when_range_exceeds_gdp(self):
        base = [VALUE_CURRENT, VALUE_GDP, VALUE_SHARE]
        self.assertNotIn(VALUE_GDP, value_type_options(
            base, ["2026-Q3", "2026-Q4"], "Negyedéves",
            self.GDP_Q, self.GDP_A))
        self.assertIn(VALUE_GDP, value_type_options(
            base, ["2026-Q2", "2026-Q3"], "Negyedéves",
            self.GDP_Q, self.GDP_A))

    def test_selected_gdp_switches_to_current_prices(self):
        value, switched = reconcile_value_type(
            VALUE_GDP, [VALUE_CURRENT, VALUE_SHARE])
        self.assertEqual(value, VALUE_CURRENT)
        self.assertTrue(switched)
        value, switched = reconcile_value_type(
            VALUE_GDP, [VALUE_CURRENT, VALUE_GDP])
        self.assertEqual(value, VALUE_GDP)
        self.assertFalse(switched)


class TestPeriodReconciliation(unittest.TestCase):
    # Conversion rules (2026-12-13): going finer, the start expands
    # to the first sub-period of the selected start period and the
    # end becomes the latest available period; going coarser, both
    # ends become the containing period (then clamp to options).
    MONTHS = [f"{y}-{m:02d}" for y in range(2010, 2027)
              for m in range(1, 13) if (y, m) <= (2026, 10)]
    QUARTERS = [f"{y}-Q{q}" for y in range(2010, 2027)
                for q in range(1, 5) if (y, q) <= (2026, 4)]
    QUARTERS_SERVICES = [q for q in QUARTERS if q <= "2026-Q3"]
    YEARS = [str(y) for y in range(2010, 2027)]
    YEARS_SERVICES = [str(y) for y in range(2019, 2026)]

    def test_convert_period_start_expands_end_latest(self):
        # Finer, start: first sub-period of the selected period.
        self.assertEqual(convert_period("2020", "Éves", "Negyedéves"),
                         "2020-Q1")
        self.assertEqual(convert_period("2020", "Éves", "Havi"),
                         "2020-01")
        self.assertEqual(convert_period("2020-Q3", "Negyedéves", "Havi"),
                         "2020-07")
        # Finer, end: latest available period from the options.
        self.assertEqual(
            convert_period("2026", "Éves", "Negyedéves", is_end=True,
                           options=self.QUARTERS_SERVICES),
            "2026-Q3")
        self.assertEqual(
            convert_period("2026", "Éves", "Havi", is_end=True,
                           options=self.MONTHS),
            "2026-10")
        self.assertEqual(
            convert_period("2026-Q4", "Negyedéves", "Havi", is_end=True,
                           options=self.MONTHS),
            "2026-10")
        # Coarser: containing period at both ends.
        self.assertEqual(convert_period("2026-10", "Havi", "Negyedéves"),
                         "2026-Q4")
        self.assertEqual(convert_period("2026-10", "Havi", "Éves",
                                        is_end=True), "2026")
        self.assertEqual(convert_period("2020-Q3", "Negyedéves", "Éves"),
                         "2020")

    def test_yearly_to_quarterly(self):
        # Start = Q1 of the selected start year; end = latest
        # available quarter (services/Együtt: 2026-Q3, not Q4 of
        # the selected end year).
        self.assertEqual(
            reconcile_period_range(
                "2020", "2026", self.QUARTERS,
                from_frequency="Éves", to_frequency="Negyedéves"),
            ("2020-Q1", "2026-Q4"))
        self.assertEqual(
            reconcile_period_range(
                "2019", "2025", self.QUARTERS_SERVICES,
                from_frequency="Éves", to_frequency="Negyedéves"),
            ("2019-Q1", "2026-Q3"))

    def test_quarterly_to_yearly(self):
        # Year containing the selected quarter, at both ends.
        self.assertEqual(
            reconcile_period_range(
                "2020-Q2", "2026-Q3", self.YEARS,
                from_frequency="Negyedéves", to_frequency="Éves"),
            ("2020", "2026"))
        # Services/Együtt annual options end at the annual-cross
        # year, so the containing year clamps to it.
        self.assertEqual(
            reconcile_period_range(
                "2020-Q2", "2026-Q3", self.YEARS_SERVICES,
                from_frequency="Negyedéves", to_frequency="Éves"),
            ("2020", "2025"))

    def test_yearly_to_monthly(self):
        self.assertEqual(
            reconcile_period_range(
                "2020", "2026", self.MONTHS,
                from_frequency="Éves", to_frequency="Havi"),
            ("2020-01", "2026-10"))

    def test_monthly_to_yearly(self):
        self.assertEqual(
            reconcile_period_range(
                "2020-03", "2026-10", self.YEARS,
                from_frequency="Havi", to_frequency="Éves"),
            ("2020", "2026"))

    def test_quarterly_to_monthly(self):
        # Start = first month of the start quarter; end = latest
        # available month.
        self.assertEqual(
            reconcile_period_range(
                "2020-Q3", "2026-Q4", self.MONTHS,
                from_frequency="Negyedéves", to_frequency="Havi"),
            ("2020-07", "2026-10"))

    def test_monthly_to_quarterly(self):
        # Containing quarter at both ends.
        self.assertEqual(
            reconcile_period_range(
                "2020-03", "2026-10", self.QUARTERS,
                from_frequency="Havi", to_frequency="Negyedéves"),
            ("2020-Q1", "2026-Q4"))
        self.assertEqual(
            reconcile_period_range(
                "2025-10", "2026-10", self.QUARTERS,
                from_frequency="Havi", to_frequency="Negyedéves"),
            ("2025-Q4", "2026-Q4"))

    def test_domain_window_clamps_range(self):
        annual = [str(year) for year in range(2019, 2026)]
        start, end = reconcile_period_range("2010", "2026", annual)
        self.assertEqual((start, end), ("2019", "2025"))

    def test_start_never_after_end(self):
        options = ["2024", "2025", "2026"]
        start, end = reconcile_period_range("2026", "2024", options)
        self.assertLessEqual(start, end)


class TestSelectionReconciliation(unittest.TestCase):
    def test_multi_selection_filtered(self):
        self.assertEqual(
            reconcile_selection(["Ausztria", "Nincs ilyen"],
                                ["Ausztria", "Németország"], ["Világ"]),
            ["Ausztria"])
        self.assertEqual(
            reconcile_selection(["Nincs ilyen"], ["Ausztria"], ["Világ"]),
            ["Világ"])
        # An explicitly cleared selection stays cleared.
        self.assertEqual(
            reconcile_selection([], ["Ausztria"], ["Világ"]), [])

    def test_single_selection(self):
        self.assertEqual(
            reconcile_single("Ausztria", ["Ausztria"], "Németország"),
            "Ausztria")
        self.assertEqual(
            reconcile_single("Nincs ilyen", ["Ausztria"], "Németország"),
            "Németország")


if __name__ == "__main__":
    unittest.main()
