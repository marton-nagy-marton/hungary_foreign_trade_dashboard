"""Data layer units: datasets/MNB/deflators, fetchers, update_dataset probe/gate/workflow logic (synthetic fixtures)."""

import json
import os
import tempfile
import unittest
from datetime import date

import fetchers
import pandas as pd
import pytest
import update_dataset
from conftest import *  # noqa: F401,F403  (ROOT, APP_SOURCE, run_app, ...)

from src import data_access as da
from src import datasets, deflators, mnb
from src.analysis import (  # noqa: E402
    crosses_seam,
    seam_category_positions,
)


class TestM9WorkflowLogic(unittest.TestCase):
    def test_probe_parser_specific_cell(self):
        import update_dataset as upd

        body = ("Időszak;Összesen\n2026;12345\n2026. november;6789\n").encode("utf-8")
        value = upd._parse_print_value(body, "2026-11", "M")
        self.assertEqual(value, 6789.0)

    def test_probe_parser_ambiguous_raises(self):
        import update_dataset as upd

        body = "a;111\nb;222\n".encode("utf-8")
        with self.assertRaises(upd.ProbeError):
            upd._parse_print_value(body, "2026-11", "M")

    def test_missed_state_stale_episode_resets_since(self):
        old = {
            "expected_next_period": "2026-11",
            "expected_window": {"start": "2026-12-01", "end": "2026-12-10"},
            "missed_release": {
                "expected_period": "2026-10",
                "since": "2026-11-01T00:00:00+01:00",
            },
        }
        from datetime import date

        state = datasets.missed_release_state(old, "2026-10", today=date(2026, 12, 20))
        self.assertIsNotNone(state)
        self.assertNotEqual(state["since"], "2026-11-01T00:00:00+01:00")


class TestM10Validation(unittest.TestCase):
    def test_validate_rejects_bad_period_and_schema(self):
        frame = pd.DataFrame(
            {
                "month": [202613],
                "partner": ["DE"],
                "product": ["01"],
                "flow": [1],
                "value_eur": [1.0],
                "source": ["KSH"],
            }
        )
        with self.assertRaises(datasets.ValidationError):
            datasets.validate_frame("goods_monthly", frame)
        with self.assertRaises(datasets.ValidationError):
            datasets.validate_frame("goods_monthly", frame.drop(columns=["partner"]))

    def test_reconciliation_none_fails(self):
        with self.assertRaises(datasets.ValidationError):
            datasets.reconciliation_gate(
                "goods_monthly", {"max_rel_diff_partner_chapter_sum_vs_total": None}
            )
        with self.assertRaises(datasets.ValidationError):
            datasets.reconciliation_gate("services_quarterly", {})

    def test_mnb_partial_month_not_complete(self):
        result = datasets.latest_complete_periods("D", "2026-12-11")
        self.assertEqual(result["M"], "2026-11")


class TestM11Stamp(unittest.TestCase):
    def test_stamp_includes_file_and_reference(self):
        con, infos = _con_infos()
        info = infos["goods_monthly"]
        self.assertIn(info.reference_stamp, info.version_stamp)
        self.assertIn(str(os.stat(info.path).st_size), info.version_stamp)


def _goods_indices():
    rows = []
    for month, level in [
        ("2026-01", 100.0),
        ("2026-02", 100.0),
        ("2026-03", 100.0),
        ("2026-04", 110.0),
        ("2026-05", 120.0),
        ("2026-06", 130.0),
        ("2026-07", 132.0),
        ("2026-08", 132.0),
        ("2026-09", 132.0),
        ("2026-10", 144.0),
    ]:
        rows.append({"period": month, "flow": 2, "group": "TOTAL", "level": level})
    return pd.DataFrame(rows)


def _services_indices():
    return pd.DataFrame(
        [
            {"period": "2026-Q1", "flow": None, "group": "B-B:TOTAL", "level": 100.0},
            {"period": "2026-Q2", "flow": None, "group": "B-B:TOTAL", "level": 125.0},
        ]
    )


def test_common_base_is_latest_quarter_in_both():
    assert (
        da.common_constant_price_base(_goods_indices(), _services_indices())
        == "2026-Q2"
    )
    # SG advances but KE has not completed Q3 -> base stays Q2.
    services = pd.concat(
        [
            _services_indices(),
            pd.DataFrame(
                [
                    {
                        "period": "2026-Q3",
                        "flow": None,
                        "group": "B-B:TOTAL",
                        "level": 130.0,
                    }
                ]
            ),
        ],
        ignore_index=True,
    )
    goods = _goods_indices()
    goods = goods[goods.period <= "2026-08"]  # Q3 incomplete
    assert da.common_constant_price_base(goods, services) == "2026-Q2"
    # Both complete Q3 -> base advances.
    assert da.common_constant_price_base(_goods_indices(), services) == "2026-Q3"
    assert da.common_constant_price_base(None, services) is None


def test_goods_base_is_quarter_average_not_frontier_month():
    fx_monthly = {m: 400.0 for m in _goods_indices().period}
    fx_quarterly = {"2026-Q2": 400.0}
    deflator = da.goods_deflator(
        _goods_indices(),
        {"goods": {}},
        fx_monthly,
        common_base_quarter="2026-Q2",
        fx_quarterly=fx_quarterly,
    )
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
        _services_indices(), {"services": {}}, fx, common_base_quarter="2026-Q2"
    )
    factor, provisional = deflator.factor("2026-Q2", 2, "TOTAL")
    assert factor == pytest.approx(1.0)
    assert provisional is False
    factor, provisional = deflator.factor("2026-Q3", 2, "TOTAL")
    assert factor == pytest.approx(1.0)  # carried Q2 index
    assert provisional is True
    # Base preceding the SG frontier: post-base observed quarter is
    # exact, not provisional.
    services = pd.concat(
        [
            _services_indices(),
            pd.DataFrame(
                [
                    {
                        "period": "2026-Q3",
                        "flow": None,
                        "group": "B-B:TOTAL",
                        "level": 150.0,
                    }
                ]
            ),
        ],
        ignore_index=True,
    )
    deflator = da.services_deflator(
        services, {"services": {}}, fx, common_base_quarter="2026-Q2"
    )
    factor, provisional = deflator.factor("2026-Q3", 2, "TOTAL")
    assert factor == pytest.approx(125.0 / 150.0)
    assert provisional is False


def test_kn_chain_segments_and_seams():
    import fetchers

    # Chain segments tile contiguously from the 2010 floor; a
    # future cube roll appends a segment without breaking this.
    chain = fetchers.GOODS_CHAIN
    assert chain[0][1] == 201001
    for (_c, start, end), (_n, next_start, _e) in zip(chain, chain[1:]):
        assert start <= end
        y, m = divmod(end, 100)
        assert next_start == ((y + 1) * 100 + 1 if m == 12 else y * 100 + m + 1)
    seam_years = [str(start // 100) for _c, start, _e in chain[1:]]
    seam_years.append(str((chain[-1][2] // 100) + 1))
    periods = [str(y) for y in range(2010, int(seam_years[-1]) + 2)]
    positions = seam_category_positions(periods, "Éves")
    assert [m[:4] for m, _ in positions] == seam_years
    for year in seam_years:
        assert crosses_seam(year, "Éves")
    assert not crosses_seam("2012", "Éves")


def test_period_roundtrips():
    assert datasets.month_str(202610) == "2026-10"
    assert datasets.parse_month_str("2026-10") == 202610
    assert datasets.quarter_str(20263) == "2026Q3"
    assert datasets.parse_quarter_str("2026Q3") == 20263
    assert datasets.add_months(202612, 1) == 202701
    assert datasets.add_quarters(20264, 1) == 20271
    assert list(datasets.iter_months(202611, 202702)) == [
        202611,
        202612,
        202701,
        202702,
    ]
    assert datasets.next_period_str("Q", "2026Q4") == "2027Q1"
    assert datasets.expected_window("goods_monthly", "2026-11") == (
        "2027-01-07",
        "2027-01-11",
    )


def test_latest_complete_periods():
    assert datasets.latest_complete_periods("M", "2026-10") == {
        "M": "2026-10",
        "Q": "2026Q3",
        "Y": "2025",
    }
    assert datasets.latest_complete_periods("Q", "2026Q3")["Y"] == "2025"
    assert datasets.latest_complete_periods("Y", "2025")["Q"] == "2025Q4"


def test_vintage_record_fields():
    record = datasets.build_vintage(
        "goods_monthly",
        coverage_start="2010-01",
        coverage_end="2026-10",
        latest_period="2026-10",
        row_count=10,
        content_hash="abc",
        unknown_members=[
            {"dimension": "goods partner", "code": "ZZ", "name": "Zedland"}
        ],
    )
    for field in (
        "dataset_id",
        "source_cubes",
        "coverage_start",
        "coverage_end",
        "latest_period",
        "latest_complete_period",
        "provisional_periods",
        "fetched_at",
        "last_success_at",
        "last_attempt_at",
        "expected_next_period",
        "expected_window",
        "revision_window",
        "row_count",
        "content_hash",
        "schema_version",
        "mapping_version",
        "status",
        "last_error",
        "commit_sha",
        "unknown_members",
    ):
        assert field in record
    assert record["expected_next_period"] == "2026-11"
    assert record["expected_window"]["start"] == "2027-01-07"
    json.dumps(record)


def test_validate_frame_rejects_duplicates_and_gaps():
    frame = pd.DataFrame(
        {
            "month": [202601, 202601],
            "partner": ["DE"] * 2,
            "product": ["87"] * 2,
            "flow": [2, 2],
            "value_eur": [1.0, 2.0],
            "source": ["KSH:KA0130"] * 2,
        }
    )
    with pytest.raises(datasets.ValidationError):
        datasets.validate_frame("goods_monthly", frame)
    frame = frame.drop_duplicates()
    with pytest.raises(datasets.ValidationError):
        datasets.validate_frame(
            "goods_monthly", frame, expected_periods=[202601, 202602]
        )


def test_data_floor_2010():
    # Nothing before 2010 is stored, any frequency.
    q = pd.DataFrame(
        {
            "quarter": [20094, 20101, 20262],
            "gdp_eur": [1.0, 2.0, 3.0],
            "source": ["KSH:STADAT21.2.1.3+MNB"] * 3,
        }
    )
    floored = datasets.apply_floor("gdp_quarterly", q)
    assert floored.quarter.tolist() == [20101, 20262]
    with pytest.raises(datasets.ValidationError):
        datasets.validate_frame("gdp_quarterly", q)
    m = pd.DataFrame(
        {
            "month": [200912, 201001],
            "partner": ["DE"] * 2,
            "product": ["87"] * 2,
            "flow": [2, 2],
            "value_eur": [1.0, 2.0],
            "source": ["COMEXT"] * 2,
        }
    )
    assert datasets.apply_floor("goods_monthly", m).month.tolist() == [201001]
    d = pd.DataFrame(
        {
            "date": pd.to_datetime(["2009-12-31", "2010-01-04"]).date,
            "eur_huf": [270.0, 271.0],
            "source": ["MNB"] * 2,
        }
    )
    assert len(datasets.apply_floor("mnb_eur_huf", d)) == 1
    assert datasets.DATA_FLOOR_COVERAGE == {
        "M": "2010-01",
        "Q": "2010Q1",
        "Y": "2010",
        "D": "2010-01-01",
    }


def test_missed_release_state_lifecycle():
    old = {
        "expected_next_period": "2026Q3",
        "expected_window": {"start": "2026-11-28", "end": "2026-12-05"},
    }
    # Inside window + grace: not missed yet.
    assert datasets.missed_release_state(old, "2026Q2", today=date(2026, 12, 7)) is None
    # Past window + grace, period absent: missed (the live GDP case).
    state = datasets.missed_release_state(old, "2026Q2", today=date(2026, 12, 13))
    assert state["expected_period"] == "2026Q3"
    assert state["window_end"] == "2026-12-05"
    # State persists with original `since` across later runs.
    old2 = {**old, "missed_release": state}
    state2 = datasets.missed_release_state(old2, "2026Q2", today=date(2026, 12, 20))
    assert state2["since"] == state["since"]
    # Obtained: clears.
    assert (
        datasets.missed_release_state(old2, "2026Q3", today=date(2026, 12, 20)) is None
    )
    # Vintage record carries the field either way.
    record = datasets.build_vintage(
        "gdp_quarterly",
        coverage_start="2010Q1",
        coverage_end="2026Q2",
        latest_period="2026Q2",
        row_count=66,
        content_hash="x",
        missed_release=state,
    )
    assert record["missed_release"]["expected_period"] == "2026Q3"
    json.dumps(record)


MNB_XML = b"""<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">
<s:Body><GetExchangeRatesResponse xmlns="http://www.mnb.hu/webservices/">
<GetExchangeRatesResult>&lt;MNBExchangeRates&gt;
&lt;Day date="2026-12-11"&gt;&lt;Rate unit="1" curr="EUR"&gt;368,31000&lt;/Rate&gt;&lt;/Day&gt;
&lt;Day date="2026-12-10"&gt;&lt;Rate unit="1" curr="EUR"&gt;367,56000&lt;/Rate&gt;&lt;/Day&gt;
&lt;/MNBExchangeRates&gt;</GetExchangeRatesResult>
</GetExchangeRatesResponse></s:Body></s:Envelope>"""


def test_mnb_parse_and_averages():
    rows = mnb.parse_exchange_rates_xml(MNB_XML)
    assert rows == [(date(2026, 12, 10), 367.56), (date(2026, 12, 11), 368.31)]
    averages = mnb.period_averages(rows)
    assert averages[("M", "2026-12")] == pytest.approx(367.935)
    assert averages[("Q", "2026Q4")] == pytest.approx(367.935)
    with pytest.raises(mnb.MNBError):
        mnb.parse_exchange_rates_xml(b"<not-xml")


def test_coverage_start_str_all_frequencies():
    # Regression (2026-12-14): dict-literal dispatch evaluated
    # int(first) for every freq, crashing the daily MNB update
    # whose period column holds datetime.date, not int codes.
    assert update_dataset.coverage_start_str("M", 201001) == "2010-01"
    assert update_dataset.coverage_start_str("Q", 20101) == "2010Q1"
    assert update_dataset.coverage_start_str("Y", 2010) == "2010"
    assert update_dataset.coverage_start_str("D", date(2010, 1, 4)) == "2010-01-04"


def test_mnb_update_end_to_end_mocked(tmp_path, monkeypatch):
    # Full update() path for mnb_eur_huf with the MNB fetch mocked
    # (offline) and all writes redirected to tmp_path.
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-12-10", "2026-12-11"]).date,
            "eur_huf": [367.56, 368.31],
            "source": pd.Categorical(["MNB", "MNB"]),
        }
    )
    monkeypatch.setattr(
        fetchers,
        "fetch_mnb",
        lambda start, end: (
            frame,
            {"validation": {"fixings": 2}, "unknown_members": []},
        ),
    )
    monkeypatch.setattr(
        datasets,
        "dataset_path",
        lambda dataset_id, root=None: str(tmp_path / "mnb.parquet"),
    )
    monkeypatch.setattr(
        datasets,
        "vintage_path",
        lambda dataset_id, root=None: str(tmp_path / "mnb.json"),
    )
    monkeypatch.setattr(update_dataset, "read_vintage", lambda dataset_id: None)

    summary = update_dataset.update("mnb_eur_huf", "incremental")

    assert summary["latest_period"] == "2026-12-11"
    assert summary["rows"] == 2
    record = json.loads((tmp_path / "mnb.json").read_text(encoding="utf-8"))
    assert record["coverage_start"] == "2026-12-10"
    assert record["latest_period"] == "2026-12-11"


def _price_frame():
    return pd.DataFrame(
        {
            "month": [202001, 202002, 202003],
            "flow": [2, 2, 2],
            "partner_group": ["TOTAL"] * 3,
            "group": ["57"] * 3,
            "index_level": [80.0, 88.0, 96.8],
            "source": ["KSH:KE1011"] * 3,
        }
    )


def test_deflate_goods_dynamic_base_and_fx():
    frame = pd.DataFrame(
        {
            "month": [202001, 202003],
            "product": ["87", "87"],
            "flow": [2, 2],
            "value_eur": [100.0, 100.0],
        }
    )
    fx_rows = [(date(2020, 1, 15), 330.0), (date(2020, 3, 15), 363.0)]
    out = deflators.deflate_goods(frame, _price_frame(), fx_rows, mapping={"87": "57"})
    # base = 2020-03 (latest): V * (330/363) / (80/96.8) = 110.0
    assert out.value_const_eur.iloc[0] == pytest.approx(110.0)
    assert out.value_const_eur.iloc[1] == pytest.approx(100.0)
    assert out.deflator_base_period.iloc[0] == "2020-03"
    assert not out.provisional.any()


def test_deflate_goods_provisional_carry_last():
    frame = pd.DataFrame(
        {"month": [202004], "product": ["87"], "flow": [2], "value_eur": [100.0]}
    )
    fx_rows = [(date(2020, 3, 15), 363.0), (date(2020, 4, 15), 400.0)]
    out = deflators.deflate_goods(frame, _price_frame(), fx_rows, mapping={"87": "57"})
    assert out.provisional.iloc[0]
    # index + FX frozen at base: value unchanged at today's prices
    assert out.value_const_eur.iloc[0] == pytest.approx(100.0)


def test_deflate_services_fallback_chain():
    price = pd.DataFrame(
        {
            "quarter": [20201, 20202, 20201, 20202],
            "scope": ["B-B"] * 4,
            "group": ["H", "H", "TOTAL", "TOTAL"],
            "index_level": [90.0, 99.0, 95.0, 100.0],
            "source": ["KSH:SG1A03"] * 4,
        }
    )
    frame = pd.DataFrame(
        {"quarter": [20201], "category": ["223"], "value_eur": [100.0]}
    )
    fx_rows = [(date(2020, 2, 1), 340.0), (date(2020, 5, 1), 340.0)]
    mapping = {"223": {"sg": "49", "sg_fallback": "H", "scope": "B-B"}}
    out = deflators.deflate_services(frame, price, fx_rows, mapping=mapping)
    assert out.deflator_group.iloc[0] == "H"  # 49 absent -> fallback
    assert out.value_const_eur.iloc[0] == pytest.approx(100.0 * 99.0 / 90.0)


def test_reference_mappings_cover_universe():
    goods = deflators.load_goods_mapping()
    # Coverage invariant (chapter count is a taxonomy tripwire
    # asserted once elsewhere); mappings may be reassigned.
    assert len(goods) >= 90
    assert all(isinstance(v, str) and v for v in goods.values())
    services = deflators.load_services_mapping()
    assert services
    assert all(v.get("scope") for v in services.values())


def test_merge_overwrite_keeps_frozen_segment():
    existing = pd.DataFrame(
        {
            "month": [202112, 202201],
            "partner": ["DE", "DE"],
            "product": ["87", "87"],
            "flow": [2, 2],
            "value_eur": [1.0, 2.0],
            "source": ["COMEXT", "KSH:KA0130"],
        }
    )
    fresh = pd.DataFrame(
        {
            "month": [202201, 202202],
            "partner": ["DE", "DE"],
            "product": ["87", "87"],
            "flow": [2, 2],
            "value_eur": [3.0, 4.0],
            "source": ["KSH:KA0130"] * 2,
        }
    )
    merged = fetchers.merge_overwrite(existing, fresh, "goods_monthly")
    assert merged.value_eur.tolist() == [1.0, 3.0, 4.0]
    assert str(merged.partner.dtype) == "category"
    assert str(merged.month.dtype) == "int32"


def test_chunk_cell_limit():
    import _fetch as fetch

    chunk = fetch.Chunk(
        chunk_id="x",
        cube="KA0130",
        rows=[["a"] * 100, ["b"] * 100],
        columns=[["c"] * 5],
    )
    assert chunk.cells == 50_000 > fetch.CELL_LIMIT


def test_sg_activity_harmonisation():
    assert fetchers.harmonise_sg_activity("Y581SC_TOTAL") == "TOTAL"
    assert fetchers.harmonise_sg_activity("Y581_HHHHH") == "H"
    assert fetchers.harmonise_sg_activity("Y581_JAAA58==") == "58"
    assert fetchers.harmonise_sg_activity("Y581_MAAA702=") == "702"
    assert fetchers.harmonise_sg_activity("Y581_MAAKJU==") == "69+702"


def test_probe_period_helpers():
    assert update_dataset.next_period("M", "2026-12") == "2027-01"
    assert update_dataset.next_period("Q", "2026Q3") == "2026Q4"
    assert update_dataset.period_member("Q", "2026Q3") == "2026-N3"
    assert update_dataset.period_member("M", "2026-11") == "2026-11"


def test_probe_ssq_and_print_parsing():
    ssq = update_dataset._build_ssq(
        "KA0130",
        [["K27A004_TOTAL"], ["K921A01_TOTAL"]],
        [["2026-11"], ["K70_2"], ["KAAC115"]],
    )
    assert "Cube: KA0130" in ssq and "[2026-11]" in ssq
    assert "CrossJoin" in ssq
    value = update_dataset._parse_print_value(
        "Időszak;Érték\n2026. november;1 234 567,89\n".encode("iso-8859-2")
    )
    assert value == pytest.approx(1234567.89)
    assert update_dataset._parse_print_value(b"no numbers here") is None


def test_probe_form_missing_error_carries_page_context():
    # 2026-12-28: all five Monday probes failed with a bare
    # "form with submit tab.show.button not found", leaving outage
    # vs structure change indistinguishable in the logs/issues.
    body = ("<html><head><title>Karbantartás</title></head>"
            "<body>Az oldal karbantartás miatt nem elérhető.</body>"
            "</html>").encode("utf-8")
    with pytest.raises(update_dataset.ProbeError) as excinfo:
        update_dataset._submit_form(
            None, "https://statinfo.ksh.hu/Statinfo/error.jsp",
            body, "tab.show.button")
    message = str(excinfo.value)
    assert "tab.show.button" in message
    assert "error.jsp" in message
    assert "Karbantartás" in message
    assert f"bytes={len(body)}" in message


def _stadat_gdp_xlsx(rows):
    import io

    import openpyxl

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "21.2.1.3."
    sheet.append(
        ["21.2.1.3. A bruttó hazai termék (GDP) termelése folyó áron [millió forint]"]
    )
    sheet.append(
        [
            "Év",
            "Negyedév",
            "Mezőgazdaság, erdőgazdálkodás, halászat",
            "Ipar",
            "Építőipar",
            "Szolgáltatások összesen",
            "Termékadók és -támogatások egyenlege",
            "GDP összesen (piaci beszerzési áron)",
        ]
    )
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def test_parse_stadat_gdp_identity_and_cumulative_skip():
    body = _stadat_gdp_xlsx(
        [
            ["2026.", "I.", 10, 20, 5, 40, 15, 90],
            [None, "II.", 11, 21, 6, 41, 16, 95],
            [None, "III.", 12, 22, 7, 42, 17, 100],
            [None, "IV.", None, None, None, None, None, None],
            ["2026.", "I–III.", 33, 63, 18, 123, 48, 285],
        ]
    )
    frame, facts = fetchers.parse_stadat_gdp(body)
    assert frame.quarter.tolist() == [20261, 20262, 20263]
    assert frame.gdp.tolist() == [90.0, 95.0, 100.0]
    assert facts["stadat_latest_quarter"] == "2026Q3"
    assert facts["identity_max_abs_discrepancy_million_huf"] == 0.0


def test_parse_stadat_gdp_fails_loudly_on_structure_change():
    import _fetch as fetch

    broken = _stadat_gdp_xlsx([["2026.", "I.", 10, 20, 5, 40, 15, 999]])
    with pytest.raises(fetch.FetchError):
        fetchers.parse_stadat_gdp(broken)


def test_stadat_gdp_probe_latest():
    html = """<html><body><h1>21.2.1.3.</h1><table>
    <tr><th>Év</th><th>Negyedév</th><th>GDP összesen</th></tr>
    <tr><th>2026.</th><th>II.</th><td>22 889 934</td></tr>
    <tr><th></th><th>III.</th><td>23 546 118</td></tr>
    <tr><th></th><th>IV.</th><td></td></tr>
    <tr><th>2026.</th><th>I&ndash;III.</th><td>66 191 227</td></tr>
    </table></body></html>""".encode("iso-8859-2")
    assert update_dataset.stadat_gdp_latest(html) == ("2026Q3", 23546118.0)


def test_gdp_window_is_detailed_release():
    # 2026Q4 ends 2026-12-31; probe t+60, missed after t+70.
    assert datasets.expected_window("gdp_quarterly", "2026Q4") == (
        "2027-03-01",
        "2027-03-11",
    )


class DataAccessFixtureTests(unittest.TestCase):
    """Synthetic plan-schema datasets in a temp data/ directory."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        data = cls.tmp.name
        goods = pd.DataFrame(
            [
                # month as int YYYYMM, source column present
                (202110, "DE", "87", 2, 100.0, "COMEXT"),
                (202110, "DE", "00", 2, 999.0, "COMEXT"),  # dropped
                (202110, "QP", "87", 2, 999.0, "COMEXT"),  # special partner
                (202110, "DE", "TOTAL", 2, 999.0, "COMEXT"),  # recomputed
                (202610, "DE", "87", 2, 200.0, "KSH:KA0130"),
                (202610, "AT", "85", 1, 50.0, "KSH:KA0130"),
            ],
            columns=["month", "partner", "product", "flow", "value_eur", "source"],
        )
        write_parquet(goods, os.path.join(data, "goods_monthly.parquet"))

        services_q = pd.DataFrame(
            [
                # category marginal (partner NULL), partner marginal (category NULL)
                ("2026Q3", None, "SD", 2, 300.0, "KSH:KDA12"),
                ("2026Q3", None, "SC", 2, 100.0, "KSH:KDA12"),
                ("2026Q3", None, "TOTAL", 2, 400.0, "KSH:KDA12"),
                ("2026Q3", "DE", None, 2, 250.0, "KSH:KDA42"),
                ("2026Q3", "AT", None, 2, 150.0, "KSH:KDA42"),
                ("2026Q3", "QP", None, 2, 999.0, "KSH:KDA42"),
            ],
            columns=["period", "partner", "category", "flow", "value_eur", "source"],
        )
        write_parquet(services_q, os.path.join(data, "services_quarterly.parquet"))

        services_a = pd.DataFrame(
            [
                (2025, "DE", "SD", 2, 1000.0, "KSH:KDA32_W"),
                (2025, "DE", "SC", 1, 400.0, "KSH:KDA32_W"),
                (2025, "RS", "SD", 2, 10.0, "KSH:KDA32_W"),
                # Published totals exceed the listed detail (truncated
                # partner universe in the real KDA32_W cross).
                (2025, "TOTAL", "SD", 2, 1500.0, "KSH:KDA32_W"),
                (2025, "TOTAL", "TOTAL", 2, 1600.0, "KSH:KDA32_W"),
                (2025, "DE", "TOTAL", 2, 1100.0, "KSH:KDA32_W"),
            ],
            columns=["period", "partner", "category", "flow", "value_eur", "source"],
        )
        write_parquet(services_a, os.path.join(data, "services_annual_cross.parquet"))

        prices = pd.DataFrame(
            [
                ("2026-09", 2, "57", 110.0),
                ("2026-10", 2, "57", 121.0),
                ("2026-09", 2, "TOTAL", 100.0),
                ("2026-10", 2, "TOTAL", 110.0),
            ],
            columns=["period", "flow", "group", "index_level"],
        )
        write_parquet(prices, os.path.join(data, "price_indices_goods.parquet"))

        gdp = pd.DataFrame(
            [
                ("2026Q2", 50_000_000_000.0),
                ("2025Q1", 40_000_000_000.0),
                ("2025Q2", 40_000_000_000.0),
                ("2025Q3", 40_000_000_000.0),
                ("2025Q4", 40_000_000_000.0),
            ],
            columns=["period", "gdp_eur"],
        )
        write_parquet(gdp, os.path.join(data, "gdp_quarterly.parquet"))

        mnb = pd.DataFrame(
            [
                ("2026-09-01", 390.0),
                ("2026-09-02", 392.0),
                ("2026-10-01", 400.0),
            ],
            columns=["date", "eur_huf"],
        )
        write_parquet(mnb, os.path.join(data, "mnb_eur_huf_daily.parquet"))

        os.makedirs(os.path.join(data, "vintage"))
        with open(
            os.path.join(data, "vintage", "goods_monthly.json"), "w", encoding="utf-8"
        ) as fh:
            json.dump(
                {
                    "dataset_id": "goods_monthly",
                    "content_hash": "abc123",
                    "coverage_start": "2010-01",
                    "coverage_end": "2026-10",
                    "fetched_at": "2026-12-09",
                },
                fh,
            )

        cls.con = da.connect()
        cls.infos = da.discover_datasets(cls.con, data)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_discovery_and_version_stamp_from_vintage(self):
        info = self.infos["goods_monthly"]
        self.assertTrue(info.exists)
        self.assertTrue(info.path.endswith("goods_monthly.parquet"))
        # Stamp = vintage hash + mapping + file mtime/size + reference
        # hash (audit M11); it must start with the vintage hash and
        # change when the file changes.
        self.assertTrue(info.version_stamp.startswith("abc123:"))
        self.assertGreater(len(info.version_stamp), len("abc123:"))
        self.assertFalse(self.infos["price_services_sg"].exists)

    def test_goods_slice_pushdown_exclusions_and_source(self):
        info = self.infos["goods_monthly"]
        frame = da.goods_slice(
            self.con, info, ["2021-10", "2026-10"], include_source=True
        )
        self.assertEqual(sorted(frame["source"].unique()), ["COMEXT", "KSH:KA0130"])
        # 00, TOTAL and special partner excluded from detail sums.
        total_2021 = frame[frame["month"] == "2021-10"]["value_eur"].sum()
        self.assertEqual(total_2021, 100.0)
        self.assertEqual(str(frame["partner"].dtype), "category")
        filtered = da.goods_slice(
            self.con, info, ["2026-10"], partners={"DE"}, grain=("product",)
        )
        self.assertEqual(filtered["value_eur"].sum(), 200.0)

    def test_goods_slice_bucket_and_group_grains(self):
        info = self.infos["goods_monthly"]
        bucketed = da.goods_slice(
            self.con, info, ["2026-10"], grain=(), bucket_map={"2026-10": "2026-Q4"}
        )
        self.assertEqual(sorted(bucketed["month"].unique()), ["2026-Q4"])
        self.assertEqual(bucketed["value_eur"].sum(), 250.0)
        grouped = da.goods_slice(
            self.con,
            info,
            ["2026-10"],
            grain=(),
            product_groups=[("Járművek", ("87",)), ("Gépek", ("85",))],
            eu_codes=["DE", "AT"],
        )
        self.assertEqual(set(grouped["termekkategoria"]), {"Járművek", "Gépek"})
        self.assertEqual(set(grouped["eu_zone"]), {"EU-n belüli"})

    def test_services_marginals_never_crossed(self):
        info = self.infos["services_quarterly"]
        categories = da.services_quarterly_slice(
            self.con, info, ["2026-Q3"], "category"
        )
        # Safe default: TOTAL category excluded (explicit selection
        # overrides); detail categories only.
        self.assertEqual(set(categories["category"]), {"SD", "SC"})
        partners = da.services_quarterly_slice(self.con, info, ["2026-Q3"], "partner")
        self.assertEqual(set(partners["partner"]), {"DE", "AT"})
        totals = da.services_quarterly_slice(self.con, info, ["2026-Q3"], "total")
        self.assertEqual(totals["value_eur"].sum(), 400.0)

    def test_services_annual_cross(self):
        info = self.infos["services_annual_cross"]
        frame = da.services_annual_slice(self.con, info, ["2025"])
        self.assertEqual(frame["value_eur"].sum(), 1410.0)
        partners = da.services_annual_slice(
            self.con, info, ["2025"], partners={"DE"}, grain=("category",)
        )
        self.assertEqual(partners["value_eur"].sum(), 1400.0)

    def test_services_annual_explicit_total_partner(self):
        # Published annual totals come from the TOTAL partner row; an
        # explicit selection overrides the TOTAL exclusion.
        info = self.infos["services_annual_cross"]
        frame = da.services_annual_slice(
            self.con, info, ["2025"], partners={"TOTAL"}, categories={"SD"}, grain=()
        )
        self.assertEqual(frame["value_eur"].sum(), 1500.0)
        frame = da.services_annual_slice(
            self.con, info, ["2025"], partners={"TOTAL"}, categories={"TOTAL"}, grain=()
        )
        self.assertEqual(frame["value_eur"].sum(), 1600.0)

    def test_deflator_todays_prices_and_provisional_carry(self):
        indices = da.load_price_indices(self.con, self.infos["price_goods_ke"], "Havi")
        fx = da.load_mnb_period_averages(self.con, self.infos["mnb_eur_huf"])["Havi"]
        self.assertEqual(fx["2026-09"], 391.0)
        deflator = da.goods_deflator(indices, {"goods": {}}, fx)
        self.assertEqual(deflator.base_period, "2026-10")
        # Base period: identity. September: 110 EUR at Sep prices ->
        # 110 * (391/400) / (110/121) = 118.28 at October prices.
        factor, provisional = deflator.factor("2026-10", 2, "87")
        self.assertAlmostEqual(factor, 1.0)
        self.assertFalse(provisional)
        factor, provisional = deflator.factor("2026-09", 2, "87")
        self.assertAlmostEqual(110.0 * factor, 110.0 * (391 / 400) * (121 / 110))
        # November trade, October index: carried, provisional, value
        # stays at base-period prices (factor 1 with carried index).
        factor, provisional = deflator.factor("2026-11", 2, "87")
        self.assertTrue(provisional)
        self.assertAlmostEqual(factor, 1.0)
        # Before index start: no extrapolation.
        factor, _ = deflator.factor("2020-01", 2, "87")
        self.assertTrue(pd.isna(factor))

    def test_gdp_quarterly_and_annual_complete_years_only(self):
        quarterly, annual = da.load_gdp(self.con, self.infos["gdp_quarterly"])
        self.assertEqual(quarterly["2026-Q2"], 50_000_000_000.0)
        self.assertEqual(annual, {"2025": 160_000_000_000.0})
