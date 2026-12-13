"""Guard tests (Márton 2026-12-13 19:54): domain renamed to
Teljes külkereskedelem, chart subtitles removed, EU composition
documented once on Módszertan instead of emphasized everywhere."""
import ast
import pathlib

from src.reference import AGGREGATES, COUNTRY_NAMES, EU_MEMBERS_HU_NELKUL

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = (ROOT / "app.py").read_text(encoding="utf-8")


def _ui_strings():
    tree = ast.parse(APP)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef,
                             ast.AsyncFunctionDef, ast.ClassDef)):
            if node.body and isinstance(node.body[0], ast.Expr) \
                    and isinstance(node.body[0].value, ast.Constant):
                docstrings.add(id(node.body[0].value))
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings]


def test_domain_display_name_is_teljes_kulkereskedelem():
    assert '"Együtt": "Teljes külkereskedelem"' in APP
    assert "format_func=domain_label" in APP
    # No user-visible string presents the domain as Együtt/Együttes.
    # Bare "Együtt" literals are the internal domain value (state
    # compatibility); user-visible phrasing must use the new name.
    offenders = [text for text in _ui_strings()
                 if "Együttes" in text or "együttes nézet" in text]
    assert offenders == []


def test_no_chart_subtitles():
    for marker in ("settings_context", "_context_html",
                   "chart_context_text"):
        assert marker not in APP


def test_eu27_not_emphasized_outside_methodology():
    offenders = [text for text in _ui_strings()
                 if "EU-27" in text or "jelenlegi összetétel" in text]
    assert offenders == []
    # Composition documented on Módszertan instead.
    assert "Országcsoportok" in APP
    assert "_aggregate_members_text" in APP


def test_geo_aggregate_membership():
    eu = AGGREGATES["Európai Unió"]
    assert set(EU_MEMBERS_HU_NELKUL) <= set(eu)
    assert "HR" in eu and "GB" not in eu and "HU" not in eu
    assert len(EU_MEMBERS_HU_NELKUL) == 26
    assert all(COUNTRY_NAMES[code] for code in EU_MEMBERS_HU_NELKUL)
    non_eu = AGGREGATES["EU-n kívüli országok"]
    assert "GB" in non_eu and "HR" not in non_eu
    assert not set(eu) & set(non_eu)


def test_no_egyutt_qualifier_in_chart_titles():
    offenders = [text for text in _ui_strings()
                 if "(együtt)" in text or "(Együtt)" in text]
    assert offenders == []
