"""Design/UI-flow audit round (2026-12-13): named fixes + guards.

- Együtt overview time-series three charts side by side, teal
  balance line (same as single-domain chart).
- Ranking bars label only the selected értéktípus value.
- Egyenleg always in euros, never converted by % értéktípus.
- Query Együtt 2x2 widget grid.
- Együtt country ranking stacked goods/services, one total label.
- No Termék:/Szolgáltatás: prefixes on pooled category bars;
  legend below chart titles.
"""
import json
import os
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP_SOURCE = (ROOT / "app.py").read_text(encoding="utf-8")


def run_app(state):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(os.path.join(ROOT, "app.py"),
                           default_timeout=180)
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, at.exception[0].stack_trace \
        if at.exception else ""
    return at


def chart_specs(at):
    return [json.loads(element.proto.spec)
            for element in at.get("plotly_chart")]


def markdown_text(at):
    return "\n".join(element.value for element in at.markdown)


class TestSourceGuards(unittest.TestCase):
    def test_balance_line_teal_everywhere(self):
        self.assertIn("BALANCE_COLOR = OVERVIEW_VIRIDIS[4]", APP_SOURCE)
        self.assertIn("line=dict(color=BALANCE_COLOR", APP_SOURCE)
        # The old red pooled balance line is gone.
        self.assertNotIn('line=dict(color="#B42318"', APP_SOURCE)

    def test_egyutt_time_series_one_row_of_three(self):
        # Superseded 2026-12-13 19:03: 2x2 grid, last cell empty.
        overview = APP_SOURCE.split("# ---------- Áttekintés")[1].split(
            "# ---------- Földrajzi")[0]
        self.assertIn("row_top = st.columns(2", overview)
        self.assertIn("row_bottom = st.columns(2", overview)
        self.assertNotIn("columns = st.columns(3", overview)
        for key in ("overview-combined-trade",
                    "overview-domain-balance", "overview-eu-balance"):
            self.assertIn(key, overview)

    def test_query_egyutt_2x2_grid(self):
        query = APP_SOURCE.split("# ---------- Lekérdezés")[1].split(
            "# ---------- Módszertan")[0]
        self.assertIn("row_top = st.columns(2", query)
        self.assertIn("row_bottom = st.columns(2", query)

    def test_legend_below_title(self):
        # Title, then legend, then explanation in both header helpers.
        header = APP_SOURCE.split("def overview_chart_header")[1].split(
            "def overview_ranked_bar_figure")[0].split("body = (")[1]
        self.assertLess(header.index("abra-cim"),
                        header.index("abra-legenda"))
        self.assertLess(header.index("abra-legenda"),
                        header.index("abra-magyarazat"))
        breakdown = APP_SOURCE.split("def abra_megjelenit")[1].split(
            "def overview_eur_scale")[0].split("st.markdown(")[-1]
        self.assertLess(breakdown.index("abra-cim"),
                        breakdown.index("abra-legenda"))
        self.assertLess(breakdown.index("abra-legenda"),
                        breakdown.index("abra-magyarazat"))


class TestRemainderGrey(unittest.TestCase):
    def test_remainder_labels_grey_real_egyeb_not(self):
        from src.analysis import rank_color_map
        from src.overview import ranked_bar_colors
        items = [("Egyéb üzleti szolgáltatások", 10, 5),
                 ("Egyéb / meg nem nevezett", 8, 4),
                 ("Egyéb", 6, 3)]
        colors = ranked_bar_colors(
            items, "#440154", ("Egyéb", "Egyéb / meg nem nevezett"),
            "#9E9E9E")
        self.assertEqual(colors, ["#440154", "#9E9E9E", "#9E9E9E"])
        color_map = rank_color_map(
            [item[0] for item in items], ["#440154", "#35B779"],
            ("Egyéb", "Egyéb / meg nem nevezett"))
        self.assertNotEqual(
            color_map["Egyéb üzleti szolgáltatások"], "#9E9E9E")
        self.assertEqual(color_map["Egyéb / meg nem nevezett"],
                         "#9E9E9E")


class TestEgyuttOverviewGdpMode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.at = run_app({
            "domain": "Együtt", "page": "Áttekintés",
            "frequency": "Negyedéves",
            "_previous_frequency": "Negyedéves",
            "time_start": "2025-Q3", "time_end": "2026-Q3",
            "value_type": "GDP %-ában",
        })
        cls.specs = chart_specs(cls.at)
        cls.markdown = markdown_text(cls.at)

    def test_egyenleg_kpi_in_euros_not_percent(self):
        # Flows in GDP %, egyenleg card in Mrd EUR.
        self.assertIn("Hazai kereskedelmi egyenleg", self.markdown)
        egyenleg_card = self.markdown.split(
            "Hazai kereskedelmi egyenleg")[1][:300]
        self.assertIn("Mrd €", egyenleg_card)
        self.assertNotIn("százalékpont", egyenleg_card)

    def test_country_ranking_stacked_with_one_total_label(self):
        stacked = [spec for spec in self.specs
                   if {trace.get("name") for trace in spec["data"]}
                   == {"Termékek", "Szolgáltatások"}]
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
                        str(label).startswith(("Termék:", "Szolgáltatás:")),
                        label)

    def test_ranking_labels_single_value_no_share(self):
        for spec in self.specs:
            for trace in spec["data"]:
                for text in trace.get("text") or []:
                    self.assertNotIn("·", str(text))

    def test_balance_axis_in_euros_in_percent_mode(self):
        # Time-series balance traces hover in EUR, axis unit EUR.
        balance_specs = [spec for spec in self.specs
                         if any("egyenleg" in str(trace.get("name", ""))
                                .lower() for trace in spec["data"])]
        self.assertTrue(balance_specs)
        for spec in balance_specs:
            for trace in spec["data"]:
                if "egyenleg" in str(trace.get("name", "")).lower():
                    for value in trace.get("customdata") or []:
                        self.assertIn("€", str(value))


class TestQueryEgyutt(unittest.TestCase):
    def test_query_widgets_present(self):
        at = run_app({
            "domain": "Együtt", "page": "Lekérdezés",
            "frequency": "Negyedéves",
            "_previous_frequency": "Negyedéves",
            "time_start": "2026-Q1", "time_end": "2026-Q3",
            "value_type": "A forgalom %-ában",
            "query_flow": "Egyenleg",
        })
        labels = [widget.label for widget in at.multiselect]
        self.assertIn("Országok és országcsoportok", labels)
        self.assertIn("Termékkategóriák", labels)
        self.assertIn("Szolgáltatáskategóriák", labels)
        self.assertIn("Megjelenített forgalom",
                      [widget.label for widget in at.selectbox])
        # Egyenleg column stays Mrd EUR in share mode.
        frames = at.dataframe
        self.assertTrue(frames)
        columns = list(frames[0].value.columns)
        self.assertTrue(any("egyenleg: Mrd €" in column
                            for column in columns), columns)


if __name__ == "__main__":
    unittest.main()
