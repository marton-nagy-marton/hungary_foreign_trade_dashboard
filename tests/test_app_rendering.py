"""AppTest rendering: pages, charts, KPI cards, layout and colours against stored data (frontier derived, never pinned)."""

import os
import re
import unittest

import pandas as pd
from conftest import *  # noqa: F401,F403  (ROOT, APP_SOURCE, run_app, ...)

from src import analysis
from src.product_taxonomy import product_categories
from src.service_taxonomy import service_categories


class TestC4ProvisionalWarning(unittest.TestCase):
    def test_all_bontas_domain_combinations(self):
        for domain in ("Termékek", "Szolgáltatások"):
            for bontas, period in (
                ("Havi", "2026-11"),
                ("Negyedéves", "2026-Q4"),
                ("Éves", "2026"),
            ):
                text = analysis.provisional_warning_hu(
                    domain, period, bontas, "2026-10", carried_frequency="Havi"
                )
                self.assertIn("előzetes", text)
                text = analysis.provisional_warning_hu(
                    domain, period, bontas, "2026-Q2", carried_frequency="Negyedéves"
                )
                self.assertIn("előzetes", text)


GREY = "#9E9E9E"


class TestAppYoY(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        goods = pd.read_parquet(
            os.path.join(ROOT, "data", "goods_monthly.parquet"),
            columns=["month", "partner", "product", "flow", "value_eur"],
        )
        cls.goods = goods[~goods["product"].astype(str).isin(["TOTAL", "00"])]
        services = pd.read_parquet(
            os.path.join(ROOT, "data", "services_quarterly.parquet"),
            columns=["quarter", "flow", "category", "value_eur", "partner"],
        )
        cls.services_total = services[
            services["partner"].isna() & (services["category"] == "TOTAL")
        ]
        # Frontier derived from stored data: these tests must keep
        # passing as new months/quarters arrive (incl. the year
        # completing).  Observed months = months present in the
        # latest goods year.
        cls.latest_month = int(goods["month"].max())
        cls.year, cls.month = divmod(cls.latest_month, 100)
        cls.current_months = sorted(
            int(m)
            for m in goods.loc[goods["month"] // 100 == cls.year, "month"].unique()
        )
        cls.previous_months = [m - 100 for m in cls.current_months]
        cls.latest_quarter = int(cls.services_total["quarter"].max())
        cls.quarter_year, cls.quarter = divmod(cls.latest_quarter, 10)

    def goods_total(self, months, flow, partner=None):
        rows = self.goods[
            self.goods["month"].isin(months) & (self.goods["flow"] == flow)
        ]
        if partner is not None:
            rows = rows[rows["partner"].astype(str) == partner]
        return float(rows["value_eur"].sum())

    def services_total_value(self, quarters, flow):
        rows = self.services_total[
            self.services_total["quarter"].isin(quarters)
            & (self.services_total["flow"] == flow)
        ]
        return float(rows["value_eur"].sum())

    @staticmethod
    def pct(current, previous):
        return (current - previous) / abs(previous) * 100

    def assert_kpi_deltas(self, at, expected_export, expected_import):
        deltas = kpi_deltas(at)
        self.assertGreaterEqual(len(deltas), 2)
        self.assertAlmostEqual(deltas[0], expected_export, delta=0.051)
        self.assertAlmostEqual(deltas[1], expected_import, delta=0.051)

    def test_goods_annual_incomplete_like_for_like(self):
        at = run_app(
            base_state(
                "Termékek", "Áttekintés", "Éves", str(self.year - 1), str(self.year)
            )
        )
        current = self.current_months
        previous = self.previous_months
        self.assert_kpi_deltas(
            at,
            self.pct(self.goods_total(current, 2), self.goods_total(previous, 2)),
            self.pct(self.goods_total(current, 1), self.goods_total(previous, 1)),
        )
        # The note describing the method is shown.
        if len(self.current_months) < 12:
            text = " ".join(e.value for e in at.markdown)
            self.assertIn("még nem teljes", text)
            self.assertIn("ugyanezen hónapok előző évi értékeihez", text)

    def test_goods_quarterly_incomplete_like_for_like(self):
        quarter = (self.month - 1) // 3 + 1
        end = f"{self.year}-Q{quarter}"
        start = shift_quarters(end, -1)
        observed = [m for m in self.current_months if (m % 100 - 1) // 3 + 1 == quarter]
        previous = [m - 100 for m in observed]
        at = run_app(base_state("Termékek", "Áttekintés", "Negyedéves", start, end))
        self.assert_kpi_deltas(
            at,
            self.pct(self.goods_total(observed, 2), self.goods_total(previous, 2)),
            self.pct(self.goods_total(observed, 1), self.goods_total(previous, 1)),
        )

    def test_goods_monthly_yoy(self):
        end = f"{self.year}-{self.month:02d}"
        prev_month = (
            self.current_months[-2]
            if len(self.current_months) > 1
            else self.latest_month - 89
        )
        start = f"{prev_month // 100}-{prev_month % 100:02d}"
        at = run_app(base_state("Termékek", "Áttekintés", "Havi", start, end))
        self.assert_kpi_deltas(
            at,
            self.pct(
                self.goods_total([self.latest_month], 2),
                self.goods_total([self.latest_month - 100], 2),
            ),
            self.pct(
                self.goods_total([self.latest_month], 1),
                self.goods_total([self.latest_month - 100], 1),
            ),
        )

    def test_services_quarterly_yoy(self):
        at = run_app(
            base_state(
                "Szolgáltatások", "Áttekintés", "Negyedéves", *recent_quarter_range(2)
            )
        )
        self.assert_kpi_deltas(
            at,
            self.pct(
                self.services_total_value([self.latest_quarter], 2),
                self.services_total_value([self.latest_quarter - 10], 2),
            ),
            self.pct(
                self.services_total_value([self.latest_quarter], 1),
                self.services_total_value([self.latest_quarter - 10], 1),
            ),
        )

    def test_egyutt_quarterly_yoy(self):
        at = run_app(
            base_state("Együtt", "Áttekintés", "Negyedéves", *recent_quarter_range(2))
        )
        first_month = (self.quarter - 1) * 3 + 1
        goods_current = [self.quarter_year * 100 + first_month + i for i in range(3)]
        goods_previous = [m - 100 for m in goods_current]
        self.assert_kpi_deltas(
            at,
            self.pct(
                self.goods_total(goods_current, 2)
                + self.services_total_value([self.latest_quarter], 2),
                self.goods_total(goods_previous, 2)
                + self.services_total_value([self.latest_quarter - 10], 2),
            ),
            self.pct(
                self.goods_total(goods_current, 1)
                + self.services_total_value([self.latest_quarter], 1),
                self.goods_total(goods_previous, 1)
                + self.services_total_value([self.latest_quarter - 10], 1),
            ),
        )

    def test_comparison_goods_annual_incomplete_like_for_like(self):
        at = run_app(
            base_state(
                "Termékek",
                "Összehasonlítás",
                "Éves",
                str(self.year - 1),
                str(self.year),
                comparison_mode="Országokat",
                comparison_partner_a="Ausztria",
                comparison_partner_b="Németország",
            )
        )
        current = self.current_months
        previous = self.previous_months
        deltas = kpi_deltas(at)
        # First side (Ausztria) export/import cards come first.
        self.assertAlmostEqual(
            deltas[0],
            self.pct(
                self.goods_total(current, 2, "AT"), self.goods_total(previous, 2, "AT")
            ),
            delta=0.051,
        )
        self.assertAlmostEqual(
            deltas[1],
            self.pct(
                self.goods_total(current, 1, "AT"), self.goods_total(previous, 1, "AT")
            ),
            delta=0.051,
        )

    def test_share_mode_previous_denominator_like_for_like(self):
        # Geographic page, share of total flow: the previous share
        # must use Jan-Oct 2025 for both the partner and the world
        # denominator, not the full previous year.
        from src.analysis import VALUE_SHARE

        at = run_app(
            base_state(
                "Termékek",
                "Földrajzi bontás",
                "Éves",
                str(self.year - 1),
                str(self.year),
                geo_selected_partners=["Ausztria"],
                value_type=VALUE_SHARE,
            )
        )
        current = self.current_months
        previous = self.previous_months
        share_current = (
            self.goods_total(current, 2, "AT") / self.goods_total(current, 2) * 100
        )
        share_previous = (
            self.goods_total(previous, 2, "AT") / self.goods_total(previous, 2) * 100
        )
        texts = [e.value for e in at.markdown if 'class="kpi-cim"' in e.value]
        match = re.search(r"([+-]?[\d,]+) százalékpont", texts[0])
        self.assertIsNotNone(match)
        self.assertAlmostEqual(
            float(match.group(1).replace(",", ".")),
            share_current - share_previous,
            delta=0.051,
        )


class TestAppChartsAndCategories(unittest.TestCase):
    def test_overview_annual_pre2022_footnote_not_marker(self):
        # Methodology changes are footnotes under the charts, never
        # markers drawn on them (Márton, 2026-12-13 19:03).
        at = run_app(
            base_state(
                "Termékek",
                "Áttekintés",
                "Éves",
                "2010",
                str(latest_complete_year() + 1),
            )
        )
        specs = time_series_specs(at)
        self.assertTrue(specs)
        for spec in specs:
            self.assertFalse(spec["layout"].get("shapes"))
            annotations = spec["layout"].get("annotations") or []
            self.assertNotIn(
                "KSH-táblaváltás", " ".join(str(a.get("text")) for a in annotations)
            )
            self.assertEqual(
                spec["layout"]["xaxis"]["categoryarray"],
                [str(y) for y in range(2010, latest_complete_year() + 2)],
            )
        markdown = "\n".join(e.value for e in at.markdown)
        self.assertIn("Módszertani változás: 2015-től", markdown)
        self.assertIn("Módszertani változás: 2022-től", markdown)
        self.assertNotIn("táblaváltás", markdown)

    def test_overview_services_methodology_footnote(self):
        at = run_app(
            base_state(
                "Szolgáltatások",
                "Áttekintés",
                "Negyedéves",
                "2010-Q1",
                recent_quarter_range()[1],
            )
        )
        for spec in time_series_specs(at):
            self.assertFalse(spec["layout"].get("shapes"))
        markdown = "\n".join(e.value for e in at.markdown)
        self.assertIn("Módszertani változás: 2019-től", markdown)

    def test_services_ranked_egyeb_uzleti_not_grey(self):
        at = run_app(
            base_state(
                "Szolgáltatások", "Áttekintés", "Negyedéves", *recent_quarter_range(2)
            )
        )
        found = False
        for spec in chart_specs(at):
            for trace in spec["data"]:
                labels = trace.get("y") or []
                if "Egyéb üzleti szolgáltatások" not in labels:
                    continue
                found = True
                colors = trace["marker"]["color"]
                if isinstance(colors, str):
                    colors = [colors] * len(labels)
                color_by_label = dict(zip(labels, colors))
                self.assertNotEqual(color_by_label["Egyéb üzleti szolgáltatások"], GREY)
                if "Egyéb" in color_by_label:
                    self.assertEqual(color_by_label["Egyéb"], GREY)
        self.assertTrue(found)

    def test_egyutt_pooled_goods_overview_plus_13_services(self):
        at = run_app(
            base_state(
                "Együtt",
                "Áttekintés",
                "Éves",
                "2019",
                "2025",
                category_level="Áttekintő szint",
                _previous_goods_level="Áttekintő szint",
            )
        )
        goods_overview = set(product_categories("Áttekintő szint"))
        services_detailed = set(service_categories())
        self.assertEqual(len(services_detailed), 13)
        # Pooled category bars carry no Termék:/Szolgáltatás:
        # prefix (design audit 2026-12-13); domain is colour-coded.
        # Every pooled label is a goods-overview or one of the 13
        # detailed service categories.
        pooled_labels = []
        for spec in chart_specs(at):
            for trace in spec["data"]:
                for label in trace.get("y") or []:
                    if isinstance(label, str) and label in (
                        goods_overview | services_detailed
                    ):
                        pooled_labels.append(label)
                    if isinstance(label, str):
                        self.assertFalse(
                            label.startswith(("Termék: ", "Szolgáltatás: ")), label
                        )
        self.assertTrue(pooled_labels)
        # No legacy service overview label anywhere in the charts.
        for legacy in (
            "Gyártáshoz kapcsolódó szolgáltatások",
            "Kormányzati szolgáltatások",
            "Távközlési, számítástechnikai és információs szolgáltatások",
        ):
            self.assertNotIn(legacy, pooled_labels)

    def test_legacy_service_selection_remapped_on_category_page(self):
        at = run_app(
            base_state(
                "Szolgáltatások",
                "Kategóriabontás",
                "Éves",
                "2019",
                "2025",
                category_level="Áttekintő szint",
                _previous_goods_level="Áttekintő szint",
                services_category_selected=[
                    "Gyártáshoz kapcsolódó szolgáltatások",
                    "Turizmus",
                ],
            )
        )
        widgets = [w for w in at.multiselect if w.key == "services_category_selected"]
        self.assertEqual(len(widgets), 1)
        self.assertEqual(
            set(widgets[0].value),
            {
                "Javítási és karbantartási szolgáltatások",
                "Bérmunka szolgáltatási díj",
                "Turizmus",
            },
        )
        # Options are exactly the 13 detailed categories.
        self.assertEqual(list(widgets[0].options), service_categories())

    def test_legacy_service_selection_remapped_on_query_page(self):
        at = run_app(
            base_state(
                "Szolgáltatások",
                "Lekérdezés",
                "Negyedéves",
                *recent_quarter_range(2),
                query_services_categories=[
                    "Távközlési, számítástechnikai és információs szolgáltatások"
                ],
            )
        )
        widgets = [w for w in at.multiselect if w.key == "query_services_categories"]
        self.assertEqual(
            set(widgets[0].value),
            {
                "Távközlési szolgáltatások",
                "Számítástechnikai és információs szolgáltatások",
            },
        )
        # Query table: services rows have no overview category.
        tables = [e.value for e in at.dataframe]
        self.assertTrue(tables)
        table = tables[0]
        category_rows = table[table["Bontás"] == "Kategóriák szerint"]
        self.assertTrue(len(category_rows))
        self.assertEqual(set(category_rows["Áttekintő kategória"]), {"—"})
        self.assertTrue(
            set(category_rows["Kategória"]).issubset(set(service_categories()))
        )

    def test_legacy_comparison_service_category_remapped(self):
        at = run_app(
            base_state(
                "Szolgáltatások",
                "Összehasonlítás",
                "Éves",
                "2019",
                "2025",
                comparison_mode="Kategóriákat",
                comparison_category_a="Kormányzati szolgáltatások",
                comparison_category_b="Turizmus",
                _comparison_category_domain="Szolgáltatások",
            )
        )
        widgets = [w for w in at.selectbox if w.key == "comparison_category_a"]
        self.assertEqual(
            widgets[0].value, "Máshova nem sorolt kormányzati szolgáltatások"
        )
        self.assertEqual(list(widgets[0].options), service_categories())

    def test_methodology_lists_only_detailed_services(self):
        at = run_app(
            base_state(
                "Termékek",
                "Módszertan",
                "Éves",
                "2010",
                str(latest_complete_year() + 1),
            )
        )
        # Methodology tables are scrollable HTML now.
        markdown = "\n".join(e.value for e in at.markdown)
        self.assertIn("gorgetheto-tabla", markdown)
        for category in service_categories():
            self.assertIn(category, markdown)
        self.assertIn("13 szolgáltatáskategória", markdown)


class TestEgyuttOverviewGdpMode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.at = run_app(
            {
                "domain": "Együtt",
                "page": "Áttekintés",
                "frequency": "Negyedéves",
                "_previous_frequency": "Negyedéves",
                "time_start": recent_quarter_range()[0],
                "time_end": recent_quarter_range()[1],
                "value_type": "GDP %-ában",
            }
        )
        cls.specs = chart_specs(cls.at)
        cls.markdown = markdown_text(cls.at)

    def test_egyenleg_kpi_in_euros_not_percent(self):
        # Flows in GDP %, egyenleg card in Mrd EUR.
        self.assertIn("Hazai kereskedelmi egyenleg", self.markdown)
        egyenleg_card = self.markdown.split("Hazai kereskedelmi egyenleg")[1][:300]
        self.assertIn("Mrd €", egyenleg_card)
        self.assertNotIn("százalékpont", egyenleg_card)

    def test_country_ranking_stacked_with_one_total_label(self):
        stacked = [
            spec
            for spec in self.specs
            if {trace.get("name") for trace in spec["data"]}
            == {"Termékek", "Szolgáltatások"}
        ]
        self.assertEqual(len(stacked), 2)  # export + import partners
        for spec in stacked:
            annotations = spec["layout"].get("annotations") or []
            labels = spec["data"][0]["y"]
            # Exactly one annotation per bar: the total.
            self.assertEqual(len(annotations), len(labels))
            for annotation in annotations:
                self.assertIn("%", annotation["text"])  # GDP % total
                self.assertNotIn("·", annotation["text"])

    def test_category_bars_have_no_domain_prefix(self):
        for spec in self.specs:
            for trace in spec["data"]:
                for label in trace.get("y") or []:
                    self.assertFalse(
                        str(label).startswith(("Termék:", "Szolgáltatás:")), label
                    )

    def test_ranking_labels_single_value_no_share(self):
        for spec in self.specs:
            for trace in spec["data"]:
                for text in trace.get("text") or []:
                    self.assertNotIn("·", str(text))

    def test_balance_axis_in_euros_in_percent_mode(self):
        # Time-series balance traces hover in EUR, axis unit EUR.
        balance_specs = [
            spec
            for spec in self.specs
            if any(
                "egyenleg" in str(trace.get("name", "")).lower()
                for trace in spec["data"]
            )
        ]
        self.assertTrue(balance_specs)
        for spec in balance_specs:
            for trace in spec["data"]:
                if "egyenleg" in str(trace.get("name", "")).lower():
                    for value in trace.get("customdata") or []:
                        self.assertIn("€", str(value))


class TestKpiDeltaColours(unittest.TestCase):
    def test_all_kpi_deltas_coloured(self):
        at = run_app(
            {
                "domain": "Termékek",
                "page": "Áttekintés",
                "frequency": "Negyedéves",
                "_previous_frequency": "Negyedéves",
                "time_start": recent_quarter_range()[0],
                "time_end": recent_quarter_range()[1],
            }
        )
        cards = [e.value for e in at.markdown if 'class="kpi-kartya"' in e.value]
        self.assertEqual(len(cards), 3)
        for card in cards:
            match = re.search(r"kpi-delta (kpi-delta-\w+)", card)
            self.assertIsNotNone(match, card)
            # Coloured by sign; null only for an exactly-zero delta
            # (a future revision could legitimately produce one).
            self.assertIn(
                match.group(1), ("kpi-delta-poz", "kpi-delta-neg", "kpi-delta-null")
            )
            if match.group(1) == "kpi-delta-null":
                self.assertRegex(card, r"[+-]?0,0 %")


class TestLayoutAndColours(unittest.TestCase):
    def test_egyutt_overview_2x2(self):
        overview = APP_SOURCE.split("# ---------- Áttekintés")[1].split(
            "# ---------- Földrajzi"
        )[0]
        self.assertIn("row_top = st.columns(2", overview)
        self.assertIn("row_bottom = st.columns(2", overview)
        self.assertLess(
            overview.index("overview-combined-trade"),
            overview.index("overview-eu-balance"),
        )
        self.assertLess(
            overview.index("overview-eu-balance"),
            overview.index("overview-domain-balance"),
        )

    def test_breakdown_full_viridis(self):
        self.assertNotIn("max_position=0.85", APP_SOURCE)
        self.assertIn("max_position=1.0", APP_SOURCE)

    def test_breakdown_colours_span_purple_to_yellow(self):
        at = run_app(
            {
                "domain": "Termékek",
                "page": "Földrajzi bontás",
                "frequency": "Éves",
                "_previous_frequency": "Éves",
                "time_start": str(latest_complete_year() - 1),
                "time_end": str(latest_complete_year()),
                "geo_selected_partners": ["Világ összesen"],
            }
        )
        colours = []
        for spec in chart_specs(at):
            for trace in spec["data"]:
                marker = trace.get("marker") or {}
                colour = marker.get("color")
                if isinstance(colour, str) and colour.startswith("#"):
                    colours.append(colour.upper())
        self.assertTrue(colours)
        # Viridis endpoints: purple #440154, yellow #FDE725.
        self.assertIn("#440154", colours)
        self.assertIn("#FDE725", colours)

    def test_egyutt_breakdown_pooled_only(self):
        geo = APP_SOURCE.split("# ---------- Földrajzi")[1].split(
            "# ---------- Termék-"
        )[0]
        self.assertNotIn("Termékek összetétele", geo)
        self.assertNotIn("Szolgáltatások összetétele", geo)
        category = APP_SOURCE.split("# ---------- Termék-/kategóriabontás")[1].split(
            "# ---------- Összehasonlítás"
        )[0]
        self.assertNotIn("Termékek országok", category)
        self.assertNotIn("Szolgáltatások országok", category)

    def test_methodology_tables_scrollable(self):
        methodology = APP_SOURCE.split("# ---------- Módszertan")[1]
        self.assertGreaterEqual(methodology.count("render_scrollable_table"), 4)
        self.assertIn("overflow-x: auto", APP_SOURCE)
