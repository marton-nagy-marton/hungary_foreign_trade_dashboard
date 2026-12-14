"""Analysis logic: KPI/YoY like-for-like, ranking, colours, deflation helpers, overview helpers (synthetic inputs)."""

import ast
import os
import unittest

import pandas as pd
from conftest import *  # noqa: F401,F403  (ROOT, APP_SOURCE, run_app, ...)

from src import analysis, overview, reference
from src import data_access as da
from src.analysis import (
    VALUE_CONSTANT,
    VALUE_CURRENT,
    VALUE_GDP,
    VALUE_SHARE,
    allowed_frequencies,
    allowed_value_types,
    availability_lines,
    balance_price_phrase,
    constant_price_label,
    crosses_seam,
    deflate_value,
    exclude_special_partners,
    latest_common_period,
    like_for_like_previous,
    period_distribution,
    period_group_totals,
    previous_year_flow_totals,
    provisional_periods,
    provisional_warning_hu,
    rank_color_map,
    seam_category_position,
    selectable_aggregate_names,
    value_type_phrase,
)
from src.overview import (
    eu_zone,
    flow_totals,
    kpi_summary,
    prepare_overview_data,
    ranked_bar_colors,
    ranked_items,
    top_n_distribution,
)
from src.product_taxonomy import (
    KN2_PRODUCT_EXAMPLES,
    TAXONOMY_LEVELS,
    map_product_categories,
    product_categories,
    product_category_names,
    product_codes_for_categories,
    remap_product_categories,
)
from src.reference import (
    AGGREGATES,
    HS2_NAMES,
    SPECIAL_PARTNER_CODES,
)
from src.ui_state import ensure_distinct_pair


class AnalysisInputTests(unittest.TestCase):
    def test_every_detailed_category_has_product_examples(self):
        detailed_codes = set(product_category_names("Részletes (KN2)"))

        self.assertEqual(set(KN2_PRODUCT_EXAMPLES), detailed_codes)
        self.assertTrue(
            all(example.strip() for example in KN2_PRODUCT_EXAMPLES.values())
        )

    def test_yoy_totals_use_matching_months_outside_the_selected_range(self):
        source = pd.DataFrame(
            [
                ("2024-06", 2, 900.0),
                ("2024-07", 2, 100.0),
                ("2024-08", 2, 200.0),
                ("2024-09", 2, 300.0),
                ("2024-07", 1, 50.0),
                ("2025-07", 2, 500.0),
            ],
            columns=["month", "flow", "value_eur"],
        )

        self.assertEqual(
            previous_year_flow_totals(source, ["2025-07", "2025-08", "2025-09"]),
            {1: 50.0, 2: 600.0},
        )

    def test_yoy_totals_apply_row_mask_without_materializing_a_filtered_frame(self):
        source = pd.DataFrame(
            [
                ("2024-07", "DE", 2, 600.0),
                ("2024-07", "AT", 2, 400.0),
                ("2024-07", "DE", 1, 50.0),
                ("2024-07", "AT", 1, 25.0),
            ],
            columns=["month", "partner", "flow", "value_eur"],
        )

        self.assertEqual(
            previous_year_flow_totals(
                source,
                ["2025-07"],
                row_mask=source["partner"] == "DE",
            ),
            {1: 50.0, 2: 600.0},
        )

    def test_special_partners_are_excluded_without_mutating_source_data(self):
        source = pd.DataFrame(
            [
                ("DE", 100.0),
                ("QP", 25.0),
                ("QZ", 50.0),
            ],
            columns=["partner", "value_eur"],
        )

        result = exclude_special_partners(source)

        self.assertEqual(result["partner"].tolist(), ["DE"])
        self.assertEqual(result["value_eur"].sum(), 100.0)
        self.assertEqual(source["value_eur"].sum(), 175.0)

    def test_special_only_aggregate_is_not_selectable(self):
        names = selectable_aggregate_names()

        self.assertNotIn("Különleges partnerkódok", names)
        self.assertIn("Világ összesen", names)
        self.assertTrue(
            set(SPECIAL_PARTNER_CODES).issubset(AGGREGATES["Világ összesen"])
        )
        self.assertTrue(
            set(SPECIAL_PARTNER_CODES).issubset(AGGREGATES["Különleges partnerkódok"])
        )

    def test_latest_period_rankings_exclude_other_periods_and_calculate_shares(self):
        data = pd.DataFrame(
            [
                ("2024", 2, "A", 500.0),
                ("2025", 2, "A", 60.0),
                ("2025", 2, "B", 30.0),
                ("2025", 2, "C", 10.0),
                ("2025", 1, "A", 80.0),
            ],
            columns=["idoszak", "flow", "partner", "value_eur"],
        )
        data["product"] = "01"
        data.loc[len(data)] = ["2025", 2, "A", 999.0, "TOTAL"]

        self.assertEqual(
            period_group_totals(data, "2025", 2, "partner").to_dict(),
            {"A": 60.0, "B": 30.0, "C": 10.0},
        )
        self.assertEqual(
            period_distribution(data, "2025", 2, "partner", 2),
            [("A", 60.0, 60.0), ("B", 30.0, 30.0), ("Egyéb", 10.0, 10.0)],
        )

    def test_chart_colors_follow_ranked_viridis_palette_and_keep_other_grey(self):
        self.assertEqual(
            rank_color_map(
                ["first", "second", "Egyéb"],
                ["purple", "blue", "teal"],
            ),
            {"first": "purple", "second": "blue", "Egyéb": "#9E9E9E"},
        )

    def test_taxonomy_levels_cover_all_detailed_kn2_codes(self):
        detailed_codes = set(HS2_NAMES) - {
            "TOTAL",
            "00",
        }  # 00 dropped: no KSH counterpart
        self.assertEqual(TAXONOMY_LEVELS, ("Áttekintő szint", "Részletes (KN2)"))
        cats = product_categories("Áttekintő szint")
        self.assertEqual(len(cats), len(set(cats)))
        self.assertEqual(
            product_categories("Részletes (KN2)")[:2],
            [HS2_NAMES["01"], HS2_NAMES["02"]],
        )
        with self.assertRaisesRegex(ValueError, "Felső szint"):
            product_categories("Felső szint")
        for level in TAXONOMY_LEVELS:
            names = product_category_names(level)
            self.assertEqual(set(names), detailed_codes)
            self.assertEqual(
                product_codes_for_categories(level, product_categories(level)),
                detailed_codes,
            )

        rows = pd.DataFrame({"product": ["01", "02", "87"]})
        mapped = map_product_categories(rows, "Áttekintő szint")
        self.assertEqual(
            mapped["termekkategoria"].tolist(),
            ["Élő állatok, állati termékek"] * 2 + ["Vasúti és közúti járművek"],
        )

    def test_remapping_categories_preserves_the_underlying_kn2_selection(self):
        overview_selection = ["Vasúti és közúti járművek"]
        detailed_selection = remap_product_categories(
            overview_selection,
            "Áttekintő szint",
            "Részletes (KN2)",
        )

        self.assertEqual(
            detailed_selection,
            [HS2_NAMES[code] for code in ("86", "87")],
        )
        self.assertEqual(
            remap_product_categories(
                detailed_selection,
                "Részletes (HS2)",
                "Áttekintő szint",
            ),
            overview_selection,
        )

    def test_remapping_multiple_categories_keeps_taxonomy_order(self):
        detailed_selection = remap_product_categories(
            [
                "Vasúti és közúti járművek",
                "Mechanikus és elektromos gépek, berendezések",
            ],
            "Áttekintő szint",
            "Részletes (KN2)",
        )

        self.assertEqual(
            detailed_selection,
            [HS2_NAMES[code] for code in ("84", "85", "86", "87")],
        )


class TestC5KpiNone(unittest.TestCase):
    def test_previous_none_propagates(self):
        kpi = overview.kpi_summary({1: 10.0, 2: 12.0, "balance": 2.0}, None)
        self.assertIsNone(kpi["egyenleg_valtozas"])
        self.assertIsNone(kpi["kivitel_delta"])
        self.assertIsNone(kpi["kivitel_elozo"])


class TestH5SpecialPartners(unittest.TestCase):
    def test_special_names_resolve(self):
        mapping = reference.partner_name_to_codes("goods")
        for code, name in reference.SPECIAL_PARTNER_NAMES.items():
            self.assertEqual(mapping[name], [code])


class TestM1M8Ranked(unittest.TestCase):
    def test_denominator_world_and_negative_remainder(self):
        frame = pd.DataFrame(
            {
                "idoszak": ["2025"] * 3,
                "flow": [2, 2, 2],
                "partner": ["DE", "AT", "XX"],
                "value_eur": [60.0, 30.0, -5.0],
            }
        )
        items = overview.ranked_items(
            frame,
            "2025",
            2,
            "partner",
            2,
            denominator=100.0,
            remainder_label="Egyéb / meg nem nevezett",
        )
        self.assertEqual(items[0][2], 60.0)  # share of world
        self.assertEqual(items[-1][0], "Egyéb / meg nem nevezett")
        self.assertEqual(items[-1][1], 10.0)  # 100 - 90, signed

    def test_residuals_not_in_detail_defaults(self):
        con, infos = _con_infos()
        frame = da.services_annual_slice(
            con,
            infos["services_annual_cross"],
            ["2025"],
            categories={"TOTAL"},
            grain=("partner",),
        )
        self.assertFalse(set(frame["partner"]) & set(reference.SERVICES_RESIDUAL_NAMES))
        self.assertNotIn("TOTAL", set(frame["partner"]))
        self.assertNotIn("B6", set(frame["partner"]))


class TestM4NativeDeflation(unittest.TestCase):
    def test_base_month_constant_equals_nominal_in_bucket(self):
        con, infos = _con_infos()
        mappings = da.load_reference_mappings(os.path.join(ROOT, "data"))
        indices = da.load_price_indices(con, infos["price_goods_ke"], "Havi")
        fx = da.load_mnb_period_averages(con, infos["mnb_eur_huf"])
        deflator = da.goods_deflator(indices, mappings, fx["Havi"])
        # Base month derives from the deflator (KE frontier): the
        # next price-index update must not break this test.
        base = deflator.base_period
        year, month = base[:4], int(base[5:7])
        months = [f"{year}-{m:02d}" for m in range(1, month + 1)]
        factors, key_map = deflator.factors_frame(months, ["01", "02"])
        bucket = {m: ("BASE" if m == base else year) for m in months}
        frame = da.goods_slice(
            con,
            infos["goods_monthly"],
            months,
            partners={"DE"},
            grain=(),
            bucket_map=bucket,
            deflation=(factors, key_map),
        )
        nominal = da.goods_slice(
            con, infos["goods_monthly"], [base], partners={"DE"}, grain=()
        )
        q4 = frame[frame.month == "BASE"].sort_values("flow")
        nom = nominal.sort_values("flow")
        self.assertEqual(list(q4["value_eur"]), list(nom["value_eur"]))


class TestM6SgFallback(unittest.TestCase):
    def test_personal_services_uses_j_before_2016(self):
        con, infos = _con_infos()
        mappings = da.load_reference_mappings(os.path.join(ROOT, "data"))
        self.assertEqual(mappings["services"]["287"], ("B-B:59", "B-B:J"))
        indices = da.load_price_indices(con, infos["price_services_sg"], "Negyedéves")
        fx = da.load_mnb_period_averages(con, infos["mnb_eur_huf"])
        deflator = da.services_deflator(indices, mappings, fx["Negyedéves"])
        factor, _prov, fallback = deflator.factor_detail("2015-Q1", 2, "287")
        self.assertTrue(fallback)
        total_factor, _p = deflator.factor("2015-Q1", 2, "TOTAL")
        self.assertNotAlmostEqual(factor, total_factor, places=3)


class TestMediumMinor(unittest.TestCase):
    def test_ensure_distinct_pair(self):
        self.assertEqual(ensure_distinct_pair("A", "A", ["A", "B"]), ("A", "B"))
        self.assertEqual(ensure_distinct_pair("A", "B", ["A", "B"]), ("A", "B"))

    def test_availability_lines_hungarian(self):
        lines = dict(
            analysis.availability_lines(
                {
                    "goods_monthly": ("2010-01", "2026-10"),
                    "gdp_annual": ("2010", "2025"),
                    "services_annual_overview": ("2010", "2026"),
                    "services_annual": ("2019", "2025"),
                }
            )
        )
        self.assertIn("2010. jan.", lines["Termékek — havi"])
        self.assertTrue(any("GDP" in k for k in lines))

    def test_period_label_dot(self):
        self.assertEqual(analysis.period_label_hu("2026-10", "Havi"), "2026. okt.")


class TestLikeForLikeWindows(unittest.TestCase):
    GOODS_MONTHS = [
        f"{y}-{m:02d}"
        for y in range(2010, 2027)
        for m in range(1, 13)
        if (y, m) <= (2026, 10)
    ]
    SERVICES_QUARTERS = [
        f"{y}-Q{q}"
        for y in range(2010, 2027)
        for q in range(1, 5)
        if (y, q) <= (2026, 3)
    ]

    def test_goods_monthly(self):
        info = like_for_like_previous("2026-10", "Havi", self.GOODS_MONTHS, "Havi")
        self.assertTrue(info["complete"])
        self.assertEqual(info["observed_subperiods"], ["2026-10"])
        self.assertEqual(info["previous_subperiods"], ["2025-10"])

    def test_goods_quarterly_incomplete(self):
        info = like_for_like_previous(
            "2026-Q4", "Negyedéves", self.GOODS_MONTHS, "Havi"
        )
        self.assertFalse(info["complete"])
        self.assertEqual(info["observed_subperiods"], ["2026-10"])
        # October only from the previous year, not the full Q4.
        self.assertEqual(info["previous_subperiods"], ["2025-10"])

    def test_goods_annual_incomplete(self):
        info = like_for_like_previous("2026", "Éves", self.GOODS_MONTHS, "Havi")
        self.assertFalse(info["complete"])
        self.assertEqual(len(info["observed_subperiods"]), 10)
        self.assertEqual(
            info["previous_subperiods"], [f"2025-{m:02d}" for m in range(1, 11)]
        )

    def test_goods_annual_complete(self):
        info = like_for_like_previous("2025", "Éves", self.GOODS_MONTHS, "Havi")
        self.assertTrue(info["complete"])
        self.assertEqual(len(info["previous_subperiods"]), 12)

    def test_services_quarterly(self):
        info = like_for_like_previous(
            "2026-Q3", "Negyedéves", self.SERVICES_QUARTERS, "Negyedéves"
        )
        self.assertTrue(info["complete"])
        self.assertEqual(info["previous_subperiods"], ["2025-Q3"])

    def test_services_annual_incomplete(self):
        # Annual 2026 with Q1-Q3 observed: previous window is
        # Q1-Q3 of 2025, never the full previous year.
        info = like_for_like_previous(
            "2026", "Éves", self.SERVICES_QUARTERS, "Negyedéves"
        )
        self.assertFalse(info["complete"])
        self.assertEqual(info["observed_subperiods"], ["2026-Q1", "2026-Q2", "2026-Q3"])
        self.assertEqual(info["previous_subperiods"], ["2025-Q1", "2025-Q2", "2025-Q3"])

    def test_services_annual_complete(self):
        info = like_for_like_previous(
            "2025", "Éves", self.SERVICES_QUARTERS, "Negyedéves"
        )
        self.assertTrue(info["complete"])
        self.assertEqual(len(info["previous_subperiods"]), 4)

    def test_egyutt_pools_each_domains_own_window(self):
        # Együtt annual 2026 (hypothetical incomplete): goods
        # Jan-Oct + services Q1-Q3, previous year likewise.  The
        # pooled delta must use exactly those windows.
        goods = like_for_like_previous("2026", "Éves", self.GOODS_MONTHS, "Havi")
        services = like_for_like_previous(
            "2026", "Éves", self.SERVICES_QUARTERS, "Negyedéves"
        )
        self.assertEqual(len(goods["previous_subperiods"]), 10)
        self.assertEqual(len(services["previous_subperiods"]), 3)
        # Synthetic values: 10 per goods month, 30 per services
        # quarter, both years identical -> delta must be 0, whereas
        # a full-previous-year comparison would show a fall.
        current = {1: 0.0, 2: 10 * 10 + 3 * 30, "balance": 190.0}
        previous = {
            1: 0.0,
            2: len(goods["previous_subperiods"]) * 10
            + len(services["previous_subperiods"]) * 30,
            "balance": 190.0,
        }
        self.assertEqual(kpi_summary(current, previous)["kivitel_delta"], 0.0)

    def test_previous_window_unavailable_at_data_start(self):
        info = like_for_like_previous("2010", "Éves", self.GOODS_MONTHS, "Havi")
        self.assertEqual(info["previous_subperiods"], [])


class TestSeamPosition(unittest.TestCase):
    def test_annual_position_is_category_index_not_year_label(self):
        periods = [str(y) for y in range(2010, 2027)]
        # Boundary before the 2022 category (index 12), as a number.
        self.assertEqual(seam_category_position(periods, "Éves"), 11.5)

    def test_quarterly_and_monthly_positions(self):
        quarters = [f"{y}-Q{q}" for y in (2021, 2022) for q in range(1, 5)]
        self.assertEqual(seam_category_position(quarters, "Negyedéves"), 3.5)
        months = ["2021-11", "2021-12", "2022-01", "2022-02"]
        self.assertEqual(seam_category_position(months, "Havi"), 1.5)

    def test_no_seam_when_start_at_or_after_2022(self):
        self.assertIsNone(seam_category_position(["2022", "2023"], "Éves"))
        self.assertIsNone(seam_category_position(["2022-Q1", "2022-Q2"], "Negyedéves"))
        self.assertIsNone(seam_category_position(["2020", "2021"], "Éves"))


class TestEgyebColours(unittest.TestCase):
    def test_ranked_bar_colors_by_identity_not_substring(self):
        items = [
            ("Egyéb üzleti szolgáltatások", 10.0, 10.0),
            ("Egyéb termékek", 5.0, 5.0),
            ("Turizmus", 20.0, 20.0),
            ("Egyéb", 3.0, 3.0),
        ]
        colors = ranked_bar_colors(items, "#440154", "Egyéb", GREY)
        self.assertEqual(colors, ["#440154", "#440154", "#440154", GREY])

    def test_pooled_domain_colour_wins_and_remainder_stays_grey(self):
        items = [
            ("Szolgáltatás: Egyéb üzleti szolgáltatások", 10.0, 10.0, "#21918C"),
            ("Termék: Egyéb termékek", 5.0, 5.0, "#440154"),
            ("Egyéb", 3.0, 3.0, None),
        ]
        self.assertEqual(
            ranked_bar_colors(items, "#440154", "Egyéb", GREY),
            ["#21918C", "#440154", GREY],
        )

    def test_rank_color_map_keeps_real_egyeb_categories_coloured(self):
        colors = rank_color_map(
            ["Egyéb üzleti szolgáltatások", "Egyéb termékek", "Egyéb"],
            ["purple", "blue", "teal"],
        )
        self.assertEqual(colors["Egyéb üzleti szolgáltatások"], "purple")
        self.assertEqual(colors["Egyéb termékek"], "blue")
        self.assertEqual(colors["Egyéb"], GREY)


def test_value_phrases_name_denominator_and_base():
    assert value_type_phrase(VALUE_GDP) == "a GDP százalékában"
    assert (
        value_type_phrase(VALUE_SHARE, domain="Termékek", flow=2)
        == "a teljes termékkivitel százalékában"
    )
    assert (
        value_type_phrase(VALUE_SHARE, domain="Szolgáltatások", flow=1)
        == "a teljes szolgáltatásbehozatal százalékában"
    )
    assert (
        value_type_phrase(VALUE_CONSTANT, base_label="2030 Q1")
        == "változatlan árakon (2030 Q1)"
    )
    # Egyenleg: EUR-only, folyó áron in % modes, base prices otherwise.
    assert balance_price_phrase(VALUE_GDP) == "folyó áron"
    assert (
        balance_price_phrase(VALUE_CONSTANT, base_label="2030 Q1")
        == "változatlan árakon (2030 Q1)"
    )


def test_comparison_panels_have_independent_colours_and_scales():
    # No shared-scale/colour forcing remains anywhere in the app.
    assert "közös skála" not in APP
    assert "_comparison_range" not in APP
    assert "_comparison_colors" not in APP
    tree = ast.parse(APP)
    panel = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "comparison_panel"
    )
    calls = [
        node
        for node in ast.walk(panel)
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", "") == "halmozott_diagram"
    ]
    assert calls
    for call in calls:
        keywords = {kw.arg for kw in call.keywords}
        assert "x_range" not in keywords
        assert "color_map" not in keywords
    # Same category, different own ranking -> different colour.
    palette = ["#440154", "#21918C", "#FDE725"]
    left = rank_color_map(["A", "B", "C"], palette)  # A largest
    right = rank_color_map(["C", "B", "A"], palette)  # C largest
    assert left["A"] != right["A"]
    assert left["A"] == right["C"]


class TestRemainderGrey(unittest.TestCase):
    def test_remainder_labels_grey_real_egyeb_not(self):
        from src.analysis import rank_color_map
        from src.overview import ranked_bar_colors

        items = [
            ("Egyéb üzleti szolgáltatások", 10, 5),
            ("Egyéb / meg nem nevezett", 8, 4),
            ("Egyéb", 6, 3),
        ]
        colors = ranked_bar_colors(
            items, "#440154", ("Egyéb", "Egyéb / meg nem nevezett"), "#9E9E9E"
        )
        self.assertEqual(colors, ["#440154", "#9E9E9E", "#9E9E9E"])
        color_map = rank_color_map(
            [item[0] for item in items],
            ["#440154", "#35B779"],
            ("Egyéb", "Egyéb / meg nem nevezett"),
        )
        self.assertNotEqual(color_map["Egyéb üzleti szolgáltatások"], "#9E9E9E")
        self.assertEqual(color_map["Egyéb / meg nem nevezett"], "#9E9E9E")


class AnalysisRuleTests(unittest.TestCase):
    def test_control_matrix(self):
        self.assertEqual(
            allowed_frequencies("Termékek", "Földrajzi bontás"),
            ("Havi", "Negyedéves", "Éves"),
        )
        self.assertEqual(
            allowed_frequencies("Szolgáltatások", "Földrajzi bontás"), ("Éves",)
        )
        self.assertEqual(
            allowed_frequencies("Szolgáltatások", "Áttekintés"), ("Negyedéves", "Éves")
        )
        self.assertEqual(allowed_frequencies("Együtt", "Összehasonlítás"), ("Éves",))

    def test_value_types_gdp_quarterly_yearly_only(self):
        self.assertNotIn(VALUE_GDP, allowed_value_types("Havi"))
        self.assertIn(VALUE_GDP, allowed_value_types("Negyedéves"))
        self.assertIn(VALUE_GDP, allowed_value_types("Éves"))
        self.assertNotIn(
            VALUE_CONSTANT, allowed_value_types("Éves", has_deflator=False)
        )
        self.assertEqual(
            allowed_value_types("Havi", has_deflator=False, has_gdp=False),
            [VALUE_CURRENT, VALUE_SHARE],
        )

    def test_constant_price_label_is_dynamic_todays_prices(self):
        self.assertEqual(constant_price_label("2026-10", "Havi"), "2026-10")
        self.assertEqual(constant_price_label("2026-01", "Havi"), "2026-01")
        self.assertEqual(constant_price_label("2026-Q3", "Negyedéves"), "2026 Q3")

    def test_deflate_value_fx_adjusted_base_is_identity(self):
        # At the base period constant == current.
        self.assertAlmostEqual(deflate_value(100.0, 120.0, 120.0, 400.0, 400.0), 100.0)
        # HUF index doubled, HUF weakened 300->400: EUR constant value
        # = 100 * (300/400) / (60/120) = 150.
        self.assertAlmostEqual(deflate_value(100.0, 60.0, 120.0, 300.0, 400.0), 150.0)

    def test_common_period_and_provisional_and_seam(self):
        self.assertEqual(
            latest_common_period(
                ["2026-Q2", "2026-Q3", "2026-Q4"], ["2026-Q2", "2026-Q3"]
            ),
            "2026-Q3",
        )
        self.assertEqual(
            provisional_periods(["2026-Q2", "2026-Q3"], ["2026-Q1", "2026-Q2"]),
            ["2026-Q3"],
        )
        self.assertTrue(crosses_seam("2022-06", "Havi"))
        self.assertFalse(crosses_seam("2023-06", "Havi"))
        warning = provisional_warning_hu(
            "Szolgáltatások", "2026-Q3", "Negyedéves", "2026-Q2"
        )
        self.assertIn("előzetes", warning)
        self.assertIn("2026. II. negyedév", warning)

    def test_availability_lines_skip_missing_and_flag_provisional(self):
        lines = availability_lines(
            {
                "goods_monthly": ("2010-01", "2026-10"),
                "services_annual": ("2019", "2025"),
                "constant_services": ("2008-Q1", ("2026-Q3", True)),
                "gdp_quarterly": None,
            }
        )
        labels = [label for label, _ in lines]
        self.assertEqual(labels[0], "Termékek — havi")
        self.assertIn(
            "Szolgáltatások — éves bontás (ország és kategória szerint)", labels
        )
        self.assertNotIn("GDP %-ában — negyedéves", labels)
        self.assertTrue(lines[-1][1].endswith("(előzetes)"))


class OverviewHelperTests(unittest.TestCase):
    def test_eu_zone_services_alias(self):
        self.assertEqual(eu_zone("DE"), "EU-n belüli")
        self.assertEqual(eu_zone("RS", domain="services"), "EU-n kívüli")
        self.assertIsNone(eu_zone("ZZ"))

    def test_flow_totals_rankings_kpi(self):
        frame = pd.DataFrame(
            [
                ("2026-Q3", 2, "DE", 60.0),
                ("2026-Q3", 2, "AT", 40.0),
                ("2026-Q3", 1, "DE", 30.0),
            ],
            columns=["idoszak", "flow", "partner", "value_eur"],
        )
        totals = flow_totals(frame, ["2026-Q3"])
        self.assertEqual(totals["2026-Q3"]["balance"], 70.0)
        items = ranked_items(frame, "2026-Q3", 2, "partner", 1, {"DE": "Németország"})
        self.assertEqual(items[0], ("Németország", 60.0, 60.0))
        self.assertEqual(items[1][0], "Egyéb")
        kpi = kpi_summary(totals["2026-Q3"], {1: 20.0, 2: 50.0, "balance": 30.0})
        self.assertAlmostEqual(kpi["kivitel_delta"], 100.0)
        self.assertEqual(kpi["egyenleg_valtozas"], 40.0)


class OverviewTests(unittest.TestCase):
    def test_prepare_overview_data_excludes_total_and_uses_current_eu_aggregates(self):
        rows = [
            ("2013-06", "HR", "01"),
            ("2013-07", "HR", "01"),
            ("2020-01", "GB", "01"),
            ("2020-02", "GB", "01"),
            ("2012-12", "BL", "01"),
            ("2013-01", "BL", "01"),
            ("2013-12", "YT", "01"),
            ("2014-01", "YT", "01"),
            ("2025-01", "QR", "01"),
            ("2025-01", "QW", "01"),
            ("2025-01", "DE", "TOTAL"),
        ]
        df = pd.DataFrame(rows, columns=["month", "partner", "product"])

        result = prepare_overview_data(df, lambda month: month[:4])
        zones = dict(zip(result["partner"] + result["month"], result["eu_zone"]))

        self.assertNotIn("DE", result["partner"].tolist())
        self.assertEqual(zones["HR2013-06"], "EU-n belüli")
        self.assertEqual(zones["HR2013-07"], "EU-n belüli")
        self.assertEqual(zones["GB2020-01"], "EU-n kívüli")
        self.assertEqual(zones["GB2020-02"], "EU-n kívüli")
        self.assertEqual(zones["BL2012-12"], "EU-n kívüli")
        self.assertEqual(zones["BL2013-01"], "EU-n kívüli")
        self.assertEqual(zones["YT2013-12"], "EU-n kívüli")
        self.assertEqual(zones["YT2014-01"], "EU-n kívüli")
        self.assertEqual(
            zones["QR2025-01"], "EU-n belüli"
        )  # QR = intra-EU stores (audit C3)
        self.assertEqual(zones["QW2025-01"], "EU-n kívüli")
        self.assertTrue(
            set(df["partner"]).issubset(
                set(AGGREGATES["Európai Unió"])
                | set(AGGREGATES["EU-n kívüli országok"])
            )
        )

    def test_prepare_overview_data_reports_partner_codes_missing_from_aggregates(self):
        df = pd.DataFrame(
            [("2025-01", "ZZ", "01")],
            columns=["month", "partner", "product"],
        )

        with self.assertRaisesRegex(ValueError, "ZZ"):
            prepare_overview_data(df, lambda month: month[:4])

    def test_prepare_overview_data_applies_period_mask_before_copying_rows(self):
        df = pd.DataFrame(
            [
                ("2024-12", "DE", "01", 2, 10.0),
                ("2025-01", "DE", "01", 2, 20.0),
            ],
            columns=["month", "partner", "product", "flow", "value_eur"],
        )

        result = prepare_overview_data(
            df,
            lambda month: month[:4],
            row_mask=df["month"] == "2025-01",
        )

        self.assertEqual(result["month"].tolist(), ["2025-01"])
        self.assertEqual(result["value_eur"].tolist(), [20.0])

    def test_top_n_distribution_includes_remainder_and_excluded_trade(self):
        values = pd.Series(
            {"A": 50, "B": 30, "C": 10, "D": 5},
            dtype="float64",
        )

        self.assertEqual(
            top_n_distribution(values, n=2, additional_other=5),
            [("A", 50.0), ("B", 30.0), ("Egyéb", 20.0)],
        )
