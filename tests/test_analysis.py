import unittest

import pandas as pd

from src.analysis import (
    exclude_special_partners,
    rank_color_map,
    period_distribution,
    period_group_totals,
    previous_year_flow_totals,
    selectable_aggregate_names,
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
        self.assertTrue(set(SPECIAL_PARTNER_CODES).issubset(
            AGGREGATES["Világ összesen"]))
        self.assertTrue(
            set(SPECIAL_PARTNER_CODES).issubset(
                AGGREGATES["Különleges partnerkódok"]
            )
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
        detailed_codes = set(HS2_NAMES) - {"TOTAL", "00"}  # 00 dropped: no KSH counterpart
        self.assertEqual(TAXONOMY_LEVELS, ("Áttekintő szint", "Részletes (KN2)"))
        self.assertEqual(len(product_categories("Áttekintő szint")), 26)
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
            ["Élő állatok, állati termékek"] * 2
            + ["Vasúti és közúti járművek"],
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


if __name__ == "__main__":
    unittest.main()
