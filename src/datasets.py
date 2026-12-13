# -*- coding: utf-8 -*-
"""Dataset registry, schemas, period helpers and vintage records.

Data-layer contract for the KSH-migrated dashboard (design plan §3.1/§3.6,
findings §5.1). All stored values are EUR (GDP also keeps the raw HUF
figure and the MNB rate used, for auditability; the UI shows EUR only).
Quantity / net mass are never stored. Every row carries a ``source``
provenance column (``KSH:<cube>`` /
``KSH:STADAT21.2.1.3+MNB`` for GDP / ``MNB``).

Schemas (tidy long parquet, categorical dtypes, sparse -- zero/missing
cells are absent, not stored):

goods_monthly            month int32 YYYYMM, partner cat, product cat
                         (KN2 chapter "01".."99" or "TOTAL"), flow int8
                         (1=import, 2=export), value_eur float64,
                         source cat. Detail partners only: the KSH
                         partner-TOTAL / EU-aggregate / HU rows are used
                         for reconciliation during ingest and then
                         dropped, so summing partners never double
                         counts. Product "TOTAL" rows are stored
                         (published partner totals). Chained KN
                         tables: KA0110 2010-2014, KA0120 2015-2021,
                         KA0130 2022- (newer table wins in overlaps;
                         COMEXT history replaced 2026-12-13).
services_quarterly       quarter int32 YYYYQ, partner cat (nullable),
                         category cat (nullable), flow int8,
                         value_eur, source. Category marginal rows
                         (KDA12) have partner NULL; partner marginal
                         rows (KDA22 to 2018Q4, KDA42 from 2019Q1)
                         have category NULL. The two
                         marginals are never crossed. Total category /
                         total partner are harmonised to "TOTAL";
                         published aggregates (A1, E1, B6, ...) are kept
                         and flagged by kind in
                         data/reference/partners_services.csv.
services_annual_cross    year int16, partner cat, category cat, flow,
                         value_eur, source (KDA02_W 2017-2018 +
                         KDA32_W 2019- partner x category).
price_indices_goods      month int32, flow int8, partner_group cat
                         (TOTAL/EU/NON_EU), group cat (SITC group code:
                         TOTAL, 1..5, 10, 11, 22, 24, 33, 45, 46, 48,
                         57), index_level float64 (chained HUF index,
                         storage anchor 2021 average = 100; deflation
                         uses ratios, base = common base quarter),
                         mom_pct, yoy_pct, source cat (KE cube).
price_indices_services   quarter int32, scope cat (B-B/B-ALL), group cat
                         (TEAOR activity code or TOTAL), index_level
                         (spliced, 2021 average = 100), source cat.
gdp_quarterly            quarter int32, gdp_eur float64, gdp_huf float64
                         (raw HUF), eur_huf_rate float64 (MNB quarterly
                         average used), source cat.
mnb_eur_huf_daily        date date32, eur_huf float64, source cat.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

BUDAPEST = ZoneInfo("Europe/Budapest")
SCHEMA_VERSION = 1
MAPPING_VERSION = 1

# Hard data floor (Márton, 2026-12-13): nothing before 2010 is stored
# in any dataset, even where the source cube reaches further back
# (GDP 1999, SG prices 2007, services categories 2008, MNB fixings).
# Fetchers may still *read* pre-2010 source data internally where a
# construction needs it (KE y/y chain, SG old/EBS splice), but the
# stored frame is floored here before validation/write. This is the
# single place the floor is defined; scripts import these constants.
DATA_FLOOR_YEAR = 2010
DATA_FLOOR_MONTH = 201001        # YYYYMM
DATA_FLOOR_QUARTER = 20101       # YYYYQ
DATA_FLOOR_DATE = date(2010, 1, 1)
DATA_FLOOR_COVERAGE = {          # freq -> coverage_start display string
    "M": "2010-01", "Q": "2010Q1", "Y": "2010", "D": "2010-01-01",
}

# dataset_id -> registry entry. Paths are relative to the repo root and
# must match the FILES table in .github/workflows/data-update.yml.
DATASETS = {
    "goods_monthly": {
        "file": "data/goods_monthly.parquet",
        "freq": "M",
        "source_cubes": ["KA0110", "KA0120", "KA0130"],
        "period_column": "month",
        "key_columns": ["month", "partner", "product", "flow"],
        "sort_columns": ["month", "flow", "partner", "product"],
    },
    "services_quarterly": {
        "file": "data/services_quarterly.parquet",
        "freq": "Q",
        "source_cubes": ["KDA12", "KDA22", "KDA42"],
        "period_column": "quarter",
        "key_columns": ["quarter", "partner", "category", "flow"],
        "sort_columns": ["quarter", "flow", "source", "partner", "category"],
    },
    "services_annual_cross": {
        "file": "data/services_annual_cross.parquet",
        "freq": "Y",
        "source_cubes": ["KDA02_W", "KDA32_W"],
        "period_column": "year",
        "key_columns": ["year", "partner", "category", "flow"],
        "sort_columns": ["year", "flow", "partner", "category"],
    },
    "price_goods_ke": {
        "file": "data/price_indices_goods.parquet",
        "freq": "M",
        "source_cubes": ["KE1003", "KE1009", "KE1011", "KE1013"],
        "period_column": "month",
        "key_columns": ["month", "flow", "partner_group", "group"],
        "sort_columns": ["month", "flow", "partner_group", "group"],
    },
    "price_services_sg": {
        "file": "data/price_indices_services.parquet",
        "freq": "Q",
        "source_cubes": ["SG1A01", "SG2A01", "SG1A03", "SG2A03"],
        "period_column": "quarter",
        "key_columns": ["quarter", "scope", "group"],
        "sort_columns": ["quarter", "scope", "group"],
    },
    "gdp_quarterly": {
        "file": "data/gdp_quarterly.parquet",
        "freq": "Q",
        "source_cubes": ["STADAT 21.2.1.3"],  # not a Statinfo cube
        "period_column": "quarter",
        "key_columns": ["quarter"],
        "sort_columns": ["quarter"],
    },
    "mnb_eur_huf": {
        "file": "data/mnb_eur_huf_daily.parquet",
        "freq": "D",
        "source_cubes": [],
        "period_column": "date",
        "key_columns": ["date"],
        "sort_columns": ["date"],
    },
}

# Expected Statinfo availability windows: calendar days after period end
# (plan §3.3). Annual cross lands ~September of year+1 (special-cased).
# Windows calibrated to actual 2026 KSH release dates
# (notes/ksh_release_dates_2026.md): goods KN detail t+39/40
# verified, services t+64/65, KE rides goods detail, SG t+79..92,
# GDP source is STADAT 21.2.1.3 (detailed/second-estimate vintage;
# switched from Statinfo GPK105 sector accounts, which load ~t+93,
# on 2026-12-13). 2026 second estimates landed t+63/t+63/t+62, so
# GDP probes from t+60 and counts as missed after t+70.
WINDOW_LAG_DAYS = {
    "goods_monthly": (38, 42),
    "price_goods_ke": (38, 42),
    "services_quarterly": (63, 66),
    "price_services_sg": (78, 93),
    "gdp_quarterly": (60, 70),
}

REVISION_WINDOWS = {
    "goods_monthly": "trailing 6 months every update; Aug previous year, "
                     "Oct H1; monthly full re-pull of KA0130 segment "
                     "(KA0110/KA0120 history static, chained at bootstrap)",
    "price_goods_ke": "trailing 12 months every update; Aug/Oct seasons; "
                      "monthly full re-pull",
    "services_quarterly": "trailing 4 quarters every update; Feb and "
                          "Sep-Dec seasons; monthly full re-pull",
    "services_annual_cross": "all years every update (small); Sep-Oct "
                             "landing window",
    "price_services_sg": "trailing 8 quarters every update; late-Mar "
                         "annual revision; monthly full re-pull",
    "gdp_quarterly": "full STADAT history re-pull every update "
                     "(one small table; revisions ride along); "
                     "end-Sep annual revision",
    "mnb_eur_huf": "append-only; full re-pull monthly",
}


def repo_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def dataset_path(dataset_id, root=None):
    return os.path.join(root or repo_root(), DATASETS[dataset_id]["file"])


def vintage_path(dataset_id, root=None):
    return os.path.join(root or repo_root(), "data", "vintage",
                        f"{dataset_id}.json")


def reference_dir(root=None):
    return os.path.join(root or repo_root(), "data", "reference")


# ---------------------------------------------------------------------------
# Period helpers. Stored encodings: month YYYYMM int, quarter YYYYQ int,
# year YYYY int. Display/vintage encodings: "YYYY-MM", "YYYYQn", "YYYY",
# "YYYY-MM-DD" (MNB).
# ---------------------------------------------------------------------------

def month_to_int(year, month):
    return year * 100 + month


def month_str(month_int):
    return f"{month_int // 100:04d}-{month_int % 100:02d}"


def parse_month_str(text):
    year, month = text.split("-")
    return month_to_int(int(year), int(month))


def quarter_to_int(year, quarter):
    return year * 10 + quarter


def quarter_str(quarter_int):
    return f"{quarter_int // 10:04d}Q{quarter_int % 10}"


def parse_quarter_str(text):
    year, quarter = text.upper().split("Q")
    return quarter_to_int(int(year), int(quarter))


def iter_months(start_int, end_int):
    year, month = divmod(start_int, 100)
    while month_to_int(year, month) <= end_int:
        yield month_to_int(year, month)
        month += 1
        if month == 13:
            year, month = year + 1, 1


def add_months(month_int, delta):
    year, month = divmod(month_int, 100)
    total = year * 12 + (month - 1) + delta
    return month_to_int(total // 12, total % 12 + 1)


def iter_quarters(start_int, end_int):
    year, quarter = divmod(start_int, 10)
    while quarter_to_int(year, quarter) <= end_int:
        yield quarter_to_int(year, quarter)
        quarter += 1
        if quarter == 5:
            year, quarter = year + 1, 1


def add_quarters(quarter_int, delta):
    year, quarter = divmod(quarter_int, 10)
    total = year * 4 + (quarter - 1) + delta
    return quarter_to_int(total // 4, total % 4 + 1)


def period_end_date(freq, period_str):
    """Last calendar day of a display-format period."""
    if freq == "M":
        year, month = map(int, period_str.split("-"))
        return date(year, month, calendar.monthrange(year, month)[1])
    if freq == "Q":
        year, quarter = int(period_str[:4]), int(period_str[5])
        month = quarter * 3
        return date(year, month, calendar.monthrange(year, month)[1])
    if freq == "Y":
        return date(int(period_str), 12, 31)
    if freq == "D":
        return date.fromisoformat(period_str)
    raise ValueError(freq)


def next_period_str(freq, period_str):
    if freq == "M":
        return month_str(add_months(parse_month_str(period_str), 1))
    if freq == "Q":
        return quarter_str(add_quarters(parse_quarter_str(period_str), 1))
    if freq == "Y":
        return f"{int(period_str) + 1:04d}"
    if freq == "D":
        return (date.fromisoformat(period_str) + timedelta(days=1)).isoformat()
    raise ValueError(freq)


def expected_window(dataset_id, expected_period):
    """(start, end) ISO dates when expected_period should land in Statinfo."""
    freq = DATASETS[dataset_id]["freq"]
    if freq == "Y":
        year = int(expected_period)
        return date(year + 1, 9, 1).isoformat(), date(year + 1, 10, 31).isoformat()
    lag = WINDOW_LAG_DAYS.get(dataset_id)
    if lag is None:
        return None
    end = period_end_date(freq, expected_period)
    return ((end + timedelta(days=lag[0])).isoformat(),
            (end + timedelta(days=lag[1])).isoformat())


def latest_complete_periods(freq, latest_period):
    """Latest complete month/quarter/year implied by a latest period.

    For monthly data the latest month may complete a quarter/year; for
    quarterly data the latest quarter may complete a year. Values are
    display strings or None.
    """
    result = {"M": None, "Q": None, "Y": None}
    if latest_period is None:
        return result
    if freq == "M":
        month_int = parse_month_str(latest_period)
        result["M"] = latest_period
        year, month = divmod(month_int, 100)
        if month % 3 == 0:
            result["Q"] = quarter_str(quarter_to_int(year, month // 3))
        else:
            prev = add_months(month_int, -(month % 3))
            py, pm = divmod(prev, 100)
            result["Q"] = quarter_str(quarter_to_int(py, pm // 3))
        result["Y"] = f"{year - 1:04d}" if month < 12 else f"{year:04d}"
    elif freq == "Q":
        quarter_int = parse_quarter_str(latest_period)
        result["Q"] = latest_period
        year, quarter = divmod(quarter_int, 10)
        result["M"] = month_str(month_to_int(year, quarter * 3))
        result["Y"] = f"{year:04d}" if quarter == 4 else f"{year - 1:04d}"
    elif freq == "Y":
        year = int(latest_period)
        result["Y"] = latest_period
        result["Q"] = quarter_str(quarter_to_int(year, 4))
        result["M"] = month_str(month_to_int(year, 12))
    elif freq == "D":
        # Daily fixings: the latest month is complete only when the
        # latest fixing falls on the month's last calendar day --
        # a mid-month latest date must not claim the month complete
        # (audit M10).  Weekends/holidays mean month-end fixings
        # usually land 1-3 days early, so allow that slack only
        # when the month has already ended relative to the fixing
        # series itself... it has not: use the strict rule and let
        # callers treat M as "latest month with data" otherwise.
        day = date.fromisoformat(latest_period)
        last_day = calendar.monthrange(day.year, day.month)[1]
        if day.day >= last_day - 3 and day.month != 12:
            # Fixing within 3 days of month end could still miss
            # later fixings; only claim complete once a fixing in
            # the following month exists, which this function
            # cannot see -- so report the previous month.
            prev = add_months(month_to_int(day.year, day.month), -1)
            result["M"] = month_str(prev)
        elif day.day == last_day:
            result["M"] = latest_period[:7]
        else:
            prev = add_months(month_to_int(day.year, day.month), -1)
            result["M"] = month_str(prev)
    return result


# ---------------------------------------------------------------------------
# Vintage records (findings §5.1)
# ---------------------------------------------------------------------------

def now_budapest_iso():
    return datetime.now(BUDAPEST).isoformat(timespec="seconds")


def read_vintage(dataset_id, root=None):
    path = vintage_path(dataset_id, root)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def content_hash_of_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def missed_release_state(old_vintage, latest_period, *, today=None):
    """Missed-release state to persist in the vintage record, or None.

    A release counts as missed when the previously expected period
    still has not landed after its expected window (+2d grace, same
    as the workflow gate). The state survives in the vintage JSON so
    every subsequent gate run keeps probing/retrying the dataset
    (never skipped by window/cadence rules) until the period is
    obtained, at which point this returns None and the workflow
    closes the deduped GitHub issue. ``since`` is preserved across
    runs so the issue age is visible.
    """
    old = old_vintage or {}
    expected = old.get("expected_next_period")
    if not expected or not latest_period:
        return None
    if str(latest_period) >= str(expected):
        return None  # obtained (or overtaken): resolved
    window = old.get("expected_window") or {}
    window_end = window.get("end")
    if window_end:
        try:
            end = date.fromisoformat(window_end)
        except ValueError:
            end = None
        if end is not None:
            today = today or datetime.now(BUDAPEST).date()
            if today <= end + timedelta(days=2):
                return None  # still inside window + grace
    previous = old.get("missed_release") or {}
    # A stale missed state recorded for a DIFFERENT expected period
    # (e.g. the period landed, the vintage advanced, and the next
    # period is now overdue) must not inherit the old `since` --
    # that made the next period look missed since long before its
    # window and could fire a premature issue (audit M9).
    same_episode = previous.get("expected_period") == expected
    return {
        "expected_period": expected,
        "latest_period": latest_period,
        "window_end": window_end,
        "since": (previous.get("since") if same_episode else None)
                 or now_budapest_iso(),
        "last_checked_at": now_budapest_iso(),
    }


def build_vintage(dataset_id, *, coverage_start, coverage_end,
                  latest_period, row_count, content_hash,
                  provisional_periods=None, unknown_members=None,
                  validation=None, status="ok", last_error=None,
                  fetched_at=None, commit_sha=None, extra=None,
                  missed_release=None):
    """Assemble a vintage record dict (findings §5.1 field set)."""
    cfg = DATASETS[dataset_id]
    expected = (next_period_str(cfg["freq"], latest_period)
                if latest_period and cfg["freq"] != "D" else None)
    window = expected_window(dataset_id, expected) if expected else None
    stamp = fetched_at or now_budapest_iso()
    record = {
        "dataset_id": dataset_id,
        "source_cubes": cfg["source_cubes"],
        "coverage_start": coverage_start,
        "coverage_end": coverage_end,
        "latest_period": latest_period,
        "latest_complete_period": latest_complete_periods(
            cfg["freq"], latest_period),
        "provisional_periods": provisional_periods or [],
        "fetched_at": stamp,
        "last_success_at": stamp if status in ("ok", "provisional") else None,
        "last_attempt_at": stamp,
        "expected_next_period": expected,
        "expected_window": ({"start": window[0], "end": window[1]}
                            if window else None),
        "revision_window": REVISION_WINDOWS[dataset_id],
        "row_count": row_count,
        "content_hash": content_hash,
        "schema_version": SCHEMA_VERSION,
        "mapping_version": MAPPING_VERSION,
        "status": status,
        "last_error": last_error,
        "commit_sha": commit_sha,
        # Taxonomy drift surfacing (allow_unknown=True policy): members
        # present in fetched data but absent from the committed
        # reference tables, with the site label when available.
        "unknown_members": unknown_members or [],
        "validation": validation or {},
        # Persisted missed-release state (None when caught up); the
        # workflow gate retries datasets carrying this on every run
        # and closes the deduped issue once it clears.
        "missed_release": missed_release,
    }
    if dataset_id in ("price_goods_ke", "price_services_sg"):
        record["deflator_base"] = (
            "common base quarter for goods and services (latest quarter "
            "observed in both KE and SG; goods base level/FX are the "
            "base quarter's averages); stored levels anchored 2021 "
            "average = 100, deflation uses level ratios")
        record["fx_convention"] = (
            "HUF-based index; V_const = V_EUR * (E_t/E_base) / "
            "(P_t/P_base), E = MNB period-average EUR/HUF")
    if dataset_id == "gdp_quarterly":
        record["fx_convention"] = (
            "EUR = HUF / MNB quarterly-average daily middle rate")
    if extra:
        record.update(extra)
    return record


def atomic_write_bytes(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}"
    with open(tmp, "wb") as fh:
        fh.write(payload)
    os.replace(tmp, path)


def atomic_write_json(path, record):
    payload = (json.dumps(record, ensure_ascii=False, indent=2,
                          sort_keys=False) + "\n").encode("utf-8")
    atomic_write_bytes(path, payload)


# ---------------------------------------------------------------------------
# Frame validation / IO (pandas imported lazily so the probe path and
# other stdlib-only callers can import this module's registry cheaply --
# in practice scripts/update_dataset.py keeps its own stdlib probe and
# only imports this module inside --update).
# ---------------------------------------------------------------------------

class ValidationError(RuntimeError):
    """Dataset failed pre-write validation; nothing was written."""


def apply_floor(dataset_id, frame):
    """Drop pre-2010 rows (DATA_FLOOR_*); returns a new frame.

    Applied to every stored frame before validation/write, including
    merges with an existing parquet that may predate the floor rule.
    """
    cfg = DATASETS[dataset_id]
    col = cfg["period_column"]
    freq = cfg["freq"]
    if freq == "M":
        mask = frame[col] >= DATA_FLOOR_MONTH
    elif freq == "Q":
        mask = frame[col] >= DATA_FLOOR_QUARTER
    elif freq == "Y":
        mask = frame[col] >= DATA_FLOOR_YEAR
    else:  # D: date column (date or datetime64)
        import pandas as pd

        mask = pd.to_datetime(frame[col]).dt.date >= DATA_FLOOR_DATE
    return frame.loc[mask].reset_index(drop=True)


# Expected stored schema per dataset: column -> kind.  Kinds:
# "period" (freq-specific int), "flow" (1/2), "code" (string/cat,
# nullable only where listed), "value" (finite float), "positive"
# (finite float > 0), "date".  Extra columns are tolerated (facts
# record them); missing/ mistyped expected columns fail (audit M10:
# previously a frame with wrong columns or string periods passed).
SCHEMAS = {
    "goods_monthly": {
        "month": "period", "partner": "code", "product": "code",
        "flow": "flow", "value_eur": "value", "source": "code"},
    "services_quarterly": {
        "quarter": "period", "partner": "code?", "category": "code?",
        "flow": "flow", "value_eur": "value", "source": "code"},
    "services_annual_cross": {
        "year": "period", "partner": "code", "category": "code",
        "flow": "flow", "value_eur": "value", "source": "code"},
    "price_goods_ke": {
        "month": "period", "flow": "flow", "partner_group": "code",
        "group": "code", "index_level": "positive", "source": "code"},
    "price_services_sg": {
        "quarter": "period", "scope": "code", "group": "code",
        "index_level": "positive", "source": "code"},
    "gdp_quarterly": {
        "quarter": "period", "gdp_eur": "positive",
        "gdp_huf": "positive", "eur_huf_rate": "positive",
        "source": "code"},
    "mnb_eur_huf": {
        "date": "date", "eur_huf": "positive", "source": "code"},
}

# Reconciliation facts that must be present and within tolerance
# before a write.  None (totals missing in the fetch) is a FAILURE,
# not a pass (audit M10).  Tolerances: goods partner/chapter sums
# vs published TOTAL (confidential cells make detail sums differ
# slightly), services partition vs TOTAL category.
RECONCILIATION_GATES = {
    "goods_monthly": (
        ("max_rel_diff_partner_chapter_sum_vs_total", 0.02),
        ("max_rel_diff_partner_total_sum_vs_total", 0.02),
        ("max_rel_diff_chapter_total_sum_vs_total", 0.02),
    ),
    "services_quarterly": (
        ("max_rel_diff_partition_vs_total", 0.01),
        ("max_rel_diff_partner_total_vs_category_total", 0.01),
    ),
    "services_annual_cross": (
        ("max_rel_diff_partition_vs_total", 0.01),
    ),
    "price_goods_ke": (
        ("chain_gap_months", 0),
    ),
}


def reconciliation_gate(dataset_id, validation):
    """Raise ValidationError on missing/None or breached gates.

    Datasets without gates (GDP identity and MNB gap are gated in
    their fetchers) pass.  A validation dict that simply lacks the
    expected keys -- e.g. TOTAL rows absent from the fetch -- fails
    here instead of being recorded and ignored.
    """
    gates = RECONCILIATION_GATES.get(dataset_id, ())
    validation = validation or {}
    for key, tolerance in gates:
        if (key == "max_rel_diff_partner_total_vs_category_total"
                and validation.get("partner_marginal_expected") is False):
            continue
        value = validation.get(key)
        if value is None:
            raise ValidationError(
                f"{dataset_id}: reconciliation fact {key} is missing/"
                f"None (published totals absent from fetch?) -- "
                f"refusing to write")
        if value > tolerance:
            raise ValidationError(
                f"{dataset_id}: reconciliation {key}={value} exceeds "
                f"tolerance {tolerance}")
    if dataset_id == "price_services_sg":
        splice = validation.get("splice")
        if not splice:
            raise ValidationError(
                "price_services_sg: splice facts missing -- refusing "
                "to write")
        for series, facts in splice.items():
            facts = facts or {}
            ratio = facts.get("splice_ratio")
            # Series with no old/EBS overlap (EBS-only from 2016 or
            # old-only sub-groups) legitimately have no ratio; the
            # TOTAL series must always splice, and any computed
            # ratio must be sane.
            if series.endswith("/TOTAL") and ratio is None:
                raise ValidationError(
                    f"price_services_sg: TOTAL splice ratio missing "
                    f"for {series}")
            if facts.get("overlap_quarters") and ratio is None:
                raise ValidationError(
                    f"price_services_sg: overlap exists but splice "
                    f"ratio missing for {series}")
            if ratio is not None and not (0.2 < ratio < 5.0):
                raise ValidationError(
                    f"price_services_sg: splice ratio for {series} "
                    f"is {ratio}, outside sane range")
    return True


def _period_valid(freq, value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return False
    if freq == "M":
        year, month = divmod(number, 100)
        return 2010 <= year <= 2100 and 1 <= month <= 12
    if freq == "Q":
        year, quarter = divmod(number, 10)
        return 2010 <= year <= 2100 and 1 <= quarter <= 4
    if freq == "Y":
        return 2010 <= number <= 2100
    return True


def _expected_period_sequence(freq, first, last):
    if freq == "M":
        return list(iter_months(int(first), int(last)))
    if freq == "Q":
        return list(iter_quarters(int(first), int(last)))
    if freq == "Y":
        return list(range(int(first), int(last) + 1))
    return []


def validate_frame(dataset_id, frame, *, expected_periods=None):
    """Schema, dtype, period-validity, sign and completeness checks.

    Returns a dict of validation facts for the vintage record. Raises
    ValidationError on any hard failure.  Beyond the original key/
    NaN checks this now verifies (audit M10): expected columns and
    numeric dtypes, period values valid for the frequency, flow in
    {1,2}, sign rules (index levels / FX / GDP positive; goods
    values non-negative -- services values may be negative, e.g.
    financial services), overall period continuity, both flows per
    period for trade datasets, and per-series period contiguity for
    price-index datasets.
    """
    import pandas as pd

    cfg = DATASETS[dataset_id]
    facts = {"rows": int(len(frame))}
    if frame.empty:
        raise ValidationError(f"{dataset_id}: empty frame")

    schema = SCHEMAS.get(dataset_id, {})
    missing_columns = [c for c in schema if c not in frame.columns]
    if missing_columns:
        raise ValidationError(
            f"{dataset_id}: missing expected columns {missing_columns} "
            f"(have {sorted(frame.columns)})")
    facts["extra_columns"] = sorted(set(frame.columns) - set(schema))
    for column, kind in schema.items():
        series = frame[column]
        if kind in ("period", "flow", "value", "positive"):
            if not pd.api.types.is_numeric_dtype(series):
                raise ValidationError(
                    f"{dataset_id}: column {column} must be numeric, "
                    f"got dtype {series.dtype}")
            if series.isna().any():
                raise ValidationError(
                    f"{dataset_id}: {int(series.isna().sum())} NaN in "
                    f"{column}")
        if kind == "positive" and (series <= 0).any():
            raise ValidationError(
                f"{dataset_id}: non-positive values in {column} "
                f"(min {float(series.min())})")
        if kind == "code" and series.isna().any():
            raise ValidationError(
                f"{dataset_id}: {int(series.isna().sum())} missing "
                f"values in code column {column}")
    if "flow" in frame.columns:
        flows = set(frame["flow"].dropna().unique().tolist())
        if not flows <= {1, 2}:
            raise ValidationError(
                f"{dataset_id}: flow values {sorted(flows)} not in "
                f"{{1, 2}}")
    if dataset_id == "goods_monthly" and (frame["value_eur"] < 0).any():
        raise ValidationError(
            "goods_monthly: negative value_eur rows present "
            f"(min {float(frame['value_eur'].min())})")

    dup = frame.duplicated(cfg["key_columns"], keep=False)
    if dup.any():
        sample = frame.loc[dup, cfg["key_columns"]].head(5).to_dict("records")
        raise ValidationError(
            f"{dataset_id}: {int(dup.sum())} duplicate key rows, e.g. {sample}")
    period_col = cfg["period_column"]
    if len(apply_floor(dataset_id, frame)) != len(frame):
        raise ValidationError(
            f"{dataset_id}: rows before the {DATA_FLOOR_YEAR} data "
            f"floor present (apply datasets.apply_floor before write)")
    periods = sorted(frame[period_col].dropna().unique().tolist())
    freq = cfg["freq"]
    if freq in ("M", "Q", "Y"):
        invalid = [p for p in periods if not _period_valid(freq, p)]
        if invalid:
            raise ValidationError(
                f"{dataset_id}: invalid {freq} period values "
                f"{invalid[:12]}")
        # Overall period continuity: no interior holes.
        sequence = _expected_period_sequence(freq, periods[0], periods[-1])
        holes = [p for p in sequence if p not in set(periods)]
        if holes:
            raise ValidationError(
                f"{dataset_id}: interior period holes {holes[:12]}")
        facts["periods_continuous"] = True
    if len(periods) <= 300:
        facts["periods"] = [str(p) for p in periods]
    else:
        facts["period_count"] = len(periods)
        facts["period_first"] = str(periods[0])
        facts["period_last"] = str(periods[-1])
    if expected_periods is not None:
        missing = [p for p in expected_periods if p not in set(periods)]
        if missing:
            raise ValidationError(
                f"{dataset_id}: missing expected periods {missing[:12]}")
        facts["expected_periods_ok"] = True

    # Both flows present in every period for trade datasets.
    if dataset_id in ("goods_monthly", "services_quarterly",
                      "services_annual_cross"):
        flows_per_period = frame.groupby(period_col)["flow"].nunique()
        single = flows_per_period[flows_per_period < 2]
        if len(single):
            raise ValidationError(
                f"{dataset_id}: periods with only one flow: "
                f"{[str(p) for p in single.index[:12]]}")
        facts["both_flows_each_period"] = True

    # Per-series contiguity for price indices: each series must be
    # hole-free between its first and last period, and reach the
    # dataset's latest period (a series silently ending early would
    # deflate later trade with a carried index).
    if dataset_id in ("price_goods_ke", "price_services_sg"):
        series_keys = [c for c in cfg["key_columns"] if c != period_col]
        latest = periods[-1]
        problems = []
        for key, group in frame.groupby(series_keys, observed=True):
            own = sorted(group[period_col].unique().tolist())
            sequence = _expected_period_sequence(freq, own[0], own[-1])
            if len(sequence) != len(own):
                problems.append((str(key), "interior holes"))
            elif own[-1] != latest:
                # Some SG sub-groups exist only in the old cube and
                # legitimately end in 2020; record them, but the
                # TOTAL series (the universal fallback) must reach
                # the latest period.
                facts.setdefault("series_ended_early", []).append(
                    [str(key), str(own[-1])])
                if "TOTAL" in str(key):
                    problems.append(
                        (str(key), f"ends {own[-1]} != {latest}"))
        if problems:
            raise ValidationError(
                f"{dataset_id}: price series completeness problems "
                f"{problems[:12]}")
        facts["series_complete"] = True

    for col in ("value_eur", "gdp_eur", "index_level", "eur_huf"):
        if col in frame.columns:
            values = frame[col]
            facts[f"{col}_min"] = float(values.min())
            facts[f"{col}_max"] = float(values.max())
    if "source" in frame.columns and frame["source"].isna().any():
        raise ValidationError(f"{dataset_id}: missing source values")
    return facts


def write_parquet_atomic(frame, path):
    """Write parquet via tmp+rename; returns sha256 of the final file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}"
    frame.to_parquet(tmp, engine="pyarrow", compression="zstd",
                     index=False)
    os.replace(tmp, path)
    return content_hash_of_file(path)
