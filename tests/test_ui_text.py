"""User-facing text guards: titles, methodology, renames, no hardcoded years/subtitles/kocka."""

import ast
import compileall
import os
import pathlib
import re
import unittest

from conftest import *  # noqa: F401,F403  (ROOT, APP_SOURCE, run_app, ...)

from src.analysis import (
    VALUE_CONSTANT,
    build_methodology_changes,
    methodology_change_notes,
    segment_range_text,
    segment_source_label,
)


class TestAppCompiles(unittest.TestCase):
    def test_app_py_compiles(self):
        # Regression guard: an unterminated string once shipped in
        # app.py and broke the whole dashboard.
        self.assertTrue(
            compileall.compile_file(str(ROOT / "app.py"), quiet=1, force=True)
        )
        compile(APP_SOURCE, "app.py", "exec")  # raises SyntaxError

    def test_no_scattered_warnings_or_notes(self):
        # All warnings/notes live in the single block above the title.
        for call in ("st.warning(", "st.info(", "st.caption(", "st.error("):
            self.assertNotIn(call, APP_SOURCE)
        self.assertLess(
            APP_SOURCE.index("figyelmeztetes-blokk"), APP_SOURCE.index('class="focim"')
        )

    def test_no_update_dates_or_jargon_in_user_text(self):
        for banned in (
            "frissítve",
            "Frissítve",
            "marginál",
            "szezonális",
            "naptári kiigazítás",
            "Adatok frissítve",
            "legutóbbi közös időszak ·",
        ):
            self.assertNotIn(banned, APP_SOURCE)

    def test_egyutt_overview_has_three_time_series_charts(self):
        overview = APP_SOURCE.split("# ---------- Áttekintés")[1].split(
            "# ---------- Földrajzi"
        )[0]
        for key in (
            "overview-combined-trade",
            "overview-domain-balance",
            "overview-eu-balance",
        ):
            self.assertIn(key, overview)
        self.assertIn("overview-export-categories-pooled", overview)
        self.assertIn("overview-import-categories-pooled", overview)


class TestNoComextFetchingCode(unittest.TestCase):
    def test_fetching_modules_and_scripts_are_gone(self):
        for relative in (
            "src/comext.py",
            "scripts/fetch_full.py",
            "scripts/fetch_local.py",
            "scripts/update_monthly.py",
            "tests/test_comext.py",
            "tests/test_fetch_local.py",
        ):
            self.assertFalse(os.path.exists(os.path.join(ROOT, relative)), relative)
        # COMEXT history fully replaced by chained KN tables
        # (2026-12-13): frozen COMEXT file and transform scripts gone.
        for relative in (
            "data/hungary_comext_monthly.parquet",
            "scripts/transform_comext.py",
            "scripts/validate_splice.py",
        ):
            self.assertFalse(os.path.exists(os.path.join(ROOT, relative)), relative)

    def test_nothing_references_comext_fetching(self):
        banned = (
            "fetch_comext",
            "src.comext",
            "fetch_full",
            "fetch_local",
            "update_monthly",
            "FETCH_PARTNER_CODES",
            "ec.europa.eu/eurostat/api/comext",
        )
        for base in ("app.py", "src", "scripts", "tests", ".github"):
            path = os.path.join(ROOT, base)
            files = (
                [path]
                if os.path.isfile(path)
                else [
                    os.path.join(dirpath, name)
                    for dirpath, _dirs, names in os.walk(path)
                    for name in names
                    if name.endswith((".py", ".yml", ".yaml"))
                ]
            )
            for file_path in files:
                if os.path.abspath(file_path) == os.path.abspath(__file__):
                    continue
                with open(file_path, encoding="utf-8") as handle:
                    content = handle.read()
                for needle in banned:
                    self.assertNotIn(needle, content, f"{needle} in {file_path}")


def test_methodology_changes_follow_shifted_segments():
    goods = [("KA1", "2012-01", "2016-12"), ("KA2", "2017-01", None)]
    partner = [("KD1", "2012-Q1", "2020-Q4"), ("KD2", "2021-Q1", None)]
    annual = [("KD1_W", "2019", "2020"), ("KD2_W", "2021", None)]
    changes = build_methodology_changes(goods, partner, annual)
    notes = methodology_change_notes(
        "Együtt", ["2016", "2022"], "Éves", changes=changes
    )
    text = " ".join(notes)
    assert "2017-től a termékadatok" in text
    assert "2021-től a szolgáltatások partnerbontása és éves bontása" in text
    assert "2015" not in text and "2022-től" not in text


def test_segment_texts_follow_shifted_frontier():
    segments = [("KA1", "2012-01", "2016-12"), ("KA2", "2017-01", None)]
    assert segment_range_text(segments) == "2012–2016 és 2017-től"
    assert (
        segment_source_label("KA2", segments, "KN-tábla")
        == "KSH Statinfo KA2 (KN-tábla, 2017-től)"
    )
    assert (
        segment_source_label("KA1", segments, "KN-tábla")
        == "KSH Statinfo KA1 (KN-tábla, 2012–2016)"
    )


def test_no_hardcoded_years_in_appui_strings():
    """Every year/period in a user-facing string must be derived.

    Docstrings/comments are not UI text and are excluded; the only
    allowed year-like literals would be documented static
    methodology (none currently needed in app.py).
    """
    tree = ast.parse(APP)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(
            node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        ):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
            ):
                docstrings.add(id(node.body[0].value))
    offenders = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
            and re.search(r"\b(19|20)\d\d\b", node.value)
        ):
            offenders.append((node.lineno, node.value[:80]))
    assert offenders == []


def test_chart_headers_have_no_subtitles():
    # Márton 2026-12-13: chart subtitles removed; titles/axes keep
    # the descriptive settings info.
    for marker in (
        "def settings_context(",
        "_context_html",
        "chart_context_text",
        "settings_context(",
    ):
        assert marker not in APP
    for marker in (
        "value_type_phrase(",
        "balance_price_phrase(",
        "partner_option_label(label)",
    ):
        assert marker in APP


class TestSourceGuards(unittest.TestCase):
    def test_balance_line_colour_everywhere(self):
        # Márton set the balance line to viridis yellow (2026-12-13).
        self.assertIn("BALANCE_COLOR = viridis_szinek(100)[92]", APP_SOURCE)
        self.assertIn("line=dict(color=BALANCE_COLOR", APP_SOURCE)
        # The old red pooled balance line is gone.
        self.assertNotIn('line=dict(color="#B42318"', APP_SOURCE)

    def test_pooled_overview_2x2_grid_keys(self):
        # Superseded 2026-12-13 19:03: 2x2 grid, last cell empty.
        overview = APP_SOURCE.split("# ---------- Áttekintés")[1].split(
            "# ---------- Földrajzi"
        )[0]
        self.assertIn("row_top = st.columns(2", overview)
        self.assertIn("row_bottom = st.columns(2", overview)
        self.assertNotIn("columns = st.columns(3", overview)
        for key in (
            "overview-combined-trade",
            "overview-domain-balance",
            "overview-eu-balance",
        ):
            self.assertIn(key, overview)

    def test_query_egyutt_2x2_grid(self):
        query = APP_SOURCE.split("# ---------- Lekérdezés")[1].split(
            "# ---------- Módszertan"
        )[0]
        self.assertIn("row_top = st.columns(2", query)
        self.assertIn("row_bottom = st.columns(2", query)

    def test_legend_below_title(self):
        # Title, then legend, then explanation in both header helpers.
        header = (
            APP_SOURCE.split("def overview_chart_header")[1]
            .split("def overview_ranked_bar_figure")[0]
            .split("body = (")[1]
        )
        self.assertLess(header.index("abra-cim"), header.index("abra-legenda"))
        self.assertLess(header.index("abra-legenda"), header.index("abra-magyarazat"))
        breakdown = (
            APP_SOURCE.split("def abra_megjelenit")[1]
            .split("def overview_eur_scale")[0]
            .split("st.markdown(")[-1]
        )
        self.assertLess(breakdown.index("abra-cim"), breakdown.index("abra-legenda"))
        self.assertLess(
            breakdown.index("abra-legenda"), breakdown.index("abra-magyarazat")
        )


def test_domain_display_name_is_teljes_kulkereskedelem():
    assert '"Együtt": "Teljes külkereskedelem"' in APP
    assert "format_func=domain_label" in APP
    # No user-visible string presents the domain as Együtt/Együttes.
    # Bare "Együtt" literals are the internal domain value (state
    # compatibility); user-visible phrasing must use the new name.
    offenders = [
        text for text in ui_strings() if "Együttes" in text or "együttes nézet" in text
    ]
    assert offenders == []


def test_eu27_not_emphasized_outside_methodology():
    offenders = [
        text
        for text in ui_strings()
        if "EU-27" in text or "jelenlegi összetétel" in text
    ]
    assert offenders == []
    # Composition documented on Módszertan instead.
    assert "Országcsoportok" in APP
    assert "_aggregate_members_text" in APP


def test_no_egyutt_qualifier_in_chart_titles():
    offenders = [
        text for text in ui_strings() if "(együtt)" in text or "(Együtt)" in text
    ]
    assert offenders == []


class TestMethodologyFootnotes(unittest.TestCase):
    def test_notes_logic(self):
        # Expected counts derive from METHODOLOGY_CHANGES, so a
        # future KSH table switch (new entry) does not break this.
        from src.analysis import (
            METHODOLOGY_CHANGES,
            methodology_change_notes,
            month_to_period,
            quarter_to_period,
        )

        end_year = str(latest_complete_year() + 1)
        cases = (
            ("Termékek", ["2010", end_year], "Éves"),
            ("Szolgáltatások", ["2010-Q1", recent_quarter_range()[1]], "Negyedéves"),
            ("Együtt", ["2010", end_year], "Éves"),
        )
        for domain, periods, bontas in cases:
            domains = (
                ("Termékek", "Szolgáltatások") if domain == "Együtt" else (domain,)
            )
            expected = 0
            for change_domain, effective, native, _text in METHODOLOGY_CHANGES:
                if change_domain not in domains:
                    continue
                eff = (
                    month_to_period(effective, bontas)
                    if native == "Havi"
                    else quarter_to_period(effective, bontas)
                )
                if periods[0] < eff <= periods[-1]:
                    expected += 1
            notes = methodology_change_notes(domain, periods, bontas)
            self.assertEqual(len(notes), expected, domain)
            self.assertTrue(all(n.startswith("Módszertani változás") for n in notes))
        # No note when the range starts at/after the last change.
        for domain, bontas, end in (
            ("Termékek", "Éves", end_year),
            ("Szolgáltatások", "Negyedéves", recent_quarter_range()[1]),
        ):
            starts = [
                month_to_period(eff, bontas)
                if native == "Havi"
                else quarter_to_period(eff, bontas)
                for d, eff, native, _t in METHODOLOGY_CHANGES
                if d == domain
            ]
            if starts and max(starts) <= end:
                self.assertEqual(
                    methodology_change_notes(domain, [max(starts), end], bontas),
                    [],
                    domain,
                )

    def test_no_seam_markers_in_source(self):
        self.assertNotIn("seam_marker", APP_SOURCE)
        self.assertNotIn("táblaváltás", APP_SOURCE)
        self.assertIn("methodology_footnote", APP_SOURCE)


class TestSidebarAndText(unittest.TestCase):
    def test_availability_section_and_source(self):
        at = run_app(
            {
                "domain": "Együtt",
                "page": "Áttekintés",
                "frequency": "Negyedéves",
                "_previous_frequency": "Negyedéves",
                "time_start": recent_quarter_range()[0],
                "time_end": recent_quarter_range()[1],
            }
        )
        markdown = markdown_text(at)
        self.assertIn("Forrás: KSH", markdown)
        # Availability is a methodology section (sidebar popover
        # removed by Márton); source footnote stays in the sidebar.
        self.assertIn("Elérhető időszakok", APP_SOURCE)
        from src.analysis import availability_table_rows

        rows = availability_table_rows(
            {
                "goods_monthly": ("2010-01", "2026-10"),
                "gdp_quarterly": ("2010-Q1", "2026-Q3"),
            }
        )
        self.assertEqual(rows[0]["Adatkör"], "Termékek")
        self.assertEqual(rows[0]["Bontás"], "havi")
        self.assertIn("2026. okt.", rows[0]["Elérhető időszak"])

    def test_valtozatlan_arakon_rename(self):
        self.assertEqual(VALUE_CONSTANT, "Változatlan árakon")
        for path in [
            ROOT / "app.py",
            ROOT / "README.md",
            *sorted((ROOT / "src").glob("*.py")),
        ]:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("mai ár", text.lower(), str(path))
        self.assertIn('f"Változatlan árakon ({label})"', APP_SOURCE)

    def test_no_kocka_in_user_text(self):
        for path in [
            ROOT / "app.py",
            ROOT / "README.md",
            *sorted((ROOT / "src").glob("*.py")),
        ]:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("kocka", text.lower(), str(path))


def test_methodology_source_descriptions_cover_chained_tables():
    # Generated from chain/vintage metadata in app.py, not hardcoded.
    app_text = pathlib.Path(ROOT, "app.py").read_text(encoding="utf-8")
    assert "def source_descriptions()" in app_text
    assert "segment_range_text(GOODS_SEGMENTS)" in app_text
    assert "segment_range_text(SERVICES_PARTNER_SEGMENTS)" in app_text
    assert "segment_range_text(SERVICES_ANNUAL_SEGMENTS)" in app_text
