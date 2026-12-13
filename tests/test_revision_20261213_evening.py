"""Revision round 2026-12-13 19:03 (Márton).

- Időbeli bontás selection must not jump back to negyedéves.
- KPI YoY text green/red on every card.
- Methodology changes as footnotes under charts, services too,
  never markers on charts, never called table changes.
- Sidebar availability popover table + "Forrás: KSH".
- Együtt overview time series 2x2 grid.
- Breakdown colours span the full viridis palette.
- Együtt breakdown pages: one pooled view, no separate charts.
- Methodology tables horizontally scrollable.
- No "kocka" in user text; "tábla" instead.
"""
import json
import os
import pathlib
import re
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


def markdown_text(at):
    return "\n".join(element.value for element in at.markdown)


def chart_specs(at):
    return [json.loads(element.proto.spec)
            for element in at.get("plotly_chart")]


def frequency_radio(at):
    for radio in at.radio:
        if radio.label == "Időbeli bontás":
            return radio
    raise AssertionError("Időbeli bontás radio not found")


class TestFrequencySelection(unittest.TestCase):
    def test_switching_frequency_sticks(self):
        at = run_app({"domain": "Termékek", "page": "Áttekintés",
                      "frequency": "Negyedéves",
                      "_previous_frequency": "Negyedéves",
                      "_frequency_preference": "Negyedéves",
                      "time_start": "2025-Q3", "time_end": "2026-Q3"})
        for choice in ("Havi", "Éves", "Negyedéves", "Havi"):
            frequency_radio(at).set_value(choice).run()
            self.assertFalse(at.exception)
            self.assertEqual(at.session_state["frequency"], choice)
            self.assertEqual(
                at.session_state["_frequency_preference"], choice)

    def test_frequency_persists_across_pages_and_domains(self):
        at = run_app({"domain": "Termékek", "page": "Áttekintés",
                      "frequency": "Negyedéves",
                      "_previous_frequency": "Negyedéves",
                      "_frequency_preference": "Negyedéves",
                      "time_start": "2025-Q3", "time_end": "2026-Q3"})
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
        self.assertIn(at.session_state["frequency"],
                      ("Negyedéves", "Éves"))
        for radio in at.radio:
            if radio.label == "Adatkör":
                radio.set_value("Termékek").run()
        self.assertEqual(at.session_state["frequency"], "Havi")

    def test_forced_annual_restores_preference(self):
        at = run_app({"domain": "Együtt", "page": "Áttekintés",
                      "frequency": "Negyedéves",
                      "_previous_frequency": "Negyedéves",
                      "_frequency_preference": "Negyedéves",
                      "time_start": "2025-Q3", "time_end": "2026-Q3"})
        for radio in at.radio:
            if radio.label == "Oldal":
                radio.set_value("Földrajzi bontás").run()
        self.assertEqual(at.session_state["frequency"], "Éves")
        for radio in at.radio:
            if radio.label == "Oldal":
                radio.set_value("Áttekintés").run()
        self.assertEqual(at.session_state["frequency"], "Negyedéves")


class TestMethodologyFootnotes(unittest.TestCase):
    def test_notes_logic(self):
        from src.analysis import methodology_change_notes
        goods = methodology_change_notes(
            "Termékek", ["2010", "2026"], "Éves")
        self.assertEqual(len(goods), 2)
        self.assertTrue(all(n.startswith("Módszertani változás")
                            for n in goods))
        services = methodology_change_notes(
            "Szolgáltatások", ["2010-Q1", "2026-Q3"], "Negyedéves")
        self.assertEqual(len(services), 1)
        self.assertIn("2019-től", services[0])
        combined = methodology_change_notes(
            "Együtt", ["2010", "2026"], "Éves")
        self.assertEqual(len(combined), 3)
        # No note when the range starts at/after the change.
        self.assertEqual(methodology_change_notes(
            "Termékek", ["2022", "2026"], "Éves"), [])
        self.assertEqual(methodology_change_notes(
            "Szolgáltatások", ["2019-Q1", "2026-Q3"], "Negyedéves"),
            [])

    def test_no_seam_markers_in_source(self):
        self.assertNotIn("seam_marker", APP_SOURCE)
        self.assertNotIn("táblaváltás", APP_SOURCE)
        self.assertIn("methodology_footnote", APP_SOURCE)


class TestKpiDeltaColours(unittest.TestCase):
    def test_all_kpi_deltas_coloured(self):
        at = run_app({"domain": "Termékek", "page": "Áttekintés",
                      "frequency": "Negyedéves",
                      "_previous_frequency": "Negyedéves",
                      "time_start": "2025-Q3", "time_end": "2026-Q3"})
        cards = [e.value for e in at.markdown
                 if 'class="kpi-kartya"' in e.value]
        self.assertEqual(len(cards), 3)
        for card in cards:
            match = re.search(r'kpi-delta (kpi-delta-\w+)', card)
            self.assertIsNotNone(match, card)
            # Coloured by sign, never the old neutral flow cards
            # (zero would be null, but these deltas are non-zero).
            self.assertIn(match.group(1),
                          ("kpi-delta-poz", "kpi-delta-neg"))


class TestSidebarAndText(unittest.TestCase):
    def test_availability_popover_and_source(self):
        at = run_app({"domain": "Együtt", "page": "Áttekintés",
                      "frequency": "Negyedéves",
                      "_previous_frequency": "Negyedéves",
                      "time_start": "2025-Q3", "time_end": "2026-Q3"})
        markdown = markdown_text(at)
        self.assertIn("Forrás: KSH", markdown)
        self.assertIn("Elérhető időszakok", APP_SOURCE)
        self.assertIn("st.popover", APP_SOURCE)
        from src.analysis import availability_table_rows
        rows = availability_table_rows({
            "goods_monthly": ("2010-01", "2026-10"),
            "gdp_quarterly": ("2010-Q1", "2026-Q3")})
        self.assertEqual(rows[0]["Adatkör"], "Termékek")
        self.assertEqual(rows[0]["Bontás"], "havi")
        self.assertIn("2026. okt.", rows[0]["Elérhető időszak"])

    def test_valtozatlan_arakon_rename(self):
        from src.analysis import VALUE_CONSTANT
        self.assertEqual(VALUE_CONSTANT, "Változatlan árakon")
        for path in [ROOT / "app.py", ROOT / "README.md",
                     *sorted((ROOT / "src").glob("*.py"))]:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("mai ár", text.lower(), str(path))
        self.assertIn('f"Változatlan árakon ({label})"', APP_SOURCE)

    def test_no_kocka_in_user_text(self):
        for path in [ROOT / "app.py", ROOT / "README.md",
                     *sorted((ROOT / "src").glob("*.py"))]:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("kocka", text.lower(), str(path))


class TestLayoutAndColours(unittest.TestCase):
    def test_egyutt_overview_2x2(self):
        overview = APP_SOURCE.split("# ---------- Áttekintés")[1].split(
            "# ---------- Földrajzi")[0]
        self.assertIn("row_top = st.columns(2", overview)
        self.assertIn("row_bottom = st.columns(2", overview)
        self.assertLess(overview.index("overview-combined-trade"),
                        overview.index("overview-eu-balance"))
        self.assertLess(overview.index("overview-eu-balance"),
                        overview.index("overview-domain-balance"))

    def test_breakdown_full_viridis(self):
        self.assertNotIn("max_position=0.85", APP_SOURCE)
        self.assertIn("max_position=1.0", APP_SOURCE)

    def test_breakdown_colours_span_purple_to_yellow(self):
        at = run_app({"domain": "Termékek",
                      "page": "Földrajzi bontás",
                      "frequency": "Éves",
                      "_previous_frequency": "Éves",
                      "time_start": "2024", "time_end": "2025",
                      "geo_selected_partners": ["Világ összesen"]})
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
            "# ---------- Termék-")[0]
        self.assertNotIn("Termékek összetétele", geo)
        self.assertNotIn("Szolgáltatások összetétele", geo)
        category = APP_SOURCE.split(
            "# ---------- Termék-/kategóriabontás")[1].split(
                "# ---------- Összehasonlítás")[0]
        self.assertNotIn("Termékek országok", category)
        self.assertNotIn("Szolgáltatások országok", category)

    def test_methodology_tables_scrollable(self):
        methodology = APP_SOURCE.split("# ---------- Módszertan")[1]
        self.assertGreaterEqual(
            methodology.count("render_scrollable_table"), 4)
        self.assertIn("overflow-x: auto", APP_SOURCE)


if __name__ == "__main__":
    unittest.main()
