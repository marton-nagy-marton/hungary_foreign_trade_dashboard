# -*- coding: utf-8 -*-
"""Regression tests for the three bugs reported 2026-12-13.

1. YoY deltas for an incomplete final period must be like-for-like:
   only the sub-periods observed in the current period count from
   the previous period (goods months, services quarters), on every
   page that shows a YoY delta (overview KPIs, breakdown KPIs in
   share mode, comparison KPIs).
2. Overview time-series charts broke when the start period was
   before 2022 (annual view): the COMEXT/KSH seam marker used the
   period label "2022" as its x coordinate, which Plotly coerces to
   category index 2022.  The marker is now placed by category index
   and only on goods/Együtt charts.
3. Services have only the 13 detailed categories; the level selector
   applies to goods only (Együtt pooled = goods at the selected
   level + 13 service categories), old overview-level selections
   remap onto the detailed categories, and a real category whose
   name contains "Egyéb" is never coloured grey by substring.

Plus the 2026-12-13 follow-ups: COMEXT-fetching code removed
(retained history/source/methodology stay), and aggregation-change
period conversion (finer: start expands to the first sub-period,
end becomes the latest available; coarser: containing period).
"""

import json
import os
import re
import unittest

import pandas as pd

from src.analysis import like_for_like_previous, rank_color_map, \
    seam_category_position
from src.overview import kpi_summary, ranked_bar_colors
from src.product_taxonomy import product_categories
from src.service_taxonomy import service_categories

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GREY = "#9E9E9E"


class TestLikeForLikeWindows(unittest.TestCase):
    GOODS_MONTHS = [f"{y}-{m:02d}" for y in range(2010, 2027)
                    for m in range(1, 13) if (y, m) <= (2026, 10)]
    SERVICES_QUARTERS = [f"{y}-Q{q}" for y in range(2010, 2027)
                         for q in range(1, 5) if (y, q) <= (2026, 3)]

    def test_goods_monthly(self):
        info = like_for_like_previous(
            "2026-10", "Havi", self.GOODS_MONTHS, "Havi")
        self.assertTrue(info["complete"])
        self.assertEqual(info["observed_subperiods"], ["2026-10"])
        self.assertEqual(info["previous_subperiods"], ["2025-10"])

    def test_goods_quarterly_incomplete(self):
        info = like_for_like_previous(
            "2026-Q4", "Negyedéves", self.GOODS_MONTHS, "Havi")
        self.assertFalse(info["complete"])
        self.assertEqual(info["observed_subperiods"], ["2026-10"])
        # October only from the previous year, not the full Q4.
        self.assertEqual(info["previous_subperiods"], ["2025-10"])

    def test_goods_annual_incomplete(self):
        info = like_for_like_previous(
            "2026", "Éves", self.GOODS_MONTHS, "Havi")
        self.assertFalse(info["complete"])
        self.assertEqual(len(info["observed_subperiods"]), 10)
        self.assertEqual(info["previous_subperiods"],
                         [f"2025-{m:02d}" for m in range(1, 11)])

    def test_goods_annual_complete(self):
        info = like_for_like_previous(
            "2025", "Éves", self.GOODS_MONTHS, "Havi")
        self.assertTrue(info["complete"])
        self.assertEqual(len(info["previous_subperiods"]), 12)

    def test_services_quarterly(self):
        info = like_for_like_previous(
            "2026-Q3", "Negyedéves", self.SERVICES_QUARTERS, "Negyedéves")
        self.assertTrue(info["complete"])
        self.assertEqual(info["previous_subperiods"], ["2025-Q3"])

    def test_services_annual_incomplete(self):
        # Annual 2026 with Q1-Q3 observed: previous window is
        # Q1-Q3 of 2025, never the full previous year.
        info = like_for_like_previous(
            "2026", "Éves", self.SERVICES_QUARTERS, "Negyedéves")
        self.assertFalse(info["complete"])
        self.assertEqual(info["observed_subperiods"],
                         ["2026-Q1", "2026-Q2", "2026-Q3"])
        self.assertEqual(info["previous_subperiods"],
                         ["2025-Q1", "2025-Q2", "2025-Q3"])

    def test_services_annual_complete(self):
        info = like_for_like_previous(
            "2025", "Éves", self.SERVICES_QUARTERS, "Negyedéves")
        self.assertTrue(info["complete"])
        self.assertEqual(len(info["previous_subperiods"]), 4)

    def test_egyutt_pools_each_domains_own_window(self):
        # Együtt annual 2026 (hypothetical incomplete): goods
        # Jan-Oct + services Q1-Q3, previous year likewise.  The
        # pooled delta must use exactly those windows.
        goods = like_for_like_previous(
            "2026", "Éves", self.GOODS_MONTHS, "Havi")
        services = like_for_like_previous(
            "2026", "Éves", self.SERVICES_QUARTERS, "Negyedéves")
        self.assertEqual(len(goods["previous_subperiods"]), 10)
        self.assertEqual(len(services["previous_subperiods"]), 3)
        # Synthetic values: 10 per goods month, 30 per services
        # quarter, both years identical -> delta must be 0, whereas
        # a full-previous-year comparison would show a fall.
        current = {1: 0.0, 2: 10 * 10 + 3 * 30, "balance": 190.0}
        previous = {1: 0.0,
                    2: len(goods["previous_subperiods"]) * 10
                    + len(services["previous_subperiods"]) * 30,
                    "balance": 190.0}
        self.assertEqual(kpi_summary(current, previous)["kivitel_delta"],
                         0.0)

    def test_previous_window_unavailable_at_data_start(self):
        info = like_for_like_previous(
            "2010", "Éves", self.GOODS_MONTHS, "Havi")
        self.assertEqual(info["previous_subperiods"], [])


class TestSeamPosition(unittest.TestCase):
    def test_annual_position_is_category_index_not_year_label(self):
        periods = [str(y) for y in range(2010, 2027)]
        # Boundary before the 2022 category (index 12), as a number.
        self.assertEqual(seam_category_position(periods, "Éves"), 11.5)

    def test_quarterly_and_monthly_positions(self):
        quarters = [f"{y}-Q{q}" for y in (2021, 2022) for q in range(1, 5)]
        self.assertEqual(
            seam_category_position(quarters, "Negyedéves"), 3.5)
        months = ["2021-11", "2021-12", "2022-01", "2022-02"]
        self.assertEqual(seam_category_position(months, "Havi"), 1.5)

    def test_no_seam_when_start_at_or_after_2022(self):
        self.assertIsNone(seam_category_position(
            ["2022", "2023"], "Éves"))
        self.assertIsNone(seam_category_position(
            ["2022-Q1", "2022-Q2"], "Negyedéves"))
        self.assertIsNone(seam_category_position(
            ["2020", "2021"], "Éves"))


class TestEgyebColours(unittest.TestCase):
    def test_ranked_bar_colors_by_identity_not_substring(self):
        items = [
            ("Egyéb üzleti szolgáltatások", 10.0, 10.0),
            ("Egyéb termékek", 5.0, 5.0),
            ("Turizmus", 20.0, 20.0),
            ("Egyéb", 3.0, 3.0),
        ]
        colors = ranked_bar_colors(items, "#440154", "Egyéb", GREY)
        self.assertEqual(colors, ["#440154", "#440154", "#440154", GREY])

    def test_pooled_domain_colour_wins_and_remainder_stays_grey(self):
        items = [
            ("Szolgáltatás: Egyéb üzleti szolgáltatások", 10.0, 10.0,
             "#21918C"),
            ("Termék: Egyéb termékek", 5.0, 5.0, "#440154"),
            ("Egyéb", 3.0, 3.0, None),
        ]
        self.assertEqual(
            ranked_bar_colors(items, "#440154", "Egyéb", GREY),
            ["#21918C", "#440154", GREY])

    def test_rank_color_map_keeps_real_egyeb_categories_coloured(self):
        colors = rank_color_map(
            ["Egyéb üzleti szolgáltatások", "Egyéb termékek", "Egyéb"],
            ["purple", "blue", "teal"])
        self.assertEqual(colors["Egyéb üzleti szolgáltatások"], "purple")
        self.assertEqual(colors["Egyéb termékek"], "blue")
        self.assertEqual(colors["Egyéb"], GREY)


# ---------------------------------------------------------------------------
# AppTest: end-to-end KPI values, chart specs and widget-state remapping
# against the stored data, with expected values computed independently
# from the parquet files.
# ---------------------------------------------------------------------------

def run_app(state):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(os.path.join(ROOT, "app.py"),
                           default_timeout=120)
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, at.exception[0].stack_trace \
        if at.exception else ""
    return at


def base_state(domain, page, frequency, start, end, **extra):
    state = {"domain": domain, "page": page, "frequency": frequency,
             "_previous_frequency": frequency,
             "time_start": start, "time_end": end}
    state.update(extra)
    return state


def kpi_deltas(at):
    """Export/import YoY % from the KPI cards, in card order."""
    deltas = []
    for element in at.markdown:
        if 'class="kpi-cim"' not in element.value:
            continue
        match = re.search(r"([+-]?[\d,]+) % az előző év", element.value)
        deltas.append(
            float(match.group(1).replace(",", ".")) if match else None)
    return deltas


def chart_specs(at):
    return [json.loads(element.proto.spec)
            for element in at.get("plotly_chart")]


def time_series_specs(at):
    names = {"Kivitel", "Behozatal", "EU-n belüli", "EU-n kívüli",
             "Termékek — kivitel", "Szolgáltatások — kivitel",
             "Termékek egyenlege", "Szolgáltatások egyenlege"}
    return [spec for spec in chart_specs(at)
            if names & {trace.get("name") for trace in spec["data"]}]


class TestAppYoY(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        goods = pd.read_parquet(
            os.path.join(ROOT, "data", "goods_monthly.parquet"),
            columns=["month", "partner", "product", "flow", "value_eur"])
        cls.goods = goods[~goods["product"].astype(str).isin(
            ["TOTAL", "00"])]
        services = pd.read_parquet(
            os.path.join(ROOT, "data", "services_quarterly.parquet"),
            columns=["quarter", "flow", "category", "value_eur",
                     "partner"])
        cls.services_total = services[
            services["partner"].isna()
            & (services["category"] == "TOTAL")]

    def goods_total(self, months, flow, partner=None):
        rows = self.goods[self.goods["month"].isin(months)
                          & (self.goods["flow"] == flow)]
        if partner is not None:
            rows = rows[rows["partner"].astype(str) == partner]
        return float(rows["value_eur"].sum())

    def services_total_value(self, quarters, flow):
        rows = self.services_total[
            self.services_total["quarter"].isin(quarters)
            & (self.services_total["flow"] == flow)]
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
        at = run_app(base_state("Termékek", "Áttekintés", "Éves",
                                "2025", "2026"))
        current = [202600 + m for m in range(1, 11)]
        previous = [202500 + m for m in range(1, 11)]
        self.assert_kpi_deltas(
            at,
            self.pct(self.goods_total(current, 2),
                     self.goods_total(previous, 2)),
            self.pct(self.goods_total(current, 1),
                     self.goods_total(previous, 1)))
        # The note describing the method is shown.
        text = " ".join(e.value for e in at.markdown)
        self.assertIn("még nem teljes", text)
        self.assertIn("ugyanezen hónapok előző évi értékeihez", text)

    def test_goods_quarterly_incomplete_like_for_like(self):
        at = run_app(base_state("Termékek", "Áttekintés", "Negyedéves",
                                "2026-Q3", "2026-Q4"))
        self.assert_kpi_deltas(
            at,
            self.pct(self.goods_total([202610], 2),
                     self.goods_total([202510], 2)),
            self.pct(self.goods_total([202610], 1),
                     self.goods_total([202510], 1)))

    def test_goods_monthly_yoy(self):
        at = run_app(base_state("Termékek", "Áttekintés", "Havi",
                                "2026-09", "2026-10"))
        self.assert_kpi_deltas(
            at,
            self.pct(self.goods_total([202610], 2),
                     self.goods_total([202510], 2)),
            self.pct(self.goods_total([202610], 1),
                     self.goods_total([202510], 1)))

    def test_services_quarterly_yoy(self):
        at = run_app(base_state("Szolgáltatások", "Áttekintés",
                                "Negyedéves", "2026-Q2", "2026-Q3"))
        self.assert_kpi_deltas(
            at,
            self.pct(self.services_total_value([20263], 2),
                     self.services_total_value([20253], 2)),
            self.pct(self.services_total_value([20263], 1),
                     self.services_total_value([20253], 1)))

    def test_egyutt_quarterly_yoy(self):
        at = run_app(base_state("Együtt", "Áttekintés", "Negyedéves",
                                "2026-Q2", "2026-Q3"))
        goods_current = [202607, 202608, 202609]
        goods_previous = [202507, 202508, 202509]
        self.assert_kpi_deltas(
            at,
            self.pct(self.goods_total(goods_current, 2)
                     + self.services_total_value([20263], 2),
                     self.goods_total(goods_previous, 2)
                     + self.services_total_value([20253], 2)),
            self.pct(self.goods_total(goods_current, 1)
                     + self.services_total_value([20263], 1),
                     self.goods_total(goods_previous, 1)
                     + self.services_total_value([20253], 1)))

    def test_comparison_goods_annual_incomplete_like_for_like(self):
        at = run_app(base_state(
            "Termékek", "Összehasonlítás", "Éves", "2025", "2026",
            comparison_mode="Országokat",
            comparison_partner_a="Ausztria",
            comparison_partner_b="Németország"))
        current = [202600 + m for m in range(1, 11)]
        previous = [202500 + m for m in range(1, 11)]
        deltas = kpi_deltas(at)
        # First side (Ausztria) export/import cards come first.
        self.assertAlmostEqual(
            deltas[0],
            self.pct(self.goods_total(current, 2, "AT"),
                     self.goods_total(previous, 2, "AT")),
            delta=0.051)
        self.assertAlmostEqual(
            deltas[1],
            self.pct(self.goods_total(current, 1, "AT"),
                     self.goods_total(previous, 1, "AT")),
            delta=0.051)

    def test_share_mode_previous_denominator_like_for_like(self):
        # Geographic page, share of total flow: the previous share
        # must use Jan-Oct 2025 for both the partner and the world
        # denominator, not the full previous year.
        from src.analysis import VALUE_SHARE
        at = run_app(base_state(
            "Termékek", "Földrajzi bontás", "Éves", "2025", "2026",
            geo_selected_partners=["Ausztria"],
            value_type=VALUE_SHARE))
        current = [202600 + m for m in range(1, 11)]
        previous = [202500 + m for m in range(1, 11)]
        share_current = (self.goods_total(current, 2, "AT")
                         / self.goods_total(current, 2) * 100)
        share_previous = (self.goods_total(previous, 2, "AT")
                          / self.goods_total(previous, 2) * 100)
        texts = [e.value for e in at.markdown
                 if 'class="kpi-cim"' in e.value]
        match = re.search(r"([+-]?[\d,]+) százalékpont", texts[0])
        self.assertIsNotNone(match)
        self.assertAlmostEqual(
            float(match.group(1).replace(",", ".")),
            share_current - share_previous, delta=0.051)


class TestAppChartsAndCategories(unittest.TestCase):
    def test_overview_annual_pre2022_footnote_not_marker(self):
        # Methodology changes are footnotes under the charts, never
        # markers drawn on them (Márton, 2026-12-13 19:03).
        at = run_app(base_state("Termékek", "Áttekintés", "Éves",
                                "2010", "2026"))
        specs = time_series_specs(at)
        self.assertTrue(specs)
        for spec in specs:
            self.assertFalse(spec["layout"].get("shapes"))
            annotations = spec["layout"].get("annotations") or []
            self.assertNotIn("KSH-táblaváltás",
                             " ".join(str(a.get("text"))
                                      for a in annotations))
            self.assertEqual(
                spec["layout"]["xaxis"]["categoryarray"],
                [str(y) for y in range(2010, 2027)])
        markdown = "\n".join(e.value for e in at.markdown)
        self.assertIn("Módszertani változás: 2015-től", markdown)
        self.assertIn("Módszertani változás: 2022-től", markdown)
        self.assertNotIn("táblaváltás", markdown)

    def test_overview_services_methodology_footnote(self):
        at = run_app(base_state("Szolgáltatások", "Áttekintés",
                                "Negyedéves", "2010-Q1", "2026-Q3"))
        for spec in time_series_specs(at):
            self.assertFalse(spec["layout"].get("shapes"))
        markdown = "\n".join(e.value for e in at.markdown)
        self.assertIn("Módszertani változás: 2019-től", markdown)

    def test_services_ranked_egyeb_uzleti_not_grey(self):
        at = run_app(base_state("Szolgáltatások", "Áttekintés",
                                "Negyedéves", "2026-Q2", "2026-Q3"))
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
                self.assertNotEqual(
                    color_by_label["Egyéb üzleti szolgáltatások"], GREY)
                if "Egyéb" in color_by_label:
                    self.assertEqual(color_by_label["Egyéb"], GREY)
        self.assertTrue(found)

    def test_egyutt_pooled_goods_overview_plus_13_services(self):
        at = run_app(base_state(
            "Együtt", "Áttekintés", "Éves", "2019", "2025",
            category_level="Áttekintő szint",
            _previous_goods_level="Áttekintő szint"))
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
                            goods_overview | services_detailed):
                        pooled_labels.append(label)
                    if isinstance(label, str):
                        self.assertFalse(label.startswith(
                            ("Termék: ", "Szolgáltatás: ")), label)
        self.assertTrue(pooled_labels)
        # No legacy service overview label anywhere in the charts.
        for legacy in ("Gyártáshoz kapcsolódó szolgáltatások",
                       "Kormányzati szolgáltatások",
                       "Távközlési, számítástechnikai és információs "
                       "szolgáltatások"):
            self.assertNotIn(legacy, pooled_labels)

    def test_legacy_service_selection_remapped_on_category_page(self):
        at = run_app(base_state(
            "Szolgáltatások", "Termék-/kategóriabontás", "Éves",
            "2019", "2025", category_level="Áttekintő szint",
            _previous_goods_level="Áttekintő szint",
            services_category_selected=[
                "Gyártáshoz kapcsolódó szolgáltatások", "Turizmus"]))
        widgets = [w for w in at.multiselect
                   if w.key == "services_category_selected"]
        self.assertEqual(len(widgets), 1)
        self.assertEqual(
            set(widgets[0].value),
            {"Javítási és karbantartási szolgáltatások",
             "Bérmunka szolgáltatási díj", "Turizmus"})
        # Options are exactly the 13 detailed categories.
        self.assertEqual(list(widgets[0].options), service_categories())

    def test_legacy_service_selection_remapped_on_query_page(self):
        at = run_app(base_state(
            "Szolgáltatások", "Lekérdezés", "Negyedéves",
            "2026-Q2", "2026-Q3",
            query_services_categories=[
                "Távközlési, számítástechnikai és információs "
                "szolgáltatások"]))
        widgets = [w for w in at.multiselect
                   if w.key == "query_services_categories"]
        self.assertEqual(
            set(widgets[0].value),
            {"Távközlési szolgáltatások",
             "Számítástechnikai és információs szolgáltatások"})
        # Query table: services rows have no overview category.
        tables = [e.value for e in at.dataframe]
        self.assertTrue(tables)
        table = tables[0]
        category_rows = table[table["Bontás"] == "Kategóriák szerint"]
        self.assertTrue(len(category_rows))
        self.assertEqual(set(category_rows["Áttekintő kategória"]),
                         {"—"})
        self.assertTrue(set(category_rows["Kategória"]).issubset(
            set(service_categories())))

    def test_legacy_comparison_service_category_remapped(self):
        at = run_app(base_state(
            "Szolgáltatások", "Összehasonlítás", "Éves",
            "2019", "2025", comparison_mode="Kategóriákat",
            comparison_category_a="Kormányzati szolgáltatások",
            comparison_category_b="Turizmus",
            _comparison_category_domain="Szolgáltatások"))
        widgets = [w for w in at.selectbox
                   if w.key == "comparison_category_a"]
        self.assertEqual(
            widgets[0].value,
            "Máshova nem sorolt kormányzati szolgáltatások")
        self.assertEqual(list(widgets[0].options), service_categories())

    def test_methodology_lists_only_detailed_services(self):
        at = run_app(base_state("Termékek", "Módszertan", "Éves",
                                "2010", "2026"))
        # Methodology tables are scrollable HTML now.
        markdown = "\n".join(e.value for e in at.markdown)
        self.assertIn("gorgetheto-tabla", markdown)
        for category in service_categories():
            self.assertIn(category, markdown)
        self.assertIn("13 szolgáltatáskategória", markdown)


class TestAppPeriodConversion(unittest.TestCase):
    """Aggregation changes through the real sidebar state machine."""

    def transition(self, domain, from_frequency, to_frequency,
                   start, end):
        at = run_app(base_state(
            domain, "Áttekintés", to_frequency, start, end,
            _previous_frequency=from_frequency))
        return (at.session_state["time_start"],
                at.session_state["time_end"])

    def test_yearly_to_quarterly_goods(self):
        self.assertEqual(
            self.transition("Termékek", "Éves", "Negyedéves",
                            "2020", "2026"),
            ("2020-Q1", "2026-Q4"))

    def test_yearly_to_quarterly_services_latest_available(self):
        self.assertEqual(
            self.transition("Szolgáltatások", "Éves", "Negyedéves",
                            "2019", "2025"),
            ("2019-Q1", "2026-Q3"))

    def test_quarterly_to_yearly_goods(self):
        self.assertEqual(
            self.transition("Termékek", "Negyedéves", "Éves",
                            "2020-Q2", "2026-Q4"),
            ("2020", "2026"))

    def test_quarterly_to_yearly_services_clamps_to_annual_cross(self):
        # Annual overview comes from the quarterly marginals (audit
        # M3), so the open year 2026 is offered; only breakdown
        # pages clamp to the annual cross (2025).
        self.assertEqual(
            self.transition("Szolgáltatások", "Negyedéves", "Éves",
                            "2020-Q2", "2026-Q3"),
            ("2020", "2026"))

    def test_quarterly_to_monthly_and_monthly_to_quarterly(self):
        self.assertEqual(
            self.transition("Termékek", "Negyedéves", "Havi",
                            "2020-Q3", "2026-Q4"),
            ("2020-07", "2026-10"))
        self.assertEqual(
            self.transition("Termékek", "Havi", "Negyedéves",
                            "2020-03", "2026-10"),
            ("2020-Q1", "2026-Q4"))

    def test_yearly_monthly_both_directions(self):
        self.assertEqual(
            self.transition("Termékek", "Éves", "Havi",
                            "2020", "2026"),
            ("2020-01", "2026-10"))
        self.assertEqual(
            self.transition("Termékek", "Havi", "Éves",
                            "2020-03", "2026-10"),
            ("2020", "2026"))


class TestNoComextFetchingCode(unittest.TestCase):
    def test_fetching_modules_and_scripts_are_gone(self):
        for relative in ("src/comext.py", "scripts/fetch_full.py",
                         "scripts/fetch_local.py",
                         "scripts/update_monthly.py",
                         "tests/test_comext.py",
                         "tests/test_fetch_local.py"):
            self.assertFalse(
                os.path.exists(os.path.join(ROOT, relative)), relative)
        # COMEXT history fully replaced by chained KN tables
        # (2026-12-13): frozen COMEXT file and transform scripts gone.
        for relative in ("data/hungary_comext_monthly.parquet",
                         "scripts/transform_comext.py",
                         "scripts/validate_splice.py"):
            self.assertFalse(
                os.path.exists(os.path.join(ROOT, relative)), relative)

    def test_nothing_references_comext_fetching(self):
        banned = ("fetch_comext", "src.comext", "fetch_full",
                  "fetch_local", "update_monthly", "FETCH_PARTNER_CODES",
                  "ec.europa.eu/eurostat/api/comext")
        for base in ("app.py", "src", "scripts", "tests", ".github"):
            path = os.path.join(ROOT, base)
            files = [path] if os.path.isfile(path) else [
                os.path.join(dirpath, name)
                for dirpath, _dirs, names in os.walk(path)
                for name in names
                if name.endswith((".py", ".yml", ".yaml"))]
            for file_path in files:
                if os.path.abspath(file_path) == os.path.abspath(__file__):
                    continue
                with open(file_path, encoding="utf-8") as handle:
                    content = handle.read()
                for needle in banned:
                    self.assertNotIn(needle, content,
                                     f"{needle} in {file_path}")


if __name__ == "__main__":
    unittest.main()
