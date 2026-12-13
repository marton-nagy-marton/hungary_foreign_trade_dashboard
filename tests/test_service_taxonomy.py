# -*- coding: utf-8 -*-
"""Offline tests for the single-level (13 detailed categories) EBOPS
service taxonomy (src/service_taxonomy).  The data check reads the
stored quarterly services parquet and the EBOPS reference table; no
network.
"""

import os
import sys

import pandas as pd
import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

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


def test_only_thirteen_detailed_categories():
    labels = service_categories()
    assert len(labels) == 13
    assert len(labels) == len(set(labels))
    assert labels == [SERVICE_CATEGORY_NAMES_BY_CODE[code]
                      for code in SERVICE_PARTITION_CODES]
    assert set(service_category_names()) == set(SERVICE_PARTITION_CODES)
    # No overview-level labels survive as categories.
    for legacy in ("Gyártáshoz kapcsolódó szolgáltatások",
                   "Szellemi tulajdon használatának díjai",
                   "Távközlési, számítástechnikai és információs "
                   "szolgáltatások",
                   "Kormányzati szolgáltatások"):
        assert legacy not in labels


def test_partition_coverage():
    reference = pd.read_csv(
        os.path.join(REPO_ROOT, "data", "reference", "ebops_categories.csv"),
        dtype={"code": str})
    partition_codes = set(reference.loc[reference["partition"] == 1, "code"])
    assert set(SERVICE_PARTITION_CODES) == partition_codes
    assert len(SERVICE_PARTITION_CODES) == 13
    assert set(SERVICE_CATEGORY_NAMES_BY_CODE) == partition_codes
    # Selecting every label expands back to the full partition.
    assert service_codes_for_categories(
        service_categories()) == partition_codes


def test_detailed_labels_are_cleaned_reference_names():
    assert SERVICE_CATEGORY_NAMES_BY_CODE["236"] == "Turizmus"
    assert all("(aggregátum)" not in label
               for label in SERVICE_CATEGORY_NAMES_BY_CODE.values())


def test_legacy_overview_labels_expand_to_detailed_constituents():
    # Stored selections from the removed overview level keep exactly
    # the partition codes they covered.
    assert expand_legacy_service_label(
        "Gyártáshoz kapcsolódó szolgáltatások") == [
        "Javítási és karbantartási szolgáltatások",
        "Bérmunka szolgáltatási díj"]
    assert expand_legacy_service_label(
        "Távközlési, számítástechnikai és információs szolgáltatások") == [
        "Távközlési szolgáltatások",
        "Számítástechnikai és információs szolgáltatások"]
    assert expand_legacy_service_label(
        "Szellemi tulajdon használatának díjai") == [
        "Szellemi tulajdon használatáért kapott/fizetett díjak"]
    assert expand_legacy_service_label("Kormányzati szolgáltatások") == [
        "Máshova nem sorolt kormányzati szolgáltatások"]
    # Detailed labels (including former singleton overview labels)
    # expand to themselves; unknown labels to nothing.
    assert expand_legacy_service_label("Turizmus") == ["Turizmus"]
    assert expand_legacy_service_label(
        "Egyéb üzleti szolgáltatások") == ["Egyéb üzleti szolgáltatások"]
    assert expand_legacy_service_label("Nincs ilyen") == []


def test_normalize_service_selection_preserves_codes():
    legacy_all = [
        "Gyártáshoz kapcsolódó szolgáltatások", "Szállítás", "Turizmus",
        "Építési-szerelési szolgáltatások", "Biztosítási szolgáltatások",
        "Pénzügyi szolgáltatások",
        "Szellemi tulajdon használatának díjai",
        "Távközlési, számítástechnikai és információs szolgáltatások",
        "Egyéb üzleti szolgáltatások",
        "Személyes, kulturális és szórakoztatási szolgáltatások",
        "Kormányzati szolgáltatások",
    ]
    assert normalize_service_selection(legacy_all) == service_categories()
    assert service_codes_for_categories(legacy_all) == set(
        SERVICE_PARTITION_CODES)
    # Mixed detailed + legacy, de-duplicated in taxonomy order.
    assert normalize_service_selection([
        "Turizmus", "Gyártáshoz kapcsolódó szolgáltatások",
        "Bérmunka szolgáltatási díj", "Nincs ilyen"]) == [
        "Javítási és karbantartási szolgáltatások",
        "Bérmunka szolgáltatási díj", "Turizmus"]
    # A detailed selection is untouched; an empty one stays empty.
    assert normalize_service_selection(["Turizmus", "Szállítás"]) == [
        "Szállítás", "Turizmus"]
    assert normalize_service_selection([]) == []
    # Single-label form (comparison pick): pooled legacy label maps
    # to its first constituent, detailed label to itself.
    assert normalize_service_selection(
        "Gyártáshoz kapcsolódó szolgáltatások") == \
        "Javítási és karbantartási szolgáltatások"
    assert normalize_service_selection("Turizmus") == "Turizmus"
    # Bare string expands to codes too.
    assert service_codes_for_categories(
        "Gyártáshoz kapcsolódó szolgáltatások") == {"001", "004"}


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
    assert "szolgaltataskategoria" not in rows  # source frame untouched


def test_partition_categories_sum_to_total_in_stored_data():
    frame = pd.read_parquet(
        os.path.join(REPO_ROOT, "data", "services_quarterly.parquet"),
        columns=["quarter", "flow", "category", "value_eur", "partner"])
    # Category marginals are the partner-less rows.
    categories = frame[frame["partner"].isna()]
    latest_quarter = categories["quarter"].max()
    for flow in (1, 2):
        rows = categories[(categories["quarter"] == latest_quarter)
                          & (categories["flow"] == flow)]
        total = rows.loc[rows["category"] == "TOTAL", "value_eur"].sum()
        partition = rows.loc[rows["category"].isin(SERVICE_PARTITION_CODES),
                             "value_eur"]
        assert len(partition) == len(SERVICE_PARTITION_CODES)
        assert partition.sum() == pytest.approx(total, rel=1e-9)

