"""Query page tables/downloads and export guards."""

import os
import unittest

from conftest import *  # noqa: F401,F403  (ROOT, APP_SOURCE, run_app, ...)

from src import data_access as da


def _all_goods_months():
    """Every stored goods month, from the vintage coverage."""
    record = vintage("goods_monthly")
    start, end = record["coverage_start"], record["coverage_end"]
    months, year, month = [], int(start[:4]), int(start[5:7])
    while (year, month) <= (int(end[:4]), int(end[5:7])):
        months.append(f"{year}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


class TestH2H4QueryGuardAndEmpty(unittest.TestCase):
    def test_count_only_guard(self):
        con, infos = _con_infos()
        count = da.goods_slice(
            con,
            infos["goods_monthly"],
            _all_goods_months(),
            partners=set(da.goods_partners(con, infos["goods_monthly"])),
            grain=("partner", "product"),
            count_only=True,
        )
        self.assertGreater(count, 200_000)  # guard would trigger

    def test_empty_slice_has_columns(self):
        con, infos = _con_infos()
        frame = da.services_annual_slice(
            con,
            infos["services_annual_cross"],
            ["2025"],
            partners={"__NONE__"},  # impossible sentinel
            categories={"TOTAL"},
            grain=("partner",),
        )
        self.assertTrue(frame.empty)
        self.assertIn("value_eur", frame.columns)


def test_query_egyutt_separate_tables_and_detailed_source():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(os.path.join(ROOT, "app.py"), default_timeout=180)
    for key, value in {
        "domain": "Együtt",
        "page": "Lekérdezés",
        "frequency": "Negyedéves",
        "_previous_frequency": "Negyedéves",
        "time_start": "2024-Q1",
        "time_end": "2026-Q2",
    }.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, at.exception[0].stack_trace if at.exception else ""
    # Sidebar availability popover is also a dataframe; query
    # tables are the ones with a Forrás column.
    frames = [
        element.value for element in at.dataframe if "Forrás" in element.value.columns
    ]
    assert len(frames) == 2  # separate goods + services tables
    domains = [set(frame["Adatkör"]) for frame in frames]
    assert domains == [{"Termékek"}, {"Szolgáltatások"}]
    sources = set()
    for frame in frames:
        sources |= set(frame["Forrás"])
    assert any("KA0130" in s for s in sources)
    assert any("KDA" in s for s in sources)
    assert all(s != "KSH" for s in sources)  # detailed, not bare
    labels = [button.label for button in at.download_button]
    assert any("Termékek letöltése" in label for label in labels)
    assert any("Szolgáltatások letöltése" in label for label in labels)
    assert any("Teljes külkereskedelem letöltése" in label for label in labels)


class TestQueryEgyutt(unittest.TestCase):
    def test_query_widgets_present(self):
        at = run_app(
            {
                "domain": "Együtt",
                "page": "Lekérdezés",
                "frequency": "Negyedéves",
                "_previous_frequency": "Negyedéves",
                "time_start": recent_quarter_range(3)[0],
                "time_end": recent_quarter_range(3)[1],
                "value_type": "A forgalom %-ában",
                "query_flow": "Egyenleg",
            }
        )
        labels = [widget.label for widget in at.multiselect]
        self.assertIn("Országok és országcsoportok", labels)
        self.assertIn("Termékkategóriák", labels)
        self.assertIn("Szolgáltatáskategóriák", labels)
        self.assertIn(
            "Megjelenített forgalom", [widget.label for widget in at.selectbox]
        )
        # Egyenleg column stays Mrd EUR in share mode.
        frames = at.dataframe
        self.assertTrue(frames)
        columns = list(frames[0].value.columns)
        self.assertTrue(any("egyenleg: Mrd €" in column for column in columns), columns)
