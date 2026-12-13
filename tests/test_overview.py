import unittest

import pandas as pd

from src.reference import AGGREGATES
from src.overview import prepare_overview_data, top_n_distribution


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
        self.assertEqual(zones["QR2025-01"], "EU-n belüli")  # QR = intra-EU stores (audit C3)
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


if __name__ == "__main__":
    unittest.main()
