# -*- coding: utf-8 -*-
"""Offline tests for the KSH data layer (src/datasets, src/mnb,
src/deflators, scripts/update_dataset probe helpers, fetchers merge).
No network: MNB XML is a recorded-shape fixture, frames are synthetic.
"""

import json
import os
import sys
from datetime import date

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from src import datasets, deflators, mnb  # noqa: E402
import fetchers  # noqa: E402
import update_dataset  # noqa: E402


# --- periods / vintage ------------------------------------------------------

def test_period_roundtrips():
    assert datasets.month_str(202610) == "2026-10"
    assert datasets.parse_month_str("2026-10") == 202610
    assert datasets.quarter_str(20263) == "2026Q3"
    assert datasets.parse_quarter_str("2026Q3") == 20263
    assert datasets.add_months(202612, 1) == 202701
    assert datasets.add_quarters(20264, 1) == 20271
    assert list(datasets.iter_months(202611, 202702)) == [
        202611, 202612, 202701, 202702]
    assert datasets.next_period_str("Q", "2026Q4") == "2027Q1"
    assert datasets.expected_window("goods_monthly", "2026-11") == (
        "2027-01-07", "2027-01-11")


def test_latest_complete_periods():
    assert datasets.latest_complete_periods("M", "2026-10") == {
        "M": "2026-10", "Q": "2026Q3", "Y": "2025"}
    assert datasets.latest_complete_periods("Q", "2026Q3")["Y"] == "2025"
    assert datasets.latest_complete_periods("Y", "2025")["Q"] == "2025Q4"


def test_vintage_record_fields():
    record = datasets.build_vintage(
        "goods_monthly", coverage_start="2010-01",
        coverage_end="2026-10", latest_period="2026-10", row_count=10,
        content_hash="abc",
        unknown_members=[{"dimension": "goods partner", "code": "ZZ",
                          "name": "Zedland"}])
    for field in ("dataset_id", "source_cubes", "coverage_start",
                  "coverage_end", "latest_period",
                  "latest_complete_period", "provisional_periods",
                  "fetched_at", "last_success_at", "last_attempt_at",
                  "expected_next_period", "expected_window",
                  "revision_window", "row_count", "content_hash",
                  "schema_version", "mapping_version", "status",
                  "last_error", "commit_sha", "unknown_members"):
        assert field in record
    assert record["expected_next_period"] == "2026-11"
    assert record["expected_window"]["start"] == "2027-01-07"
    json.dumps(record)  # must be JSON-serialisable


def test_validate_frame_rejects_duplicates_and_gaps():
    frame = pd.DataFrame({"month": [202601, 202601], "partner": ["DE"] * 2,
                          "product": ["87"] * 2, "flow": [2, 2],
                          "value_eur": [1.0, 2.0], "source": ["KSH:KA0130"] * 2})
    with pytest.raises(datasets.ValidationError):
        datasets.validate_frame("goods_monthly", frame)
    frame = frame.drop_duplicates()
    with pytest.raises(datasets.ValidationError):
        datasets.validate_frame("goods_monthly", frame,
                                expected_periods=[202601, 202602])


def test_data_floor_2010():
    # Nothing before 2010 is stored, any frequency.
    q = pd.DataFrame({"quarter": [20094, 20101, 20262],
                      "gdp_eur": [1.0, 2.0, 3.0], "source": ["KSH:STADAT21.2.1.3+MNB"] * 3})
    floored = datasets.apply_floor("gdp_quarterly", q)
    assert floored.quarter.tolist() == [20101, 20262]
    with pytest.raises(datasets.ValidationError):
        datasets.validate_frame("gdp_quarterly", q)
    m = pd.DataFrame({"month": [200912, 201001], "partner": ["DE"] * 2,
                      "product": ["87"] * 2, "flow": [2, 2],
                      "value_eur": [1.0, 2.0], "source": ["COMEXT"] * 2})
    assert datasets.apply_floor("goods_monthly", m).month.tolist() == [201001]
    d = pd.DataFrame({"date": pd.to_datetime(
        ["2009-12-31", "2010-01-04"]).date,
        "eur_huf": [270.0, 271.0], "source": ["MNB"] * 2})
    assert len(datasets.apply_floor("mnb_eur_huf", d)) == 1
    assert datasets.DATA_FLOOR_COVERAGE == {
        "M": "2010-01", "Q": "2010Q1", "Y": "2010", "D": "2010-01-01"}


def test_missed_release_state_lifecycle():
    old = {"expected_next_period": "2026Q3",
           "expected_window": {"start": "2026-11-28", "end": "2026-12-05"}}
    # Inside window + grace: not missed yet.
    assert datasets.missed_release_state(
        old, "2026Q2", today=date(2026, 12, 7)) is None
    # Past window + grace, period absent: missed (the live GDP case).
    state = datasets.missed_release_state(
        old, "2026Q2", today=date(2026, 12, 13))
    assert state["expected_period"] == "2026Q3"
    assert state["window_end"] == "2026-12-05"
    # State persists with original `since` across later runs.
    old2 = {**old, "missed_release": state}
    state2 = datasets.missed_release_state(
        old2, "2026Q2", today=date(2026, 12, 20))
    assert state2["since"] == state["since"]
    # Obtained: clears.
    assert datasets.missed_release_state(
        old2, "2026Q3", today=date(2026, 12, 20)) is None
    # Vintage record carries the field either way.
    record = datasets.build_vintage(
        "gdp_quarterly", coverage_start="2010Q1", coverage_end="2026Q2",
        latest_period="2026Q2", row_count=66, content_hash="x",
        missed_release=state)
    assert record["missed_release"]["expected_period"] == "2026Q3"
    json.dumps(record)


# --- MNB --------------------------------------------------------------------

MNB_XML = b"""<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">
<s:Body><GetExchangeRatesResponse xmlns="http://www.mnb.hu/webservices/">
<GetExchangeRatesResult>&lt;MNBExchangeRates&gt;
&lt;Day date="2026-12-11"&gt;&lt;Rate unit="1" curr="EUR"&gt;368,31000&lt;/Rate&gt;&lt;/Day&gt;
&lt;Day date="2026-12-10"&gt;&lt;Rate unit="1" curr="EUR"&gt;367,56000&lt;/Rate&gt;&lt;/Day&gt;
&lt;/MNBExchangeRates&gt;</GetExchangeRatesResult>
</GetExchangeRatesResponse></s:Body></s:Envelope>"""


def test_mnb_parse_and_averages():
    rows = mnb.parse_exchange_rates_xml(MNB_XML)
    assert rows == [(date(2026, 12, 10), 367.56),
                    (date(2026, 12, 11), 368.31)]
    averages = mnb.period_averages(rows)
    assert averages[("M", "2026-12")] == pytest.approx(367.935)
    assert averages[("Q", "2026Q4")] == pytest.approx(367.935)
    with pytest.raises(mnb.MNBError):
        mnb.parse_exchange_rates_xml(b"<not-xml")


# --- deflators: dynamic base = today's prices, FX-adjusted ------------------

def _price_frame():
    return pd.DataFrame({
        "month": [202001, 202002, 202003],
        "flow": [2, 2, 2],
        "partner_group": ["TOTAL"] * 3,
        "group": ["57"] * 3,
        "index_level": [80.0, 88.0, 96.8],
        "source": ["KSH:KE1011"] * 3,
    })


def test_deflate_goods_dynamic_base_and_fx():
    frame = pd.DataFrame({"month": [202001, 202003], "product": ["87", "87"],
                          "flow": [2, 2], "value_eur": [100.0, 100.0]})
    fx_rows = [(date(2020, 1, 15), 330.0), (date(2020, 3, 15), 363.0)]
    out = deflators.deflate_goods(frame, _price_frame(), fx_rows,
                                  mapping={"87": "57"})
    # base = 2020-03 (latest): V * (330/363) / (80/96.8) = 110.0
    assert out.value_const_eur.iloc[0] == pytest.approx(110.0)
    assert out.value_const_eur.iloc[1] == pytest.approx(100.0)
    assert out.deflator_base_period.iloc[0] == "2020-03"
    assert not out.provisional.any()


def test_deflate_goods_provisional_carry_last():
    frame = pd.DataFrame({"month": [202004], "product": ["87"],
                          "flow": [2], "value_eur": [100.0]})
    fx_rows = [(date(2020, 3, 15), 363.0), (date(2020, 4, 15), 400.0)]
    out = deflators.deflate_goods(frame, _price_frame(), fx_rows,
                                  mapping={"87": "57"})
    assert out.provisional.iloc[0]
    # index + FX frozen at base: value unchanged at today's prices
    assert out.value_const_eur.iloc[0] == pytest.approx(100.0)


def test_deflate_services_fallback_chain():
    price = pd.DataFrame({
        "quarter": [20201, 20202, 20201, 20202],
        "scope": ["B-B"] * 4,
        "group": ["H", "H", "TOTAL", "TOTAL"],
        "index_level": [90.0, 99.0, 95.0, 100.0],
        "source": ["KSH:SG1A03"] * 4,
    })
    frame = pd.DataFrame({"quarter": [20201], "category": ["223"],
                          "value_eur": [100.0]})
    fx_rows = [(date(2020, 2, 1), 340.0), (date(2020, 5, 1), 340.0)]
    mapping = {"223": {"sg": "49", "sg_fallback": "H", "scope": "B-B"}}
    out = deflators.deflate_services(frame, price, fx_rows, mapping=mapping)
    assert out.deflator_group.iloc[0] == "H"  # 49 absent -> fallback
    assert out.value_const_eur.iloc[0] == pytest.approx(100.0 * 99.0 / 90.0)


def test_reference_mappings_cover_universe():
    goods = deflators.load_goods_mapping()
    assert len(goods) == 97 and goods["27"] == "33" and goods["87"] == "57"
    services = deflators.load_services_mapping()
    assert services["236"]["scope"] == "B-ALL"
    assert services["253"]["quality"] == "no_proxy_total_fallback"


# --- merge / chunking --------------------------------------------------------

def test_merge_overwrite_keeps_frozen_segment():
    existing = pd.DataFrame({
        "month": [202112, 202201], "partner": ["DE", "DE"],
        "product": ["87", "87"], "flow": [2, 2],
        "value_eur": [1.0, 2.0], "source": ["COMEXT", "KSH:KA0130"]})
    fresh = pd.DataFrame({
        "month": [202201, 202202], "partner": ["DE", "DE"],
        "product": ["87", "87"], "flow": [2, 2],
        "value_eur": [3.0, 4.0], "source": ["KSH:KA0130"] * 2})
    merged = fetchers.merge_overwrite(existing, fresh, "goods_monthly")
    assert merged.value_eur.tolist() == [1.0, 3.0, 4.0]
    assert str(merged.partner.dtype) == "category"
    assert str(merged.month.dtype) == "int32"


def test_chunk_cell_limit():
    import _fetch as fetch

    chunk = fetch.Chunk(chunk_id="x", cube="KA0130",
                        rows=[["a"] * 100, ["b"] * 100],
                        columns=[["c"] * 5])
    assert chunk.cells == 50_000 > fetch.CELL_LIMIT


def test_sg_activity_harmonisation():
    assert fetchers.harmonise_sg_activity("Y581SC_TOTAL") == "TOTAL"
    assert fetchers.harmonise_sg_activity("Y581_HHHHH") == "H"
    assert fetchers.harmonise_sg_activity("Y581_JAAA58==") == "58"
    assert fetchers.harmonise_sg_activity("Y581_MAAA702=") == "702"
    assert fetchers.harmonise_sg_activity("Y581_MAAKJU==") == "69+702"


# --- probe helpers (stdlib) ---------------------------------------------------

def test_probe_period_helpers():
    assert update_dataset.next_period("M", "2026-12") == "2027-01"
    assert update_dataset.next_period("Q", "2026Q3") == "2026Q4"
    assert update_dataset.period_member("Q", "2026Q3") == "2026-N3"
    assert update_dataset.period_member("M", "2026-11") == "2026-11"


def test_probe_ssq_and_print_parsing():
    ssq = update_dataset._build_ssq(
        "KA0130", [["K27A004_TOTAL"], ["K921A01_TOTAL"]],
        [["2026-11"], ["K70_2"], ["KAAC115"]])
    assert "Cube: KA0130" in ssq and "[2026-11]" in ssq
    assert "CrossJoin" in ssq
    value = update_dataset._parse_print_value(
        "Időszak;Érték\n2026. november;1 234 567,89\n".encode("iso-8859-2"))
    assert value == pytest.approx(1234567.89)
    assert update_dataset._parse_print_value(b"no numbers here") is None


# --- GDP: STADAT 21.2.1.3 ------------------------------------------------------

def _stadat_gdp_xlsx(rows):
    import io

    import openpyxl

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "21.2.1.3."
    sheet.append(["21.2.1.3. A bruttó hazai termék (GDP) termelése "
                  "folyó áron [millió forint]"])
    sheet.append(["Év", "Negyedév",
                  "Mezőgazdaság, erdőgazdálkodás, halászat", "Ipar",
                  "Építőipar", "Szolgáltatások összesen",
                  "Termékadók és -támogatások egyenlege",
                  "GDP összesen (piaci beszerzési áron)"])
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def test_parse_stadat_gdp_identity_and_cumulative_skip():
    body = _stadat_gdp_xlsx([
        ["2026.", "I.", 10, 20, 5, 40, 15, 90],
        [None, "II.", 11, 21, 6, 41, 16, 95],
        [None, "III.", 12, 22, 7, 42, 17, 100],
        [None, "IV.", None, None, None, None, None, None],
        ["2026.", "I–III.", 33, 63, 18, 123, 48, 285],
    ])
    frame, facts = fetchers.parse_stadat_gdp(body)
    assert frame.quarter.tolist() == [20261, 20262, 20263]
    assert frame.gdp.tolist() == [90.0, 95.0, 100.0]
    assert facts["stadat_latest_quarter"] == "2026Q3"
    assert facts["identity_max_abs_discrepancy_million_huf"] == 0.0


def test_parse_stadat_gdp_fails_loudly_on_structure_change():
    import _fetch as fetch

    broken = _stadat_gdp_xlsx([["2026.", "I.", 10, 20, 5, 40, 15, 999]])
    with pytest.raises(fetch.FetchError):
        fetchers.parse_stadat_gdp(broken)  # identity broken


def test_stadat_gdp_probe_latest():
    html = """<html><body><h1>21.2.1.3.</h1><table>
    <tr><th>Év</th><th>Negyedév</th><th>GDP összesen</th></tr>
    <tr><th>2026.</th><th>II.</th><td>22 889 934</td></tr>
    <tr><th></th><th>III.</th><td>23 546 118</td></tr>
    <tr><th></th><th>IV.</th><td></td></tr>
    <tr><th>2026.</th><th>I&ndash;III.</th><td>66 191 227</td></tr>
    </table></body></html>""".encode("iso-8859-2")
    assert update_dataset.stadat_gdp_latest(html) == (
        "2026Q3", 23546118.0)


def test_gdp_window_is_detailed_release():
    # 2026Q4 ends 2026-12-31; probe t+60, missed after t+70.
    assert datasets.expected_window("gdp_quarterly", "2026Q4") == (
        "2027-03-01", "2027-03-11")
