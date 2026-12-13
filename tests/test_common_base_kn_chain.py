# -*- coding: utf-8 -*-
"""Common constant-price base quarter + KN-chain history.

Márton 2026-12-13: constant prices must sit on the same time level
for goods and services (KE frontier 2026-10 vs SG frontier 2026-Q2
mixed two price bases), and the COMEXT goods history is replaced by
chaining KA0110 (2010-2014) + KA0120 (2015-2021) + KA0130 (2022-).
"""

import os
import sys

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from src import data_access as da  # noqa: E402
from src.analysis import (  # noqa: E402
    constant_price_label, crosses_seam, seam_category_positions)


def _goods_indices():
    rows = []
    for month, level in [("2026-01", 100.0), ("2026-02", 100.0),
                         ("2026-03", 100.0), ("2026-04", 110.0),
                         ("2026-05", 120.0), ("2026-06", 130.0),
                         ("2026-07", 132.0), ("2026-08", 132.0),
                         ("2026-09", 132.0), ("2026-10", 144.0)]:
        rows.append({"period": month, "flow": 2, "group": "TOTAL",
                     "level": level})
    return pd.DataFrame(rows)


def _services_indices():
    return pd.DataFrame([
        {"period": "2026-Q1", "flow": None, "group": "B-B:TOTAL",
         "level": 100.0},
        {"period": "2026-Q2", "flow": None, "group": "B-B:TOTAL",
         "level": 125.0},
    ])


def test_common_base_is_latest_quarter_in_both():
    assert da.common_constant_price_base(
        _goods_indices(), _services_indices()) == "2026-Q2"
    # SG advances but KE has not completed Q3 -> base stays Q2.
    services = pd.concat([_services_indices(), pd.DataFrame([
        {"period": "2026-Q3", "flow": None, "group": "B-B:TOTAL",
         "level": 130.0}])], ignore_index=True)
    goods = _goods_indices()
    goods = goods[goods.period <= "2026-08"]  # Q3 incomplete
    assert da.common_constant_price_base(goods, services) == "2026-Q2"
    # Both complete Q3 -> base advances.
    assert da.common_constant_price_base(
        _goods_indices(), services) == "2026-Q3"
    assert da.common_constant_price_base(None, services) is None


def test_goods_base_is_quarter_average_not_frontier_month():
    fx_monthly = {m: 400.0 for m in _goods_indices().period}
    fx_quarterly = {"2026-Q2": 400.0}
    deflator = da.goods_deflator(
        _goods_indices(), {"goods": {}}, fx_monthly,
        common_base_quarter="2026-Q2", fx_quarterly=fx_quarterly)
    # Base level = mean(110,120,130)=120. May (120) -> factor 1.
    factor, provisional = deflator.factor("2026-05", 2, "TOTAL")
    assert factor == pytest.approx(1.0)
    assert provisional is False
    # October has an observed index: exact, not provisional, and
    # expressed in Q2 prices (120/144), not October prices (1.0).
    factor, provisional = deflator.factor("2026-10", 2, "TOTAL")
    assert factor == pytest.approx(120.0 / 144.0)
    assert provisional is False
    # Beyond the KE frontier: carry-last + provisional.
    factor, provisional = deflator.factor("2026-11", 2, "TOTAL")
    assert factor == pytest.approx(120.0 / 144.0)
    assert provisional is True
    assert deflator.base_label_period == "2026-Q2"


def test_services_base_quarter_and_provisional_frontier():
    fx = {"2026-Q1": 400.0, "2026-Q2": 400.0, "2026-Q3": 400.0}
    deflator = da.services_deflator(
        _services_indices(), {"services": {}}, fx,
        common_base_quarter="2026-Q2")
    factor, provisional = deflator.factor("2026-Q2", 2, "TOTAL")
    assert factor == pytest.approx(1.0)
    assert provisional is False
    factor, provisional = deflator.factor("2026-Q3", 2, "TOTAL")
    assert factor == pytest.approx(1.0)  # carried Q2 index
    assert provisional is True
    # Base preceding the SG frontier: post-base observed quarter is
    # exact, not provisional.
    services = pd.concat([_services_indices(), pd.DataFrame([
        {"period": "2026-Q3", "flow": None, "group": "B-B:TOTAL",
         "level": 150.0}])], ignore_index=True)
    deflator = da.services_deflator(
        services, {"services": {}}, fx, common_base_quarter="2026-Q2")
    factor, provisional = deflator.factor("2026-Q3", 2, "TOTAL")
    assert factor == pytest.approx(125.0 / 150.0)
    assert provisional is False


def test_single_label_for_both_domains():
    assert constant_price_label("2026-Q2", "Negyedéves") == \
        "2026 Q2"


def test_kn_chain_segments_and_seams():
    import fetchers
    assert fetchers.GOODS_CHAIN == [("KA0110", 201001, 201412),
                                    ("KA0120", 201501, 202112)]
    periods = [str(y) for y in range(2010, 2027)]
    positions = seam_category_positions(periods, "Éves")
    assert [m for m, _ in positions] == ["2015-01", "2022-01"]
    assert crosses_seam("2015", "Éves")
    assert crosses_seam("2022", "Éves")
    assert not crosses_seam("2020", "Éves")


def test_no_comext_segment_in_stored_goods():
    path = os.path.join(ROOT, "data", "goods_monthly.parquet")
    if not os.path.isfile(path):
        pytest.skip("goods parquet not present")
    frame = pd.read_parquet(path, columns=["month", "source"])
    sources = set(frame.source.astype(str).unique())
    assert "COMEXT" not in sources
    assert sources <= {"KSH:KA0110", "KSH:KA0120", "KSH:KA0130"}
    by_source = frame.groupby(frame.source.astype(str)).month.agg(
        ["min", "max"])
    assert by_source.loc["KSH:KA0110", "min"] == 201001
    assert by_source.loc["KSH:KA0110", "max"] == 201412
    assert by_source.loc["KSH:KA0120", "min"] == 201501
    assert by_source.loc["KSH:KA0120", "max"] == 202112
    assert by_source.loc["KSH:KA0130", "min"] == 202201


def test_query_egyutt_separate_tables_and_detailed_source():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(os.path.join(ROOT, "app.py"),
                           default_timeout=180)
    for key, value in {
            "domain": "Együtt", "page": "Lekérdezés",
            "frequency": "Negyedéves",
            "_previous_frequency": "Negyedéves",
            "time_start": "2024-Q1", "time_end": "2026-Q2"}.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, at.exception[0].stack_trace \
        if at.exception else ""
    # Sidebar availability popover is also a dataframe; query
    # tables are the ones with a Forrás column.
    frames = [element.value for element in at.dataframe
              if "Forrás" in element.value.columns]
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
