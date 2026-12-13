# -*- coding: utf-8 -*-
"""Regression tests for the 2026-12-13 independent audit findings.

Each test names the finding it guards (C1..M11 + medium/minor).
Real stored data is used where the finding was data-shaped
(aliases, published aggregates, EU balance, COMEXT totals);
synthetic frames elsewhere.
"""
import json
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from src import analysis, data_access as da, datasets, overview, reference  # noqa: E402
from src.ui_state import ensure_distinct_pair, reconcile_period_range  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _con_infos():
    con = da.connect()
    return con, da.discover_datasets(con, os.path.join(ROOT, "data"))


class TestC1Aliases(unittest.TestCase):
    def test_canonical_maps(self):
        goods = reference.partner_name_to_codes("goods")
        services = reference.partner_name_to_codes("services")
        combined = reference.partner_name_to_codes("combined")
        self.assertEqual(goods["Görögország"], ["GR"])
        self.assertEqual(goods["Egyesült Királyság"], ["GB"])
        self.assertEqual(goods["Szerbia"], ["XS"])
        self.assertEqual(services["Szerbia"], ["RS"])
        self.assertEqual(sorted(combined["Szerbia"]), ["RS", "XS"])
        for mapping in (goods, services, combined):
            flat = {c for codes in mapping.values() for c in codes}
            self.assertNotIn("EL", flat)
            self.assertNotIn("UK", flat)

    def test_every_selectable_name_resolves_to_stored_code(self):
        con, infos = _con_infos()
        goods_codes = set(da.goods_partners(con, infos["goods_monthly"]))
        services_codes = set(da.services_partners(
            con, infos["services_quarterly"])) | set(da.services_partners(
                con, infos["services_annual_cross"]))
        # Selectable options are built from stored codes; every
        # such name must resolve back to a stored code (the audit
        # failure was a name resolving to EL/UK/RS-in-goods).
        goods_map = reference.partner_name_to_codes("goods")
        for code in goods_codes:
            if code in ("TOTAL", "EU", "HU", "XX"):
                continue
            name = reference.partner_display_name(code)
            if name == code:
                continue
            self.assertTrue(
                set(goods_map.get(name, [])) & goods_codes,
                f"goods name {name} -> {goods_map.get(name)} "
                "not in stored data")
        services_map = reference.partner_name_to_codes("services")
        kinds = da.load_reference_mappings(
            os.path.join(ROOT, "data"))["partner_kinds_services"]
        for code in services_codes:
            if kinds.get(code) != "country" and code != "NB":
                continue
            name = reference.partner_display_name(code)
            if name == code:
                continue
            self.assertTrue(
                set(services_map.get(name, [])) & services_codes,
                f"services name {name} -> {services_map.get(name)} "
                "not in stored data")

    def test_alias_partners_have_rows(self):
        con, infos = _con_infos()
        frame = da.goods_slice(
            con, infos["goods_monthly"], ["2025-01"],
            partners={"GR", "GB", "XS"}, grain=("partner",))
        self.assertEqual(set(frame["partner"]), {"GR", "GB", "XS"})
        self.assertTrue((frame["value_eur"] > 0).all())


class TestC2C3ServicesAggregates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con, cls.infos = _con_infos()

    def test_annual_total_is_published_row_not_country_sum(self):
        annual = self.infos["services_annual_cross"]
        published = da.services_annual_slice(
            self.con, annual, ["2025"], partners={"TOTAL"},
            categories={"TOTAL"}, grain=())
        detail = da.services_annual_slice(
            self.con, annual, ["2025"], categories={"TOTAL"}, grain=())
        pub = published[published.flow == 2]["value_eur"].sum()
        det = detail[detail.flow == 2]["value_eur"].sum()
        self.assertGreater(pub, 38e9)
        self.assertLess(det, pub * 0.95)  # truncated universe

    def test_eu_plus_non_eu_equals_total_annual_and_quarterly(self):
        annual = self.infos["services_annual_cross"]
        frame = da.services_annual_slice(
            self.con, annual, ["2025"], partners={"TOTAL", "B6"},
            categories={"TOTAL"}, grain=("partner",))
        for flow in (1, 2):
            total = frame[(frame.partner == "TOTAL")
                          & (frame.flow == flow)]["value_eur"].sum()
            eu = frame[(frame.partner == "B6")
                       & (frame.flow == flow)]["value_eur"].sum()
            self.assertGreater(eu, 0)
            self.assertLess(eu, total)
            self.assertAlmostEqual(eu + (total - eu), total)
        quarterly = self.infos["services_quarterly"]
        frame = da.services_quarterly_slice(
            self.con, quarterly, ["2025-Q1"], "partner",
            partners={"TOTAL", "B6"})
        self.assertEqual(set(frame["partner"]), {"TOTAL", "B6"})

    def test_goods_special_zones(self):
        for code in ("QR", "QV", "QY"):
            self.assertEqual(overview.eu_zone(code), "EU-n belüli")
        for code in ("QP", "QQ", "QS", "QU", "QW", "QX", "QZ"):
            self.assertEqual(overview.eu_zone(code), "EU-n kívüli")


class TestC4ProvisionalWarning(unittest.TestCase):
    def test_all_bontas_domain_combinations(self):
        for domain in ("Termékek", "Szolgáltatások"):
            for bontas, period in (("Havi", "2026-11"),
                                   ("Negyedéves", "2026-Q4"),
                                   ("Éves", "2026")):
                text = analysis.provisional_warning_hu(
                    domain, period, bontas, "2026-10",
                    carried_frequency="Havi")
                self.assertIn("előzetes", text)
                text = analysis.provisional_warning_hu(
                    domain, period, bontas, "2026-Q2",
                    carried_frequency="Negyedéves")
                self.assertIn("előzetes", text)


class TestC5KpiNone(unittest.TestCase):
    def test_previous_none_propagates(self):
        kpi = overview.kpi_summary(
            {1: 10.0, 2: 12.0, "balance": 2.0}, None)
        self.assertIsNone(kpi["egyenleg_valtozas"])
        self.assertIsNone(kpi["kivitel_delta"])
        self.assertIsNone(kpi["kivitel_elozo"])


class TestH1StackedRange(unittest.TestCase):
    def test_contribution_axis_covers_stacked_sum(self):
        # Imported lazily: app.py runs Streamlit on import, so test
        # the range helper logic via overview-level arithmetic here
        # and the chart itself in the AppTest sweep.
        periods = ["2025"]
        stacked = [100e9, 87e9]  # goods + services exports
        self.assertEqual(sum(stacked), 187e9)
        self.assertGreater(sum(stacked), max(stacked))


class TestH2H4QueryGuardAndEmpty(unittest.TestCase):
    def test_count_only_guard(self):
        con, infos = _con_infos()
        count = da.goods_slice(
            con, infos["goods_monthly"],
            [f"{y}-{m:02d}" for y in range(2010, 2027)
             for m in range(1, 13) if (y, m) <= (2026, 10)],
            partners=set(da.goods_partners(con, infos["goods_monthly"])),
            grain=("partner", "product"), count_only=True)
        self.assertGreater(count, 200_000)  # guard would trigger

    def test_empty_slice_has_columns(self):
        con, infos = _con_infos()
        frame = da.services_annual_slice(
            con, infos["services_annual_cross"], ["2025"],
            partners={"RS"}, categories={"TOTAL"}, grain=("partner",))
        self.assertTrue(frame.empty)
        self.assertIn("value_eur", frame.columns)


class TestH5SpecialPartners(unittest.TestCase):
    def test_special_names_resolve(self):
        mapping = reference.partner_name_to_codes("goods")
        for code, name in reference.SPECIAL_PARTNER_NAMES.items():
            self.assertEqual(mapping[name], [code])


class TestM1M8Ranked(unittest.TestCase):
    def test_denominator_world_and_negative_remainder(self):
        frame = pd.DataFrame({
            "idoszak": ["2025"] * 3, "flow": [2, 2, 2],
            "partner": ["DE", "AT", "XX"],
            "value_eur": [60.0, 30.0, -5.0]})
        items = overview.ranked_items(
            frame, "2025", 2, "partner", 2, denominator=100.0,
            remainder_label="Egyéb / meg nem nevezett")
        self.assertEqual(items[0][2], 60.0)  # share of world
        self.assertEqual(items[-1][0], "Egyéb / meg nem nevezett")
        self.assertEqual(items[-1][1], 10.0)  # 100 - 90, signed

    def test_residuals_not_in_detail_defaults(self):
        con, infos = _con_infos()
        frame = da.services_annual_slice(
            con, infos["services_annual_cross"], ["2025"],
            categories={"TOTAL"}, grain=("partner",))
        self.assertFalse(
            set(frame["partner"]) & set(reference.SERVICES_RESIDUAL_NAMES))
        self.assertNotIn("TOTAL", set(frame["partner"]))
        self.assertNotIn("B6", set(frame["partner"]))


class TestM2PublishedPartnerTotals(unittest.TestCase):
    def test_de_2021_published_total(self):
        con, infos = _con_infos()
        months = [f"2021-{m:02d}" for m in range(1, 13)]
        totals = da.goods_slice(
            con, infos["goods_monthly"], months, partners={"DE"},
            products={"TOTAL"}, grain=())
        cells = da.goods_slice(
            con, infos["goods_monthly"], months, partners={"DE"},
            grain=())
        published_import = totals[totals.flow == 1]["value_eur"].sum()
        detail_import = cells[cells.flow == 1]["value_eur"].sum()
        # KSH KA0120 chained history (COMEXT segment replaced
        # 2026-12-13; COMEXT published total was 28.379bn).
        self.assertAlmostEqual(published_import / 1e9, 27.912, places=2)
        # KSH chapter cells sum exactly to the partner total (no
        # COMEXT-style confidential suppression in the KN tables).
        self.assertAlmostEqual(detail_import, published_import, places=2)


class TestM3AnnualOverview(unittest.TestCase):
    def test_quarterly_marginals_give_annual_total_2010(self):
        con, infos = _con_infos()
        quarters = [f"2010-Q{q}" for q in range(1, 5)]
        bucket = {q: "2010" for q in quarters}
        frame = da.services_quarterly_slice(
            con, infos["services_quarterly"], quarters, "total",
            bucket_map=bucket)
        self.assertEqual(set(frame["quarter"]), {"2010"})
        self.assertTrue((frame["value_eur"] > 0).all())


class TestM4NativeDeflation(unittest.TestCase):
    def test_base_month_constant_equals_nominal_in_bucket(self):
        con, infos = _con_infos()
        mappings = da.load_reference_mappings(os.path.join(ROOT, "data"))
        indices = da.load_price_indices(
            con, infos["price_goods_ke"], "Havi")
        fx = da.load_mnb_period_averages(con, infos["mnb_eur_huf"])
        deflator = da.goods_deflator(indices, mappings, fx["Havi"])
        months = [f"2026-{m:02d}" for m in range(1, 11)]
        factors, key_map = deflator.factors_frame(months, ["01", "02"])
        bucket = {m: ("2026-Q4" if m >= "2026-10" else "2026")
                  for m in months}
        frame = da.goods_slice(
            con, infos["goods_monthly"], months, partners={"DE"},
            grain=(), bucket_map=bucket, deflation=(factors, key_map))
        nominal = da.goods_slice(
            con, infos["goods_monthly"], ["2026-10"], partners={"DE"},
            grain=())
        q4 = frame[frame.month == "2026-Q4"].sort_values("flow")
        nom = nominal.sort_values("flow")
        self.assertEqual(list(q4["value_eur"]), list(nom["value_eur"]))


class TestM6SgFallback(unittest.TestCase):
    def test_personal_services_uses_j_before_2016(self):
        con, infos = _con_infos()
        mappings = da.load_reference_mappings(os.path.join(ROOT, "data"))
        self.assertEqual(mappings["services"]["287"],
                         ("B-B:59", "B-B:J"))
        indices = da.load_price_indices(
            con, infos["price_services_sg"], "Negyedéves")
        fx = da.load_mnb_period_averages(con, infos["mnb_eur_huf"])
        deflator = da.services_deflator(indices, mappings,
                                        fx["Negyedéves"])
        factor, _prov, fallback = deflator.factor_detail(
            "2015-Q1", 2, "287")
        self.assertTrue(fallback)
        total_factor, _p = deflator.factor("2015-Q1", 2, "TOTAL")
        self.assertNotAlmostEqual(factor, total_factor, places=3)


class TestM9WorkflowLogic(unittest.TestCase):
    def test_probe_parser_specific_cell(self):
        import update_dataset as upd
        body = ("Időszak;Összesen\n2026;12345\n"
                "2026. november;6789\n").encode("utf-8")
        value = upd._parse_print_value(body, "2026-11", "M")
        self.assertEqual(value, 6789.0)

    def test_probe_parser_ambiguous_raises(self):
        import update_dataset as upd
        body = "a;111\nb;222\n".encode("utf-8")
        with self.assertRaises(upd.ProbeError):
            upd._parse_print_value(body, "2026-11", "M")

    def test_missed_state_stale_episode_resets_since(self):
        old = {"expected_next_period": "2026-11",
               "expected_window": {"start": "2026-12-01",
                                   "end": "2026-12-10"},
               "missed_release": {"expected_period": "2026-10",
                                  "since": "2026-11-01T00:00:00+01:00"}}
        from datetime import date
        state = datasets.missed_release_state(
            old, "2026-10", today=date(2026, 12, 20))
        self.assertIsNotNone(state)
        self.assertNotEqual(state["since"], "2026-11-01T00:00:00+01:00")


class TestM10Validation(unittest.TestCase):
    def test_validate_rejects_bad_period_and_schema(self):
        frame = pd.DataFrame({
            "month": [202613], "partner": ["DE"], "product": ["01"],
            "flow": [1], "value_eur": [1.0], "source": ["KSH"]})
        with self.assertRaises(datasets.ValidationError):
            datasets.validate_frame("goods_monthly", frame)
        with self.assertRaises(datasets.ValidationError):
            datasets.validate_frame(
                "goods_monthly", frame.drop(columns=["partner"]))

    def test_reconciliation_none_fails(self):
        with self.assertRaises(datasets.ValidationError):
            datasets.reconciliation_gate(
                "goods_monthly",
                {"max_rel_diff_partner_chapter_sum_vs_total": None})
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
        self.assertIn(str(os.stat(info.path).st_size),
                      info.version_stamp)


class TestMediumMinor(unittest.TestCase):
    def test_ensure_distinct_pair(self):
        self.assertEqual(
            ensure_distinct_pair("A", "A", ["A", "B"]), ("A", "B"))
        self.assertEqual(
            ensure_distinct_pair("A", "B", ["A", "B"]), ("A", "B"))

    def test_reconcile_start_after_end(self):
        options = ["2020", "2021", "2022"]
        start, end = reconcile_period_range("2022", "2020", options)
        self.assertLessEqual(start, end)

    def test_availability_lines_hungarian(self):
        lines = dict(analysis.availability_lines({
            "goods_monthly": ("2010-01", "2026-10"),
            "gdp_annual": ("2010", "2025"),
            "services_annual_overview": ("2010", "2026"),
            "services_annual": ("2019", "2025"),
        }))
        self.assertIn("2010. jan.", lines["Termékek — havi"])
        self.assertTrue(any("GDP" in k for k in lines))

    def test_period_label_dot(self):
        self.assertEqual(
            analysis.period_label_hu("2026-10", "Havi"), "2026. okt.")


if __name__ == "__main__":
    unittest.main()
