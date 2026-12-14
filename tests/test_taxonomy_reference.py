"""Taxonomies and reference mappings: product/service categories, EU membership, partner transforms."""

import os
import unittest

import fetchers
import pandas as pd
from conftest import *  # noqa: F401,F403  (ROOT, APP_SOURCE, run_app, ...)

from src import data_access as da
from src.product_taxonomy import (
    TAXONOMY_LEVELS,
    product_categories,
    product_category_names,
    product_codes_for_categories,
)
from src.reference import (  # noqa: E402
    AGGREGATES,
    COUNTRY_NAMES,
    EU_MEMBERS_HU_NELKUL,
    KN2_NAMES,
    SERVICES_PUBLISHED_AGGREGATES,
)
from src.service_taxonomy import (  # noqa: E402
    SERVICE_CATEGORY_EXAMPLES,
    SERVICE_CATEGORY_NAMES_BY_CODE,
    SERVICE_PARTITION_CODES,
    expand_legacy_service_label,
    map_service_categories,
    normalize_service_selection,
    service_categories,
    service_category_names,
    service_codes_for_categories,
)


class TaxonomyTests(unittest.TestCase):
    def test_kn2_taxonomy_drops_confidential_00(self):
        self.assertEqual(TAXONOMY_LEVELS, ("Áttekintő szint", "Részletes (KN2)"))
        self.assertNotIn("00", KN2_NAMES)
        detailed = product_category_names("Részletes (KN2)")
        self.assertNotIn("00", detailed)
        self.assertEqual(len(product_categories("Áttekintő szint")), 26)
        overview = product_category_names("Áttekintő szint")
        self.assertEqual(set(overview), set(detailed))
        self.assertEqual(overview["97"], "Művészeti és egyéb termékadatok")
        # Legacy level name still accepted.
        self.assertEqual(product_category_names("Részletes (HS2)"), detailed)
        self.assertEqual(
            product_codes_for_categories(
                "Áttekintő szint", ["Vasúti és közúti járművek"]
            ),
            {"86", "87"},
        )


class ReferenceMappingTests(unittest.TestCase):
    def test_real_reference_csvs_if_present(self):
        mappings = da.load_reference_mappings("data")
        if not mappings["goods"]:
            self.skipTest("data/reference not present yet")
        self.assertEqual(mappings["goods"].get("27"), "33")
        self.assertTrue(mappings["ebops_partition"])
        self.assertTrue(mappings["ebops_names"])
        self.assertTrue(mappings["partner_names"])
        # Services mapping values carry SG scope, e.g. "B-B:H".
        self.assertTrue(
            any(
                ":" in v[0]
                for v in mappings["services"].values()
                if isinstance(v, tuple)
            )
        )
        # Residual "(nem részletezett)" partner buckets are detail,
        # not overlapping aggregates.
        kinds = mappings["partner_kinds"]
        self.assertEqual(kinds.get("99"), "residual")
        self.assertEqual(kinds.get("Z2"), "residual")
        self.assertEqual(kinds.get("E1"), "aggregate")
        self.assertEqual(kinds.get("TOTAL"), "total")

    def test_deflator_scoped_groups(self):
        indices = pd.DataFrame(
            [
                ("2026-Q2", None, "B-B:TOTAL", 110.0),
                ("2026-Q2", None, "B-B:62", 120.0),
                ("2026-Q1", None, "B-B:TOTAL", 100.0),
                ("2026-Q1", None, "B-B:62", 100.0),
            ],
            columns=["period", "flow", "group", "level"],
        )
        deflator = da.Deflator(indices, {"SIB": "62"}, {})
        factor, provisional = deflator.factor("2026-Q1", 2, "SIB")
        self.assertAlmostEqual(factor, 1.2)
        self.assertFalse(provisional)
        factor, provisional = deflator.factor("2026-Q3", 2, "SIB")
        self.assertTrue(provisional)


def test_geo_aggregate_membership():
    eu = AGGREGATES["Európai Unió"]
    assert set(EU_MEMBERS_HU_NELKUL) <= set(eu)
    assert "HR" in eu and "GB" not in eu and "HU" not in eu
    assert len(EU_MEMBERS_HU_NELKUL) == len(set(EU_MEMBERS_HU_NELKUL))
    assert all(COUNTRY_NAMES[code] for code in EU_MEMBERS_HU_NELKUL)
    non_eu = AGGREGATES["EU-n kívüli országok"]
    assert "GB" in non_eu and "HR" not in non_eu
    assert not set(eu) & set(non_eu)


def test_only_thirteen_detailed_categories():
    labels = service_categories()
    assert len(labels) == 13
    assert len(labels) == len(set(labels))
    assert labels == [
        SERVICE_CATEGORY_NAMES_BY_CODE[code] for code in SERVICE_PARTITION_CODES
    ]
    assert set(service_category_names()) == set(SERVICE_PARTITION_CODES)
    # No overview-level labels survive as categories.
    for legacy in (
        "Gyártáshoz kapcsolódó szolgáltatások",
        "Szellemi tulajdon használatának díjai",
        "Távközlési, számítástechnikai és információs szolgáltatások",
        "Kormányzati szolgáltatások",
    ):
        assert legacy not in labels


def test_partition_coverage():
    reference = pd.read_csv(
        os.path.join(REPO_ROOT, "data", "reference", "ebops_categories.csv"),
        dtype={"code": str},
    )
    partition_codes = set(reference.loc[reference["partition"] == 1, "code"])
    assert set(SERVICE_PARTITION_CODES) == partition_codes
    # (count literal asserted once in test_only_thirteen_*)
    assert set(SERVICE_CATEGORY_NAMES_BY_CODE) == partition_codes
    # Selecting every label expands back to the full partition.
    assert service_codes_for_categories(service_categories()) == partition_codes


def test_detailed_labels_are_cleaned_reference_names():
    assert SERVICE_CATEGORY_NAMES_BY_CODE["236"] == "Turizmus"
    assert all(
        "(aggregátum)" not in label for label in SERVICE_CATEGORY_NAMES_BY_CODE.values()
    )


def test_legacy_overview_labels_expand_to_detailed_constituents():
    # Stored selections from the removed overview level keep exactly
    # the partition codes they covered.
    assert expand_legacy_service_label("Gyártáshoz kapcsolódó szolgáltatások") == [
        "Javítási és karbantartási szolgáltatások",
        "Bérmunka szolgáltatási díj",
    ]
    assert expand_legacy_service_label(
        "Távközlési, számítástechnikai és információs szolgáltatások"
    ) == [
        "Távközlési szolgáltatások",
        "Számítástechnikai és információs szolgáltatások",
    ]
    assert expand_legacy_service_label("Szellemi tulajdon használatának díjai") == [
        "Szellemi tulajdon használatáért kapott/fizetett díjak"
    ]
    assert expand_legacy_service_label("Kormányzati szolgáltatások") == [
        "Máshova nem sorolt kormányzati szolgáltatások"
    ]
    # Detailed labels (including former singleton overview labels)
    # expand to themselves; unknown labels to nothing.
    assert expand_legacy_service_label("Turizmus") == ["Turizmus"]
    assert expand_legacy_service_label("Egyéb üzleti szolgáltatások") == [
        "Egyéb üzleti szolgáltatások"
    ]
    assert expand_legacy_service_label("Nincs ilyen") == []


def test_normalize_service_selection_preserves_codes():
    legacy_all = [
        "Gyártáshoz kapcsolódó szolgáltatások",
        "Szállítás",
        "Turizmus",
        "Építési-szerelési szolgáltatások",
        "Biztosítási szolgáltatások",
        "Pénzügyi szolgáltatások",
        "Szellemi tulajdon használatának díjai",
        "Távközlési, számítástechnikai és információs szolgáltatások",
        "Egyéb üzleti szolgáltatások",
        "Személyes, kulturális és szórakoztatási szolgáltatások",
        "Kormányzati szolgáltatások",
    ]
    assert normalize_service_selection(legacy_all) == service_categories()
    assert service_codes_for_categories(legacy_all) == set(SERVICE_PARTITION_CODES)
    # Mixed detailed + legacy, de-duplicated in taxonomy order.
    assert normalize_service_selection(
        [
            "Turizmus",
            "Gyártáshoz kapcsolódó szolgáltatások",
            "Bérmunka szolgáltatási díj",
            "Nincs ilyen",
        ]
    ) == [
        "Javítási és karbantartási szolgáltatások",
        "Bérmunka szolgáltatási díj",
        "Turizmus",
    ]
    # A detailed selection is untouched; an empty one stays empty.
    assert normalize_service_selection(["Turizmus", "Szállítás"]) == [
        "Szállítás",
        "Turizmus",
    ]
    assert normalize_service_selection([]) == []
    # Single-label form (comparison pick): pooled legacy label maps
    # to its first constituent, detailed label to itself.
    assert (
        normalize_service_selection("Gyártáshoz kapcsolódó szolgáltatások")
        == "Javítási és karbantartási szolgáltatások"
    )
    assert normalize_service_selection("Turizmus") == "Turizmus"
    # Bare string expands to codes too.
    assert service_codes_for_categories("Gyártáshoz kapcsolódó szolgáltatások") == {
        "001",
        "004",
    }


def test_examples_cover_all_labels():
    assert set(SERVICE_CATEGORY_EXAMPLES) == set(service_categories())
    for label, examples in SERVICE_CATEGORY_EXAMPLES.items():
        assert examples.strip(), label
        assert ";" in examples, label


def test_map_service_categories_adds_display_column():
    rows = pd.DataFrame({"category": ["001", "247", "236", "TOTAL"]})
    mapped = map_service_categories(rows)
    assert mapped["szolgaltataskategoria"].tolist()[:3] == [
        "Javítási és karbantartási szolgáltatások",
        "Távközlési szolgáltatások",
        "Turizmus",
    ]
    assert pd.isna(mapped["szolgaltataskategoria"].iloc[3])
    assert "szolgaltataskategoria" not in rows


def test_eu27_membership_fixed():
    assert "HR" in EU_MEMBERS_HU_NELKUL
    assert "GB" not in EU_MEMBERS_HU_NELKUL
    assert set(fetchers.EU27_MEMBER_CODES) == set(EU_MEMBERS_HU_NELKUL)
    assert "GB" in AGGREGATES["EU-n kívüli országok"]
    assert "HR" in AGGREGATES["Európai Unió"]


def test_services_eu_uses_derived_eu27_not_published():
    assert SERVICES_PUBLISHED_AGGREGATES["Európai Unió"] == ((1, "EU27"),)
    assert SERVICES_PUBLISHED_AGGREGATES["EU-n kívüli országok"] == (
        (1, "TOTAL"),
        (-1, "EU27"),
    )


def test_add_eu27_rows_uk_out_hr_in_2010():
    frame = pd.DataFrame(
        {
            "quarter": [20101] * 5,
            "flow": [2] * 5,
            "partner": ["DE", "HR", "GB", "US", "TOTAL"],
            "category": [None] * 5,
            "value_eur": [100.0, 10.0, 50.0, 40.0, 200.0],
            "source": ["KSH:KDA22"] * 5,
        }
    )
    out = fetchers.add_eu27_rows(frame, "quarter")
    eu27 = out[out.partner == "EU27"]
    assert len(eu27) == 1
    assert eu27.value_eur.iloc[0] == 110.0  # DE + HR, not GB
    total = out[out.partner == "TOTAL"].value_eur.iloc[0]
    assert eu27.value_eur.iloc[0] + (total - 110.0) == total


def test_partner_transform_total_codes():
    assert fetchers._services_partner_transform("K271_W1") == "TOTAL"
    assert fetchers._services_partner_transform("K271_Z9") == "TOTAL"
    assert fetchers._services_partner_transform("K271_GB") == "GB"
