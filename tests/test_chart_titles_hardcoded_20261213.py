"""Guard tests (Márton 2026-12-13 evening): independent comparison
colours/scales, descriptive dynamic chart titles, and no hardcoded
data-dependent years/periods/percentages in dashboard texts."""
import ast
import pathlib
import re

from src.analysis import (
    VALUE_CONSTANT, VALUE_GDP, VALUE_SHARE,
    balance_price_phrase, build_methodology_changes,
    methodology_change_notes, rank_color_map,
    segment_range_text, segment_source_label, value_type_phrase,
)

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = (ROOT / "app.py").read_text(encoding="utf-8")


def test_methodology_changes_follow_shifted_segments():
    goods = [("KA1", "2012-01", "2016-12"), ("KA2", "2017-01", None)]
    partner = [("KD1", "2012-Q1", "2020-Q4"), ("KD2", "2021-Q1", None)]
    annual = [("KD1_W", "2019", "2020"), ("KD2_W", "2021", None)]
    changes = build_methodology_changes(goods, partner, annual)
    notes = methodology_change_notes(
        "Együtt", ["2016", "2022"], "Éves", changes=changes)
    text = " ".join(notes)
    assert "2017-től a termékadatok" in text
    assert "2021-től a szolgáltatások partnerbontása és éves bontása" in text
    assert "2015" not in text and "2022-től" not in text


def test_segment_texts_follow_shifted_frontier():
    segments = [("KA1", "2012-01", "2016-12"), ("KA2", "2017-01", None)]
    assert segment_range_text(segments) == "2012–2016 és 2017-től"
    assert segment_source_label("KA2", segments, "KN-tábla") == \
        "KSH Statinfo KA2 (KN-tábla, 2017-től)"
    assert segment_source_label("KA1", segments, "KN-tábla") == \
        "KSH Statinfo KA1 (KN-tábla, 2012–2016)"


def test_value_phrases_name_denominator_and_base():
    assert value_type_phrase(VALUE_GDP) == "a GDP százalékában"
    assert value_type_phrase(VALUE_SHARE, domain="Termékek", flow=2) == \
        "a teljes termékkivitel százalékában"
    assert value_type_phrase(
        VALUE_SHARE, domain="Szolgáltatások", flow=1) == \
        "a teljes szolgáltatásbehozatal százalékában"
    assert value_type_phrase(
        VALUE_CONSTANT, base_label="2030 Q1") == \
        "változatlan árakon (2030 Q1)"
    # Egyenleg: EUR-only, folyó áron in % modes, base prices otherwise.
    assert balance_price_phrase(VALUE_GDP) == "folyó áron"
    assert balance_price_phrase(
        VALUE_CONSTANT, base_label="2030 Q1") == \
        "változatlan árakon (2030 Q1)"



def test_comparison_panels_have_independent_colours_and_scales():
    # No shared-scale/colour forcing remains anywhere in the app.
    assert "közös skála" not in APP
    assert "_comparison_range" not in APP
    assert "_comparison_colors" not in APP
    tree = ast.parse(APP)
    panel = next(node for node in ast.walk(tree)
                 if isinstance(node, ast.FunctionDef)
                 and node.name == "comparison_panel")
    calls = [node for node in ast.walk(panel)
             if isinstance(node, ast.Call)
             and getattr(node.func, "id", "") == "halmozott_diagram"]
    assert calls
    for call in calls:
        keywords = {kw.arg for kw in call.keywords}
        assert "x_range" not in keywords
        assert "color_map" not in keywords
    # Same category, different own ranking -> different colour.
    palette = ["#440154", "#21918C", "#FDE725"]
    left = rank_color_map(["A", "B", "C"], palette)   # A largest
    right = rank_color_map(["C", "B", "A"], palette)  # C largest
    assert left["A"] != right["A"]
    assert left["A"] == right["C"]  # both rank first on their side


def test_no_hardcoded_years_in_app_ui_strings():
    """Every year/period in a user-facing string must be derived.

    Docstrings/comments are not UI text and are excluded; the only
    allowed year-like literals would be documented static
    methodology (none currently needed in app.py).
    """
    tree = ast.parse(APP)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef,
                             ast.AsyncFunctionDef, ast.ClassDef)):
            if node.body and isinstance(node.body[0], ast.Expr) \
                    and isinstance(node.body[0].value, ast.Constant):
                docstrings.add(id(node.body[0].value))
    offenders = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) \
                and isinstance(node.value, str) \
                and id(node) not in docstrings \
                and re.search(r"\b(19|20)\d\d\b", node.value):
            offenders.append((node.lineno, node.value[:80]))
    assert offenders == []


def test_chart_headers_have_no_subtitles():
    # Márton 2026-12-13: chart subtitles removed; titles/axes keep
    # the descriptive settings info.
    for marker in ("def settings_context(", "_context_html",
                   "chart_context_text", "settings_context("):
        assert marker not in APP
    for marker in ("value_type_phrase(", "balance_price_phrase(",
                   "partner_option_label(label)"):
        assert marker in APP
