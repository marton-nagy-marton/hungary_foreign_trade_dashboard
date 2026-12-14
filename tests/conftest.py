# -*- coding: utf-8 -*-
"""Shared test helpers.

Frontier helpers derive the latest periods from the vintage records
(data/vintage/*.json) so tests keep working when new data arrives:
never pin a test to the current frontier period, row count or value.
Synthetic fixture periods are fine; real-data expectations must be
invariants or derived from the data itself.
"""

import ast
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
REPO_ROOT = str(ROOT)
APP_SOURCE = (ROOT / "app.py").read_text(encoding="utf-8")
APP = APP_SOURCE
GREY = "#9E9E9E"

for _path in (str(ROOT), str(ROOT / "scripts")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

__all__ = [
    "ROOT",
    "REPO_ROOT",
    "APP_SOURCE",
    "APP",
    "GREY",
    "run_app",
    "base_state",
    "chart_specs",
    "markdown_text",
    "kpi_deltas",
    "time_series_specs",
    "frequency_radio",
    "ui_strings",
    "con_infos",
    "_con_infos",
    "write_parquet",
    "vintage",
    "latest_period",
    "quarter_label",
    "shift_quarters",
    "recent_quarter_range",
    "latest_complete_year",
]


# --- frontier derivation (never hardcode the current frontier) ------


def vintage(dataset_id):
    path = ROOT / "data" / "vintage" / f"{dataset_id}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def latest_period(dataset_id):
    """Latest period string from the vintage record, e.g. '2026-10'."""
    return vintage(dataset_id)["latest_period"]


def quarter_label(year, quarter):
    return f"{year}-Q{quarter}"


def shift_quarters(label, delta):
    year, quarter = int(label[:4]), int(label[-1])
    total = year * 4 + (quarter - 1) + delta
    return quarter_label(total // 4, total % 4 + 1)


def recent_quarter_range(quarters=5):
    """(start, end) labels ending at the latest services quarter."""
    raw = latest_period("services_quarterly")  # 'YYYYQn'
    end = quarter_label(int(raw[:4]), int(raw[-1]))
    return shift_quarters(end, -(quarters - 1)), end


def latest_complete_year():
    """Latest year with complete goods data (from vintage record)."""
    return int(vintage("goods_monthly")["latest_complete_period"]["Y"])


# --- AppTest helpers ---------------------------------------------------


def run_app(state):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, at.exception[0].stack_trace if at.exception else ""
    return at


def base_state(domain, page, frequency, start, end, **extra):
    state = {
        "domain": domain,
        "page": page,
        "frequency": frequency,
        "_previous_frequency": frequency,
        "time_start": start,
        "time_end": end,
    }
    state.update(extra)
    return state


def chart_specs(at):
    return [json.loads(element.proto.spec) for element in at.get("plotly_chart")]


def markdown_text(at):
    return "\n".join(element.value for element in at.markdown)


def kpi_deltas(at):
    """Export/import YoY % from the KPI cards, in card order."""
    deltas = []
    for element in at.markdown:
        if 'class="kpi-cim"' not in element.value:
            continue
        match = re.search(r"([+-]?[\d,]+) % az előző év", element.value)
        deltas.append(float(match.group(1).replace(",", ".")) if match else None)
    return deltas


def time_series_specs(at):
    names = {
        "Kivitel",
        "Behozatal",
        "EU-n belüli",
        "EU-n kívüli",
        "Termékek — kivitel",
        "Szolgáltatások — kivitel",
        "Termékek egyenlege",
        "Szolgáltatások egyenlege",
    }
    return [
        spec
        for spec in chart_specs(at)
        if names & {trace.get("name") for trace in spec["data"]}
    ]


def frequency_radio(at):
    for radio in at.radio:
        if radio.label == "Időbeli bontás":
            return radio
    raise AssertionError("frequency radio not found")


def ui_strings():
    """All string literals in app.py except docstrings."""
    tree = ast.parse(APP_SOURCE)
    docstring_ids = set()
    for node in ast.walk(tree):
        if isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
            ):
                docstring_ids.add(id(node.body[0].value))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstring_ids
    ]


def con_infos():
    """(duckdb connection, discovered dataset infos) for stored data."""
    from src import data_access as da

    con = da.connect()
    return con, da.discover_datasets(con, str(ROOT / "data"))


_con_infos = con_infos


def write_parquet(frame, path):
    frame.to_parquet(path, index=False)
