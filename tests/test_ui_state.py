"""Widget-state logic: period/frequency conversion, selection reconciliation, GDP availability."""

import unittest

from conftest import *  # noqa: F401,F403  (ROOT, APP_SOURCE, run_app, ...)

from src.analysis import (
    VALUE_CURRENT,
    VALUE_GDP,
    VALUE_SHARE,
)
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


class TestGoodsLevel(unittest.TestCase):
    def test_level_mapping(self):
        self.assertEqual(normalize_goods_level("Részletes (KN2)"), "Részletes szint")
        self.assertEqual(goods_level_for("Részletes szint"), "Részletes (KN2)")
        self.assertEqual(goods_level_for("Áttekintő szint"), "Áttekintő szint")

    def test_goods_selection_remaps_both_ways(self):
        detailed = product_categories("Részletes (KN2)")
        overview = remap_goods_selection(
            [detailed[0]], "Részletes szint", "Áttekintő szint"
        )
        self.assertEqual(len(overview), 1)
        self.assertIn(overview[0], product_categories("Áttekintő szint"))
        back = remap_goods_selection(overview, "Áttekintő szint", "Részletes szint")
        self.assertIn(detailed[0], back)

    def test_service_selection_ignores_goods_level(self):
        # Services have no level: a goods-level change leaves a
        # detailed service selection untouched, either way.
        detailed = ["Távközlési szolgáltatások", "Turizmus"]
        for old, new in (
            ("Részletes szint", "Áttekintő szint"),
            ("Áttekintő szint", "Részletes szint"),
        ):
            self.assertEqual(
                set(remap_service_selection(detailed, old, new)), set(detailed)
            )

    def test_legacy_service_selection_expands_to_detailed(self):
        self.assertEqual(
            remap_service_selection(
                ["Távközlési, számítástechnikai és információs szolgáltatások"],
                "Áttekintő szint",
                "Részletes szint",
            ),
            [
                "Távközlési szolgáltatások",
                "Számítástechnikai és információs szolgáltatások",
            ],
        )
        self.assertEqual(
            remap_service_selection(
                "Gyártáshoz kapcsolódó szolgáltatások",
                "Áttekintő szint",
                "Áttekintő szint",
            ),
            "Javítási és karbantartási szolgáltatások",
        )

    def test_pooled_selection_remaps_goods_only(self):
        # Pooled Együtt labels: goods follow the goods level,
        # services stay at their detailed category.
        mapped = remap_pooled_selection(
            ["Szolgáltatás: Távközlési szolgáltatások"],
            "Részletes szint",
            "Áttekintő szint",
        )
        self.assertEqual(mapped, ["Szolgáltatás: Távközlési szolgáltatások"])
        legacy = remap_pooled_selection(
            ["Szolgáltatás: Gyártáshoz kapcsolódó szolgáltatások"],
            "Áttekintő szint",
            "Részletes szint",
        )
        self.assertEqual(
            legacy, ["Szolgáltatás: Javítási és karbantartási szolgáltatások"]
        )


class TestDomainSwitchCategories(unittest.TestCase):
    def setUp(self):
        self.goods = product_categories("Részletes (KN2)")
        self.services = service_categories()

    def test_plain_to_pooled_and_back(self):
        pooled = convert_category_for_domain(
            self.goods[0], "Termékek", "Együtt", self.goods, self.services
        )
        self.assertEqual(pooled, f"Termék: {self.goods[0]}")
        self.assertEqual(
            convert_category_for_domain(
                pooled, "Együtt", "Termékek", self.goods, self.services
            ),
            self.goods[0],
        )

    def test_service_pooled_round_trip(self):
        pooled = convert_category_for_domain(
            "Turizmus", "Szolgáltatások", "Együtt", self.goods, self.services
        )
        self.assertEqual(pooled, "Szolgáltatás: Turizmus")
        self.assertEqual(
            convert_category_for_domain(
                pooled, "Együtt", "Szolgáltatások", self.goods, self.services
            ),
            "Turizmus",
        )

    def test_incompatible_label_defaults(self):
        self.assertIsNone(
            convert_category_for_domain(
                "Szolgáltatás: Turizmus",
                "Együtt",
                "Termékek",
                self.goods,
                self.services,
            )
        )

    def test_pooled_options_cover_both_domains(self):
        options = pooled_category_options(self.goods, self.services)
        self.assertEqual(len(options), len(self.goods) + len(self.services))


class TestGdpAvailability(unittest.TestCase):
    GDP_Q = {f"{year}-Q{q}" for year in range(2010, 2027) for q in range(1, 5)} - {
        "2026-Q4"
    }
    GDP_A = {str(year) for year in range(2010, 2026)}

    def test_missing_periods(self):
        self.assertEqual(
            gdp_missing_periods(
                ["2026-Q3", "2026-Q4"], "Negyedéves", self.GDP_Q, self.GDP_A
            ),
            ["2026-Q4"],
        )
        self.assertEqual(
            gdp_missing_periods(["2025", "2026"], "Éves", self.GDP_Q, self.GDP_A),
            ["2026"],
        )
        self.assertEqual(
            gdp_missing_periods(["2026-10"], "Havi", self.GDP_Q, self.GDP_A),
            ["2026-10"],
        )

    def test_gdp_option_removed_when_range_exceeds_gdp(self):
        base = [VALUE_CURRENT, VALUE_GDP, VALUE_SHARE]
        self.assertNotIn(
            VALUE_GDP,
            value_type_options(
                base, ["2026-Q3", "2026-Q4"], "Negyedéves", self.GDP_Q, self.GDP_A
            ),
        )
        self.assertIn(
            VALUE_GDP,
            value_type_options(
                base, ["2026-Q2", "2026-Q3"], "Negyedéves", self.GDP_Q, self.GDP_A
            ),
        )

    def test_selected_gdp_switches_to_current_prices(self):
        value, switched = reconcile_value_type(VALUE_GDP, [VALUE_CURRENT, VALUE_SHARE])
        self.assertEqual(value, VALUE_CURRENT)
        self.assertTrue(switched)
        value, switched = reconcile_value_type(VALUE_GDP, [VALUE_CURRENT, VALUE_GDP])
        self.assertEqual(value, VALUE_GDP)
        self.assertFalse(switched)


class TestPeriodReconciliation(unittest.TestCase):
    # Conversion rules (2026-12-13): going finer, the start expands
    # to the first sub-period of the selected start period and the
    # end becomes the latest available period; going coarser, both
    # ends become the containing period (then clamp to options).
    MONTHS = [
        f"{y}-{m:02d}"
        for y in range(2010, 2027)
        for m in range(1, 13)
        if (y, m) <= (2026, 10)
    ]
    QUARTERS = [
        f"{y}-Q{q}"
        for y in range(2010, 2027)
        for q in range(1, 5)
        if (y, q) <= (2026, 4)
    ]
    QUARTERS_SERVICES = [q for q in QUARTERS if q <= "2026-Q3"]
    YEARS = [str(y) for y in range(2010, 2027)]
    YEARS_SERVICES = [str(y) for y in range(2019, 2026)]

    def test_convert_period_start_expands_end_latest(self):
        # Finer, start: first sub-period of the selected period.
        self.assertEqual(convert_period("2020", "Éves", "Negyedéves"), "2020-Q1")
        self.assertEqual(convert_period("2020", "Éves", "Havi"), "2020-01")
        self.assertEqual(convert_period("2020-Q3", "Negyedéves", "Havi"), "2020-07")
        # Finer, end: latest available period from the options.
        self.assertEqual(
            convert_period(
                "2026",
                "Éves",
                "Negyedéves",
                is_end=True,
                options=self.QUARTERS_SERVICES,
            ),
            "2026-Q3",
        )
        self.assertEqual(
            convert_period("2026", "Éves", "Havi", is_end=True, options=self.MONTHS),
            "2026-10",
        )
        self.assertEqual(
            convert_period(
                "2026-Q4", "Negyedéves", "Havi", is_end=True, options=self.MONTHS
            ),
            "2026-10",
        )
        # Coarser: containing period at both ends.
        self.assertEqual(convert_period("2026-10", "Havi", "Negyedéves"), "2026-Q4")
        self.assertEqual(convert_period("2026-10", "Havi", "Éves", is_end=True), "2026")
        self.assertEqual(convert_period("2020-Q3", "Negyedéves", "Éves"), "2020")

    def test_yearly_to_quarterly(self):
        # Start = Q1 of the selected start year; end = latest
        # available quarter (services/Együtt: 2026-Q3, not Q4 of
        # the selected end year).
        self.assertEqual(
            reconcile_period_range(
                "2020",
                "2026",
                self.QUARTERS,
                from_frequency="Éves",
                to_frequency="Negyedéves",
            ),
            ("2020-Q1", "2026-Q4"),
        )
        self.assertEqual(
            reconcile_period_range(
                "2019",
                "2025",
                self.QUARTERS_SERVICES,
                from_frequency="Éves",
                to_frequency="Negyedéves",
            ),
            ("2019-Q1", "2026-Q3"),
        )

    def test_quarterly_to_yearly(self):
        # Year containing the selected quarter, at both ends.
        self.assertEqual(
            reconcile_period_range(
                "2020-Q2",
                "2026-Q3",
                self.YEARS,
                from_frequency="Negyedéves",
                to_frequency="Éves",
            ),
            ("2020", "2026"),
        )
        # Services/Együtt annual options end at the annual-cross
        # year, so the containing year clamps to it.
        self.assertEqual(
            reconcile_period_range(
                "2020-Q2",
                "2026-Q3",
                self.YEARS_SERVICES,
                from_frequency="Negyedéves",
                to_frequency="Éves",
            ),
            ("2020", "2025"),
        )

    def test_yearly_to_monthly(self):
        self.assertEqual(
            reconcile_period_range(
                "2020", "2026", self.MONTHS, from_frequency="Éves", to_frequency="Havi"
            ),
            ("2020-01", "2026-10"),
        )

    def test_monthly_to_yearly(self):
        self.assertEqual(
            reconcile_period_range(
                "2020-03",
                "2026-10",
                self.YEARS,
                from_frequency="Havi",
                to_frequency="Éves",
            ),
            ("2020", "2026"),
        )

    def test_quarterly_to_monthly(self):
        # Start = first month of the start quarter; end = latest
        # available month.
        self.assertEqual(
            reconcile_period_range(
                "2020-Q3",
                "2026-Q4",
                self.MONTHS,
                from_frequency="Negyedéves",
                to_frequency="Havi",
            ),
            ("2020-07", "2026-10"),
        )

    def test_monthly_to_quarterly(self):
        # Containing quarter at both ends.
        self.assertEqual(
            reconcile_period_range(
                "2020-03",
                "2026-10",
                self.QUARTERS,
                from_frequency="Havi",
                to_frequency="Negyedéves",
            ),
            ("2020-Q1", "2026-Q4"),
        )
        self.assertEqual(
            reconcile_period_range(
                "2025-10",
                "2026-10",
                self.QUARTERS,
                from_frequency="Havi",
                to_frequency="Negyedéves",
            ),
            ("2025-Q4", "2026-Q4"),
        )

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
            reconcile_selection(
                ["Ausztria", "Nincs ilyen"], ["Ausztria", "Németország"], ["Világ"]
            ),
            ["Ausztria"],
        )
        self.assertEqual(
            reconcile_selection(["Nincs ilyen"], ["Ausztria"], ["Világ"]), ["Világ"]
        )
        # An explicitly cleared selection stays cleared.
        self.assertEqual(reconcile_selection([], ["Ausztria"], ["Világ"]), [])

    def test_single_selection(self):
        self.assertEqual(
            reconcile_single("Ausztria", ["Ausztria"], "Németország"), "Ausztria"
        )
        self.assertEqual(
            reconcile_single("Nincs ilyen", ["Ausztria"], "Németország"), "Németország"
        )


class TestAppPeriodConversion(unittest.TestCase):
    """Aggregation changes through the real sidebar state machine.

    Frontier periods derive from the vintage records so the tests
    survive new data arriving.
    """

    @classmethod
    def setUpClass(cls):
        cls.goods_month = latest_period("goods_monthly")  # YYYY-MM
        cls.goods_year = cls.goods_month[:4]
        month = int(cls.goods_month[5:7])
        cls.goods_quarter = f"{cls.goods_year}-Q{(month - 1) // 3 + 1}"
        cls.services_quarter = recent_quarter_range()[1]
        cls.services_year = cls.services_quarter[:4]

    def transition(self, domain, from_frequency, to_frequency, start, end):
        at = run_app(
            base_state(
                domain,
                "Áttekintés",
                to_frequency,
                start,
                end,
                _previous_frequency=from_frequency,
            )
        )
        return (at.session_state["time_start"], at.session_state["time_end"])

    def test_yearly_to_quarterly_goods(self):
        self.assertEqual(
            self.transition("Termékek", "Éves", "Negyedéves", "2020", self.goods_year),
            ("2020-Q1", self.goods_quarter),
        )

    def test_yearly_to_quarterly_services_latest_available(self):
        self.assertEqual(
            self.transition(
                "Szolgáltatások",
                "Éves",
                "Negyedéves",
                "2019",
                str(int(self.services_year) - 1),
            ),
            ("2019-Q1", self.services_quarter),
        )

    def test_quarterly_to_yearly_goods(self):
        self.assertEqual(
            self.transition(
                "Termékek", "Negyedéves", "Éves", "2020-Q2", self.goods_quarter
            ),
            ("2020", self.goods_year),
        )

    def test_quarterly_to_yearly_services(self):
        # Annual overview comes from the quarterly marginals (audit
        # M3), so the open year is offered.
        self.assertEqual(
            self.transition(
                "Szolgáltatások", "Negyedéves", "Éves", "2020-Q2", self.services_quarter
            ),
            ("2020", self.services_year),
        )

    def test_quarterly_to_monthly_and_monthly_to_quarterly(self):
        self.assertEqual(
            self.transition(
                "Termékek", "Negyedéves", "Havi", "2020-Q3", self.goods_quarter
            ),
            ("2020-07", self.goods_month),
        )
        self.assertEqual(
            self.transition(
                "Termékek", "Havi", "Negyedéves", "2020-03", self.goods_month
            ),
            ("2020-Q1", self.goods_quarter),
        )

    def test_yearly_monthly_both_directions(self):
        self.assertEqual(
            self.transition("Termékek", "Éves", "Havi", "2020", self.goods_year),
            ("2020-01", self.goods_month),
        )
        self.assertEqual(
            self.transition("Termékek", "Havi", "Éves", "2020-03", self.goods_month),
            ("2020", self.goods_year),
        )


class TestFrequencySelection(unittest.TestCase):
    def test_switching_frequency_sticks(self):
        at = run_app(
            {
                "domain": "Termékek",
                "page": "Áttekintés",
                "frequency": "Negyedéves",
                "_previous_frequency": "Negyedéves",
                "_frequency_preference": "Negyedéves",
                "time_start": recent_quarter_range()[0],
                "time_end": recent_quarter_range()[1],
            }
        )
        for choice in ("Havi", "Éves", "Negyedéves", "Havi"):
            frequency_radio(at).set_value(choice).run()
            self.assertFalse(at.exception)
            self.assertEqual(at.session_state["frequency"], choice)
            self.assertEqual(at.session_state["_frequency_preference"], choice)

    def test_frequency_persists_across_pages_and_domains(self):
        at = run_app(
            {
                "domain": "Termékek",
                "page": "Áttekintés",
                "frequency": "Negyedéves",
                "_previous_frequency": "Negyedéves",
                "_frequency_preference": "Negyedéves",
                "time_start": recent_quarter_range()[0],
                "time_end": recent_quarter_range()[1],
            }
        )
        frequency_radio(at).set_value("Havi").run()
        self.assertEqual(at.session_state["frequency"], "Havi")
        # Page switch (breakdown pages are annual-only for Együtt,
        # but Termékek keeps every frequency).
        for radio in at.radio:
            if radio.label == "Oldal":
                radio.set_value("Lekérdezés").run()
        self.assertEqual(at.session_state["frequency"], "Havi")
        # Domain switch to Szolgáltatások: Havi not offered, falls
        # back; switching back restores the Havi preference.
        for radio in at.radio:
            if radio.label == "Adatkör":
                radio.set_value("Szolgáltatások").run()
        self.assertIn(at.session_state["frequency"], ("Negyedéves", "Éves"))
        for radio in at.radio:
            if radio.label == "Adatkör":
                radio.set_value("Termékek").run()
        self.assertEqual(at.session_state["frequency"], "Havi")

    def test_forced_annual_restores_preference(self):
        at = run_app(
            {
                "domain": "Együtt",
                "page": "Áttekintés",
                "frequency": "Negyedéves",
                "_previous_frequency": "Negyedéves",
                "_frequency_preference": "Negyedéves",
                "time_start": recent_quarter_range()[0],
                "time_end": recent_quarter_range()[1],
            }
        )
        for radio in at.radio:
            if radio.label == "Oldal":
                radio.set_value("Földrajzi bontás").run()
        self.assertEqual(at.session_state["frequency"], "Éves")
        for radio in at.radio:
            if radio.label == "Oldal":
                radio.set_value("Áttekintés").run()
        self.assertEqual(at.session_state["frequency"], "Negyedéves")
