# -*- coding: utf-8 -*-
"""Memory-bounded data access for the KSH-migrated dashboard.

Design rules (plan §4): never load the full goods frame into pandas.
Every read is a DuckDB query over the parquet file with predicate
pushdown (period / partner / product filters in WHERE, aggregation in
SQL), returning a small aggregated slice. Partner/product columns come
back as pandas categoricals. The app caches these slices with
``st.cache_data`` keyed by per-dataset version stamps (vintage
``content_hash`` when present, else file mtime+size), so a commit to one
dataset invalidates only the views that depend on it.

Schemas follow the design plan §3.1, but the reader is deliberately
tolerant: column-name variants, period encodings (``2026-10`` /
``202610`` / date; ``2026Q3`` / ``2026-Q3`` / ``20263``), flow encodings
(1/2 or IMP/EXP) and a missing ``source`` column are all handled.
The goods dataset is ``goods_monthly.parquet`` only: KSH KN tables
chained (KA0110 2010-2014, KA0120 2015-2021, KA0130 2022-).
Missing optional datasets
(services, deflators, GDP, MNB) degrade to ``None`` so the app can
disable the affected controls instead of crashing.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass, field

import duckdb
import pandas as pd

from src.reference import (
    EBOPS_TO_SG_INDEX,
    KN2_TO_SITC_SUBGROUP,
    SERVICES_RESIDUAL_NAMES,
    SERVICES_SPECIAL_PARTNER_CODES,
    SPECIAL_PARTNER_CODES,
    TOTAL_PARTNER_CODES,
)

# Partner codes that are aggregates/residuals, never detail countries.
# Default (partners=None) slices exclude them so a bare slice can
# never double-count by summing TOTAL/B6/E1/... next to countries
# (audit minor: data_access defaults footgun).  Explicit partner
# selections always override the exclusion.
GOODS_AGGREGATE_PARTNER_CODES = ["TOTAL", "EU", "HU", "XX"]
SERVICES_AGGREGATE_PARTNER_CODES = [
    "TOTAL", "EU27", "B6", "B7", "B8", "B9", "E1", "A1", "A2", "A7",
    "S1", "S3", "S6", "F1", "D1", "D2", "D3", "D5", "E7", "E8",
    "F2", "F3", "F6", "X1", "X2", "X7", "XQ", "Z1", "Z2",
]

def _empty_frame(columns):
    """Empty slice with the dtypes a non-empty slice would carry.

    A bare ``pd.DataFrame(columns=...)`` gives every column object
    dtype; downstream arithmetic on ``value_eur`` then fails with
    "Can only string multiply by an integer" (live bug: a partner
    absent from the services annual cross).  Empty results are a
    legitimate answer (unreported partner), never a type error.
    """
    dtypes = {
        "flow": "int8",
        "value_eur": "float64",
        "provisional": bool,
        "provisional_int": "int8",
        "missing_factors": "int64",
    }
    return pd.DataFrame({
        column: pd.Series(dtype=dtypes.get(column, object))
        for column in columns
    })


# dataset_id -> candidate file names under data/ (first existing wins)
DATASET_FILES = {
    "goods_monthly": ["goods_monthly.parquet"],
    "services_quarterly": ["services_quarterly.parquet"],
    "services_annual_cross": ["services_annual_cross.parquet"],
    "price_goods_ke": ["price_indices_goods.parquet"],
    "price_services_sg": ["price_indices_services.parquet"],
    "gdp_quarterly": ["gdp_quarterly.parquet"],
    "mnb_eur_huf": ["mnb_eur_huf_daily.parquet", "mnb_eur_huf.parquet"],
}

_COLUMN_VARIANTS = {
    "month": ["month", "honap", "period", "idoszak"],
    "period": ["period", "idoszak", "quarter", "negyedev", "year", "ev", "month"],
    "partner": ["partner", "partner_code", "orszag", "partnerkod"],
    "product": ["product", "product_code", "kn2", "chapter", "termek", "hs2"],
    "category": ["category", "category_code", "ebops", "kategoria"],
    "flow": ["flow", "irany", "forgalom"],
    "value_eur": ["value_eur", "ertek_eur", "value", "ertek"],
    "source": ["source", "forras"],
    "group": ["group", "category", "sitc", "sector", "index_code", "code",
              "agazat", "csoport", "ebops", "teaor"],
    "level": ["index_level", "level", "index", "value", "ertek", "deflator"],
    "gdp_eur": ["gdp_eur", "value_eur", "gdp", "value"],
    "date": ["date", "datum", "day"],
    "eur_huf": ["eur_huf", "rate", "arfolyam", "value", "kozep"],
}


@dataclass
class DatasetInfo:
    dataset_id: str
    path: str | None
    columns: list = field(default_factory=list)
    vintage: dict = field(default_factory=dict)
    reference_stamp: str = ""

    @property
    def exists(self):
        return self.path is not None and os.path.exists(self.path)

    @property
    def version_stamp(self):
        """Cache key: vintage hash + file mtime/size + reference hash.

        The vintage content_hash alone went stale when a parquet or
        reference CSV changed without a vintage update (audit M11),
        so the actual file stat and a hash of data/reference/* are
        always part of the stamp.
        """
        content_hash = self.vintage.get("content_hash", "")
        mapping = self.vintage.get("mapping_version", "")
        if self.exists:
            stat = os.stat(self.path)
            file_stamp = f"{stat.st_mtime_ns}-{stat.st_size}"
        else:
            file_stamp = "missing"
        return f"{content_hash}:{mapping}:{file_stamp}:{self.reference_stamp}"

    def column(self, logical_name):
        variants = _COLUMN_VARIANTS[logical_name]
        lowered = {c.lower(): c for c in self.columns}
        for variant in variants:
            if variant in lowered:
                return lowered[variant]
        return None


def connect(memory_limit="256MB", threads=2):
    """DuckDB connection capped for Streamlit Community RAM."""
    con = duckdb.connect()
    con.execute(f"PRAGMA memory_limit='{memory_limit}'")
    con.execute(f"PRAGMA threads={threads}")
    return con


def _cursor(con):
    """Per-query cursor: the shared connection is not thread-safe
    for concurrent execute() calls (Streamlit runs sessions in
    threads), so every query runs on its own cursor."""
    try:
        return con.cursor()
    except Exception:
        return con


def _parquet_columns(con, path):
    rows = _cursor(con).execute(
        "SELECT column_name FROM (DESCRIBE SELECT * FROM read_parquet(?))",
        [path],
    ).fetchall()
    return [row[0] for row in rows]


def discover_datasets(con, data_dir):
    """Locate datasets + vintage records under data_dir (tolerant)."""
    vintage = {}
    vintage_dir = os.path.join(data_dir, "vintage")
    if os.path.isdir(vintage_dir):
        for name in sorted(os.listdir(vintage_dir)):
            if name.endswith(".json"):
                try:
                    with open(os.path.join(vintage_dir, name), encoding="utf-8") as fh:
                        record = json.load(fh)
                    vintage[record.get("dataset_id", name[:-5])] = record
                except (OSError, ValueError):
                    continue
    reference_stamp = _reference_stamp(data_dir)
    infos = {}
    for dataset_id, candidates in DATASET_FILES.items():
        path = None
        for candidate in candidates:
            candidate_path = os.path.join(data_dir, candidate)
            if os.path.exists(candidate_path):
                path = candidate_path
                break
        columns = _parquet_columns(con, path) if path else []
        infos[dataset_id] = DatasetInfo(
            dataset_id=dataset_id,
            path=path,
            columns=columns,
            vintage=vintage.get(dataset_id, {}),
            reference_stamp=reference_stamp,
        )
    return infos


def _reference_stamp(data_dir):
    """Hash of the reference CSVs (names + contents), for cache keys."""
    digest = hashlib.sha256()
    reference_dir = os.path.join(data_dir, "reference")
    if os.path.isdir(reference_dir):
        for name in sorted(os.listdir(reference_dir)):
            path = os.path.join(reference_dir, name)
            if not os.path.isfile(path):
                continue
            digest.update(name.encode())
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 16), b""):
                    digest.update(chunk)
    return digest.hexdigest()[:16]


# ---------------------------------------------------------------------------
# Period canonicalisation. Raw period values are few (<= ~204 months), so
# they are listed once and mapped in Python; queries then filter on raw
# values, which keeps predicate pushdown intact for any encoding.
# ---------------------------------------------------------------------------

def canonical_month(raw):
    text = str(raw).strip()
    match = re.match(r"^(\d{4})-?(\d{2})(?:-\d{2})?$", text)
    if match:
        return f"{match.group(1)}-{match.group(2)}"
    match = re.match(r"^(\d{4})-(\d{2})-\d{2}", text)
    if match:
        return f"{match.group(1)}-{match.group(2)}"
    return None


def canonical_quarter(raw):
    text = str(raw).strip().upper()
    match = re.match(r"^(\d{4})-?Q([1-4])$", text)
    if match:
        return f"{match.group(1)}-Q{match.group(2)}"
    match = re.match(r"^(\d{4})([1-4])$", text)
    if match:
        return f"{match.group(1)}-Q{match.group(2)}"
    month = canonical_month(text)
    if month:
        return f"{month[:4]}-Q{(int(month[5:7]) - 1) // 3 + 1}"
    return None


def canonical_year(raw):
    text = str(raw).strip()
    match = re.match(r"^(\d{4})", text)
    return match.group(1) if match else None


def _distinct_values(con, info, column):
    if not info.exists or column is None:
        return []
    rows = _cursor(con).execute(
        f'SELECT DISTINCT "{column}" FROM read_parquet(?) '
        f'WHERE "{column}" IS NOT NULL ORDER BY 1',
        [info.path],
    ).fetchall()
    return [row[0] for row in rows]


def period_map(con, info, column, kind):
    """{raw_value: canonical_period} for a dataset's period column."""
    canonical = {"month": canonical_month, "quarter": canonical_quarter,
                 "year": canonical_year}[kind]
    result = {}
    for raw in _distinct_values(con, info, column):
        canon = canonical(raw)
        if canon:
            result[raw] = canon
    return result


def _flow_expr(column):
    return (
        f'CASE WHEN CAST("{column}" AS VARCHAR) IN '
        f"('1', 'IMP', 'IMPORT', 'BEHOZATAL', 'M') THEN 1 "
        f'WHEN CAST("{column}" AS VARCHAR) IN '
        f"('2', 'EXP', 'EXPORT', 'KIVITEL', 'X') THEN 2 END"
    )


def _in_clause(column, values, params):
    placeholders = ", ".join("?" for _ in values)
    params.extend(values)
    return f'CAST("{column}" AS VARCHAR) IN ({placeholders})'


def _bucket_expr(period_column, bucket_by_raw, params):
    cases = []
    for raw, bucket in bucket_by_raw.items():
        cases.append("WHEN ? THEN ?")
        params.extend([str(raw), bucket])
    return (f'CASE CAST("{period_column}" AS VARCHAR) '
            + " ".join(cases) + " END")


def _group_case_expr(column, mapping, params, default="TOTAL"):
    """CASE mapping stored codes to deflator groups (SQL, in DuckDB)."""
    by_group = {}
    for code, group in (mapping or {}).items():
        by_group.setdefault(str(group), []).append(str(code))
    cases = []
    for group, codes in sorted(by_group.items()):
        placeholders = ", ".join("?" for _ in codes)
        cases.append(
            f'WHEN CAST("{column}" AS VARCHAR) IN ({placeholders}) THEN ?')
        params.extend(codes + [group])
    if not cases:
        return f"'{default}'"
    return "CASE " + " ".join(cases) + f" ELSE '{default}' END"


def _slice_query(con, info, *, period_column, raw_periods, grain,
                 filters, include_source, default_source,
                 bucket_by_raw=None, extra_grains=(), exclusions=None,
                 deflation=None, count_only=False):
    """Aggregated slice: GROUP BY period bucket, flow, grain (+source).

    bucket_by_raw maps raw period values to coarser canonical buckets
    (month -> quarter/year) so aggregation happens in DuckDB, not pandas.
    extra_grains: [(alias, sql_expression, params)] computed dimensions
    such as EU zone or product group.

    deflation: {"factors": DataFrame(period, flow, grp, factor,
    provisional), "canonical_by_raw": {raw: canonical native period},
    "group_expr": (sql, params)} -- constant-price conversion at the
    NATIVE period grain inside DuckDB (factor join), then aggregated
    to the bucket.  This is both the correct order (deflate native
    month/quarter, then sum -- audit M4) and the memory bound: the
    full monthly partner x product frame never enters pandas
    (audit H3).
    count_only: return the grouped row count without materialising
    rows (query-page guard, audit H2).
    """
    value_column = info.column("value_eur")
    flow_column = info.column("flow")
    source_column = info.column("source") if include_source else None
    params = []
    if bucket_by_raw:
        period_expr = _bucket_expr(period_column, bucket_by_raw, params)
    else:
        period_expr = f'CAST("{period_column}" AS VARCHAR)'
    select = [f"{period_expr} AS raw_period",
              f"{_flow_expr(flow_column)} AS flow"]
    group_by = ["raw_period", "flow"]
    for logical in grain:
        column = info.column(logical)
        select.append(f'CAST("{column}" AS VARCHAR) AS {logical}')
        group_by.append(logical)
    for alias, expression, expression_params in extra_grains:
        select.append(f"{expression} AS {alias}")
        group_by.append(alias)
        params.extend(expression_params)
    if source_column:
        select.append(f'CAST("{source_column}" AS VARCHAR) AS source')
        group_by.append("source")
    select_params = params
    params = []

    join_sql = ""
    join_params = []
    factor_view = None
    cursor = _cursor(con)
    if deflation is not None and not count_only:
        factor_view = f"defl_{uuid.uuid4().hex[:12]}"
        cursor.register(factor_view, deflation["factors"])
        canonical_params = []
        canonical_expr = _bucket_expr(
            period_column, deflation["canonical_by_raw"], canonical_params)
        group_expr, group_params = deflation["group_expr"]
        join_sql = (
            f" LEFT JOIN {factor_view} AS _defl"
            f" ON _defl.dperiod = {canonical_expr}"
            f" AND _defl.dflow = {_flow_expr(flow_column)}"
            f" AND _defl.dgrp = {group_expr}")
        join_params = canonical_params + list(group_params)
        select.append(
            f'SUM(CAST("{value_column}" AS DOUBLE) * _defl.factor)'
            " AS value_eur")
        select.append(
            "MAX(CASE WHEN _defl.provisional THEN 1 ELSE 0 END)"
            " AS provisional_int")
        select.append(
            "SUM(CASE WHEN _defl.factor IS NULL THEN 1 ELSE 0 END)"
            " AS missing_factors")
    else:
        select.append(f'SUM(CAST("{value_column}" AS DOUBLE)) AS value_eur')

    where = []
    if raw_periods is not None:
        if not raw_periods:
            # No native periods in range: empty result, no query.
            if factor_view:
                cursor.unregister(factor_view)
            if count_only:
                return 0
            columns = ["raw_period", "flow", *grain,
                       *[alias for alias, _e, _p in extra_grains],
                       "value_eur"]
            if include_source:
                columns.append("source")
            frame = _empty_frame(columns)
            if include_source:
                frame["source"] = pd.Series(dtype=str)
            return frame
        where.append(_in_clause(period_column, [str(p) for p in raw_periods], params))
    for logical, values in filters.items():
        if values is None:
            continue
        if not values:
            where.append("FALSE")
            continue
        column = info.column(logical)
        where.append(_in_clause(column, [str(v) for v in values], params))
    for logical, values in (exclusions or {}).items():
        column = info.column(logical)
        if column is None or not values:
            continue
        placeholders = ", ".join("?" for _ in values)
        where.append(
            f'CAST("{column}" AS VARCHAR) NOT IN ({placeholders})')
        params.extend(str(v) for v in values)
    # Positional parameters bind in SQL-text order: SELECT, FROM
    # read_parquet(?), JOIN expressions, WHERE.
    all_params = select_params + [info.path] + join_params + params
    sql = f"SELECT {', '.join(select)} FROM read_parquet(?){join_sql}"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += f" GROUP BY {', '.join(group_by)}"
    try:
        if count_only:
            return int(cursor.execute(
                f"SELECT COUNT(*) FROM ({sql})", all_params).fetchone()[0])
        frame = cursor.execute(sql, all_params).fetchdf()
    finally:
        if factor_view:
            try:
                cursor.unregister(factor_view)
            except Exception:
                pass
    if include_source and "source" not in frame.columns:
        frame["source"] = default_source
    return frame


def _finalise(frame, raw_to_canonical, period_name, categorical=()):
    if frame.empty:
        columns = [period_name, "flow", *categorical, "value_eur",
                   "provisional"]
        if "source" in frame.columns:
            columns.append("source")
        return _empty_frame(columns)
    frame = frame.copy()
    frame[period_name] = frame["raw_period"].map(
        {str(k): v for k, v in raw_to_canonical.items()}
    )
    frame = frame.dropna(subset=[period_name, "flow"])
    if frame.empty:
        columns = [period_name, "flow", *categorical, "value_eur",
                   "provisional"]
        return _empty_frame(columns)
    frame["flow"] = frame["flow"].astype("int8")
    if "provisional_int" in frame.columns:
        frame["provisional"] = frame["provisional_int"].fillna(0) > 0
        frame = frame.drop(columns=["provisional_int"])
    elif "provisional" not in frame.columns:
        frame["provisional"] = False
    if "missing_factors" in frame.columns:
        # A group with any native cell lacking a deflator factor is
        # unknown, not partially summed.
        frame.loc[frame["missing_factors"].fillna(0) > 0,
                  "value_eur"] = float("nan")
        frame = frame.drop(columns=["missing_factors"])
    group_columns = [period_name, "flow"] + [
        c for c in frame.columns
        if c not in (period_name, "flow", "value_eur", "raw_period",
                     "provisional")
    ]
    frame = frame.groupby(group_columns, as_index=False, observed=True).agg(
        value_eur=("value_eur", "sum"),
        provisional=("provisional", "max"))
    for column in categorical:
        if column in frame.columns:
            frame[column] = frame[column].astype("category")
    return frame


# ---------------------------------------------------------------------------
# Goods
# ---------------------------------------------------------------------------

def goods_month_map(con, info):
    return period_map(con, info, info.column("month"), "month")


def goods_slice(con, info, months, partners=None, products=None,
                grain=("partner", "product"), include_source=False,
                bucket_map=None, eu_codes=None, product_groups=None,
                deflation=None, count_only=False):
    """Aggregated goods slice for canonical months.

    Safe defaults (audit minor): with partners=None only detail
    countries are summed (special/aggregate partner codes excluded);
    with products=None product TOTAL and the confidential bucket 00
    are excluded.  Explicit selections override both exclusions --
    partners={...specials...} reads special partners, and
    products={"TOTAL"} reads the published partner totals (pre-2022
    COMEXT published totals, audit M2).  deflation: (factors_df,
    product_to_group) for native-month constant prices in DuckDB.
    """
    month_map = goods_month_map(con, info)
    raw_months = [raw for raw, canon in month_map.items() if canon in set(months)]
    filters = {}
    if partners is not None:
        filters["partner"] = sorted(partners)
    if products is not None:
        filters["product"] = sorted(products)
    exclusions = {}
    product_exclusions = [code for code in ("TOTAL", "00")
                          if not (products and code in products)]
    if product_exclusions:
        exclusions["product"] = product_exclusions
    if partners is None:
        exclusions["partner"] = (list(SPECIAL_PARTNER_CODES)
                                 + GOODS_AGGREGATE_PARTNER_CODES)
    bucket_by_raw = None
    if bucket_map:
        bucket_by_raw = {raw: bucket_map[canon]
                         for raw, canon in month_map.items()
                         if canon in bucket_map}
    extra_grains = []
    partner_column = info.column("partner")
    product_column = info.column("product")
    if eu_codes is not None:
        placeholders = ", ".join("?" for _ in eu_codes)
        extra_grains.append((
            "eu_zone",
            f"CASE WHEN CAST(\"{partner_column}\" AS VARCHAR) "
            f"IN ({placeholders}) THEN 'EU-n belüli' "
            "ELSE 'EU-n kívüli' END",
            [str(c) for c in eu_codes],
        ))
    if product_groups:
        cases, group_params = [], []
        for label, codes in product_groups:
            placeholders = ", ".join("?" for _ in codes)
            cases.append(f"WHEN CAST(\"{product_column}\" AS VARCHAR) "
                         f"IN ({placeholders}) THEN ?")
            group_params.extend([str(c) for c in codes] + [label])
        extra_grains.append((
            "termekkategoria",
            "CASE " + " ".join(cases) + " END",
            group_params,
        ))
    deflation_spec = None
    if deflation is not None:
        factors, product_to_group = deflation
        group_params = []
        group_expr = _group_case_expr(
            product_column, product_to_group, group_params)
        deflation_spec = {
            "factors": factors,
            "canonical_by_raw": {raw: month_map[raw] for raw in raw_months},
            "group_expr": (group_expr, group_params),
        }
    frame = _slice_query(
        con, info, period_column=info.column("month"), raw_periods=raw_months,
        grain=grain, filters=filters, include_source=include_source,
        default_source="KSH:KA0130",
        bucket_by_raw=bucket_by_raw, extra_grains=extra_grains,
        exclusions=exclusions, deflation=deflation_spec,
        count_only=count_only,
    )
    if count_only:
        return frame
    if bucket_map:
        identity = {bucket: bucket for bucket in set(bucket_map.values())}
        return _finalise(frame, identity, "month", categorical=grain)
    return _finalise(frame, month_map, "month", categorical=grain)


def goods_partners(con, info):
    values = _distinct_values(con, info, info.column("partner"))
    return sorted(str(v) for v in values)


def goods_products(con, info):
    values = _distinct_values(con, info, info.column("product"))
    return sorted(str(v) for v in values if str(v) not in ("TOTAL", "00"))


# ---------------------------------------------------------------------------
# Services
# ---------------------------------------------------------------------------

def services_quarter_map(con, info):
    return period_map(con, info, info.column("period"), "quarter")


def services_year_map(con, info):
    return period_map(con, info, info.column("period"), "year")


def _is_total_like(value):
    text = str(value).strip().upper()
    return text in ("TOTAL", "S", "OSSZESEN", "ÖSSZESEN") or "ÖSSZESEN" in text


def services_quarterly_slice(con, info, quarters, marginal,
                             partners=None, categories=None,
                             include_source=False, bucket_map=None,
                             deflation=None, count_only=False):
    """Quarterly marginal slice: 'category', 'partner' or 'total'.

    Category marginal rows have partner NULL; partner marginal rows have
    category NULL (plan §3.1).  Safe defaults: partners=None reads
    detail countries only (published aggregates B6/E1/... and
    residuals excluded, so sums never double-count); categories=None
    excludes the TOTAL category.  Explicit selections -- including
    published aggregate codes such as "TOTAL"/"B6" -- override.
    deflation: (factors_df, category_to_group) native-quarter
    constant prices in DuckDB; partner/total marginals deflate by
    the TOTAL group unless a category mapping applies.
    """
    quarter_map = services_quarter_map(con, info)
    raw_quarters = [raw for raw, canon in quarter_map.items()
                    if canon in set(quarters)]
    grain = ()
    filters = {}
    exclusions = {}
    if marginal == "category":
        grain = ("category",)
        if categories is not None:
            filters["category"] = sorted(categories)
        else:
            exclusions["category"] = ["TOTAL"]
    elif marginal == "partner":
        grain = ("partner",)
        if partners is not None:
            filters["partner"] = sorted(partners)
        else:
            exclusions["partner"] = (
                SERVICES_AGGREGATE_PARTNER_CODES
                + list(SERVICES_RESIDUAL_NAMES)
                + SERVICES_SPECIAL_PARTNER_CODES
                + TOTAL_PARTNER_CODES)
    bucket_by_raw = None
    if bucket_map:
        bucket_by_raw = {raw: bucket_map[canon]
                         for raw, canon in quarter_map.items()
                         if canon in bucket_map}
    deflation_spec = None
    if deflation is not None:
        factors, category_to_group = deflation
        category_column = info.column("category")
        group_params = []
        if marginal == "category" and category_column:
            group_expr = _group_case_expr(
                category_column, category_to_group, group_params)
        else:
            group_expr = "'TOTAL'"
        deflation_spec = {
            "factors": factors,
            "canonical_by_raw": {raw: quarter_map[raw]
                                 for raw in raw_quarters},
            "group_expr": (group_expr, group_params),
        }
    frame = _services_marginal_query(
        con, info, raw_quarters, marginal, filters, include_source,
        bucket_by_raw=bucket_by_raw, exclusions=exclusions,
        deflation=deflation_spec, count_only=count_only,
    )
    if count_only:
        return frame
    if bucket_map:
        identity = {bucket: bucket for bucket in set(bucket_map.values())}
        return _finalise(frame, identity, "quarter", categorical=grain)
    return _finalise(frame, quarter_map, "quarter", categorical=grain)


def _services_marginal_query(con, info, raw_periods, marginal, filters,
                             include_source, bucket_by_raw=None,
                             exclusions=None, deflation=None,
                             count_only=False):
    period_column = info.column("period")
    partner_column = info.column("partner")
    category_column = info.column("category")
    value_column = info.column("value_eur")
    flow_column = info.column("flow")
    source_column = info.column("source") if include_source else None
    if not raw_periods:
        return 0 if count_only else _empty_frame(
            ["raw_period", "flow", "value_eur"]
            + ([marginal] if marginal in ("category", "partner") else [])
            + (["source"] if include_source else []))
    params = []
    if bucket_by_raw:
        period_expr = _bucket_expr(period_column, bucket_by_raw, params)
    else:
        period_expr = f'CAST("{period_column}" AS VARCHAR)'
    select = [f"{period_expr} AS raw_period",
              f"{_flow_expr(flow_column)} AS flow"]
    group_by = ["raw_period", "flow"]
    if marginal in ("category", "partner"):
        column = category_column if marginal == "category" else partner_column
        select.append(f'CAST("{column}" AS VARCHAR) AS {marginal}')
        group_by.append(marginal)
    if source_column:
        select.append(f'CAST("{source_column}" AS VARCHAR) AS source')
        group_by.append("source")
    select_params = params

    cursor = _cursor(con)
    join_sql = ""
    join_params = []
    factor_view = None
    if deflation is not None and not count_only:
        factor_view = f"defl_{uuid.uuid4().hex[:12]}"
        cursor.register(factor_view, deflation["factors"])
        canonical_params = []
        canonical_expr = _bucket_expr(
            period_column, deflation["canonical_by_raw"], canonical_params)
        group_expr, group_params = deflation["group_expr"]
        join_sql = (
            f" LEFT JOIN {factor_view} AS _defl"
            f" ON _defl.dperiod = {canonical_expr}"
            f" AND _defl.dflow = {_flow_expr(flow_column)}"
            f" AND _defl.dgrp = {group_expr}")
        join_params = canonical_params + list(group_params)
        select.append(
            f'SUM(CAST("{value_column}" AS DOUBLE) * _defl.factor)'
            " AS value_eur")
        select.append(
            "MAX(CASE WHEN _defl.provisional THEN 1 ELSE 0 END)"
            " AS provisional_int")
        select.append(
            "SUM(CASE WHEN _defl.factor IS NULL THEN 1 ELSE 0 END)"
            " AS missing_factors")
    else:
        select.append(f'SUM(CAST("{value_column}" AS DOUBLE)) AS value_eur')

    where_params = []
    where = [_in_clause(period_column, [str(p) for p in raw_periods],
                        where_params)]
    if partner_column and category_column:
        if marginal == "category":
            where.append(f'"{partner_column}" IS NULL')
        elif marginal == "partner":
            where.append(f'"{category_column}" IS NULL')
        elif marginal == "total":
            where.append(
                f'("{partner_column}" IS NULL AND "{category_column}" IS NULL)'
            )
    for logical, values in filters.items():
        if not values:
            where.append("FALSE")
            continue
        where.append(_in_clause(info.column(logical),
                                [str(v) for v in values], where_params))
    for logical, values in (exclusions or {}).items():
        if not values:
            continue
        placeholders = ", ".join("?" for _ in values)
        where.append(
            f'CAST("{info.column(logical)}" AS VARCHAR) '
            f"NOT IN ({placeholders})")
        where_params.extend(str(v) for v in values)
    all_params = select_params + [info.path] + join_params + where_params
    sql = (f"SELECT {', '.join(select)} FROM read_parquet(?){join_sql} "
           "WHERE " + " AND ".join(where)
           + f" GROUP BY {', '.join(group_by)}")
    try:
        if count_only:
            return int(cursor.execute(
                f"SELECT COUNT(*) FROM ({sql})", all_params).fetchone()[0])
        frame = cursor.execute(sql, all_params).fetchdf()
    finally:
        if factor_view:
            try:
                cursor.unregister(factor_view)
            except Exception:
                pass
    if include_source and "source" not in frame.columns:
        frame["source"] = "KSH:KDA12" if marginal != "partner" else "KSH:KDA42"
    if marginal == "total" and frame.empty and not count_only:
        # No explicit total rows: derive from the category marginal,
        # preferring a total-like category, else summing detail.
        categories = _services_marginal_query(
            con, info, raw_periods, "category", {}, include_source,
            bucket_by_raw=bucket_by_raw, deflation=deflation)
        if not categories.empty:
            totals = categories[categories["category"].map(_is_total_like)]
            chosen = totals if not totals.empty else categories
            group_columns = ["raw_period", "flow"] + (
                ["source"] if "source" in chosen.columns else [])
            agg = {"value_eur": ("value_eur", "sum")}
            if "provisional_int" in chosen.columns:
                agg["provisional_int"] = ("provisional_int", "max")
            if "missing_factors" in chosen.columns:
                agg["missing_factors"] = ("missing_factors", "sum")
            frame = chosen.groupby(group_columns, as_index=False).agg(**agg)
    return frame


def services_annual_slice(con, info, years, partners=None, categories=None,
                          grain=("partner", "category"),
                          include_source=False, deflation=None,
                          count_only=False):
    """Annual partner x category cross slice (KDA32_W).

    Safe defaults: partners=None reads listed detail countries only
    (TOTAL/aggregate/residual rows excluded); categories=None
    excludes the TOTAL category.  Explicit selections override --
    partners={"TOTAL"} / {"B6"} read the published aggregate rows,
    which is how annual totals must be read: the cross lists a
    truncated partner universe, so detail partners alone sum well
    below the published total (audit C2).  deflation:
    (factors_df, category_to_group) with annual factors.
    """
    year_map = services_year_map(con, info)
    raw_years = [raw for raw, canon in year_map.items() if canon in set(years)]
    filters = {}
    if partners is not None:
        filters["partner"] = sorted(partners)
    if categories is not None:
        filters["category"] = sorted(categories)
    exclusions = {}
    if partners is None:
        exclusions["partner"] = (
            SERVICES_AGGREGATE_PARTNER_CODES
            + list(SERVICES_RESIDUAL_NAMES)
            + SERVICES_SPECIAL_PARTNER_CODES
            + TOTAL_PARTNER_CODES)
    if not (categories and "TOTAL" in categories):
        exclusions["category"] = ["TOTAL"]
    deflation_spec = None
    if deflation is not None:
        factors, category_to_group = deflation
        group_params = []
        group_expr = _group_case_expr(
            info.column("category"), category_to_group, group_params)
        deflation_spec = {
            "factors": factors,
            "canonical_by_raw": {raw: year_map[raw] for raw in raw_years},
            "group_expr": (group_expr, group_params),
        }
    frame = _slice_query(
        con, info, period_column=info.column("period"), raw_periods=raw_years,
        grain=grain, filters=filters, include_source=include_source,
        default_source="KSH:KDA32_W",
        exclusions=exclusions, deflation=deflation_spec,
        count_only=count_only,
    )
    if count_only:
        return frame
    return _finalise(frame, year_map, "year", categorical=grain)


def services_partners(con, info):
    values = _distinct_values(con, info, info.column("partner"))
    return sorted(str(v) for v in values)


def services_categories(con, info):
    values = _distinct_values(con, info, info.column("category"))
    return sorted(str(v) for v in values if not _is_total_like(v))


# ---------------------------------------------------------------------------
# Auxiliary datasets: price indices, GDP, MNB rates (all small)
# ---------------------------------------------------------------------------

def load_price_indices(con, info, native_frequency):
    """Long index frame: period (canonical), flow (or None), group, level."""
    if not info.exists:
        return None
    period_column = info.column("period")
    group_column = info.column("group")
    level_column = info.column("level")
    flow_column = info.column("flow")
    if period_column is None or level_column is None:
        return None
    select = [f'CAST("{period_column}" AS VARCHAR) AS raw_period',
              f'CAST("{level_column}" AS DOUBLE) AS level']
    if group_column:
        select.append(f'CAST("{group_column}" AS VARCHAR) AS "group"')
    if flow_column:
        select.append(f"{_flow_expr(flow_column)} AS flow")
    lowered = {c.lower(): c for c in info.columns}
    partner_group_column = lowered.get("partner_group")
    scope_column = lowered.get("scope")
    if partner_group_column:
        select.append(
            f'CAST("{partner_group_column}" AS VARCHAR) AS partner_group')
    if scope_column:
        select.append(f'CAST("{scope_column}" AS VARCHAR) AS scope')
    frame = _cursor(con).execute(
        f"SELECT {', '.join(select)} FROM read_parquet(?)", [info.path]
    ).fetchdf()
    canonical = canonical_month if native_frequency == "Havi" else canonical_quarter
    frame["period"] = frame["raw_period"].map(canonical)
    frame = frame.dropna(subset=["period", "level"])
    if "group" not in frame.columns:
        frame["group"] = "TOTAL"
    if "flow" not in frame.columns:
        frame["flow"] = None
    if "partner_group" in frame.columns:
        # Product-group deflation uses the total partner group; EU /
        # non-EU split indices exist but are not needed at KN2 grain.
        total_rows = frame[frame["partner_group"].str.upper() == "TOTAL"]
        if not total_rows.empty:
            frame = total_rows
        frame = frame.drop(columns=["partner_group"])
    if "scope" in frame.columns:
        # Keep scope in the group key ("B-B:62"); mappings carry scope.
        frame["group"] = frame["scope"].astype(str) + ":" + frame["group"].astype(str)
        frame = frame.drop(columns=["scope"])
    return frame[["period", "flow", "group", "level"]].copy()


def load_gdp(con, info):
    """{canonical_quarter: gdp_eur} plus annual sums of complete years."""
    if not info.exists:
        return {}, {}
    period_column = info.column("period")
    value_column = info.column("gdp_eur")
    if period_column is None or value_column is None:
        return {}, {}
    frame = _cursor(con).execute(
        f'SELECT CAST("{period_column}" AS VARCHAR) AS raw_period, '
        f'CAST("{value_column}" AS DOUBLE) AS gdp_eur FROM read_parquet(?)',
        [info.path],
    ).fetchdf()
    frame["quarter"] = frame["raw_period"].map(canonical_quarter)
    frame = frame.dropna(subset=["quarter", "gdp_eur"])
    quarterly = dict(zip(frame["quarter"], frame["gdp_eur"]))
    annual = {}
    frame["year"] = frame["quarter"].str[:4]
    for year, group in frame.groupby("year"):
        if group["quarter"].nunique() == 4:
            annual[year] = float(group["gdp_eur"].sum())
    return quarterly, annual


def load_mnb_period_averages(con, info):
    """MNB daily middle rates averaged per month/quarter/year."""
    empty = {"Havi": {}, "Negyedéves": {}, "Éves": {}}
    if not info.exists:
        return empty
    date_column = info.column("date")
    rate_column = info.column("eur_huf")
    if date_column is None or rate_column is None:
        return empty
    frame = _cursor(con).execute(
        f'SELECT CAST("{date_column}" AS VARCHAR) AS day, '
        f'CAST("{rate_column}" AS DOUBLE) AS eur_huf FROM read_parquet(?)',
        [info.path],
    ).fetchdf()
    frame["month"] = frame["day"].map(canonical_month)
    frame = frame.dropna(subset=["month", "eur_huf"])
    if frame.empty:
        return empty
    frame["quarter"] = frame["month"].map(
        lambda m: f"{m[:4]}-Q{(int(m[5:7]) - 1) // 3 + 1}")
    frame["year"] = frame["month"].str[:4]
    return {
        "Havi": frame.groupby("month")["eur_huf"].mean().to_dict(),
        "Negyedéves": frame.groupby("quarter")["eur_huf"].mean().to_dict(),
        "Éves": frame.groupby("year")["eur_huf"].mean().to_dict(),
    }


# ---------------------------------------------------------------------------
# Reference CSVs (deflator mappings, EBOPS hierarchy) - optional overrides
# ---------------------------------------------------------------------------

def load_reference_mappings(data_dir):
    """Read data/reference/*.csv mapping files if the data layer shipped any.

    Returns {"goods": {kn2: group}, "services": {category: group},
    "ebops_names": {code: name}, "ebops_partition": set(codes) or None}.
    Built-in mappings in src.reference are the fallback.
    """
    result = {"goods": {}, "services": {}, "services_quality": {},
              "ebops_names": {},
              "ebops_partition": None, "partner_names": {},
              "partner_kinds": {}, "ebops_annual": None,
              "partner_names_goods": {}, "partner_names_services": {},
              "partner_kinds_goods": {}, "partner_kinds_services": {},
              "partners_annual_cross": set(),
              "partners_quarterly": set()}
    for base in (os.path.join(data_dir, "reference"), "reference"):
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            if not name.endswith(".csv"):
                continue
            path = os.path.join(base, name)
            try:
                with open(path, encoding="utf-8-sig", newline="") as fh:
                    rows = list(csv.DictReader(fh))
            except OSError:
                continue
            if not rows:
                continue
            fields = {f.lower(): f for f in rows[0] if f}
            lowered_name = name.lower()
            if "ebops" in lowered_name and "deflator" not in lowered_name:
                code_f = fields.get("code") or fields.get("category")
                name_f = (fields.get("name_hu") or fields.get("name")
                          or fields.get("label"))
                part_f = fields.get("partition") or fields.get("in_partition")
                annual_f = fields.get("in_annual_cross")
                partition, annual = set(), set()
                for row in rows:
                    if code_f and row.get(code_f):
                        code = str(row[code_f]).strip()
                        if name_f and row.get(name_f):
                            result["ebops_names"][code] = str(row[name_f]).strip()
                        if part_f and str(row.get(part_f)).strip().lower() in (
                                "1", "true", "yes", "igen"):
                            partition.add(code)
                        if annual_f and str(row.get(annual_f)).strip() == "1":
                            annual.add(code)
                if partition:
                    result["ebops_partition"] = partition
                if annual:
                    result["ebops_annual"] = annual
            elif lowered_name.startswith("partners"):
                # Keep goods/services partner tables separate: the
                # same code can carry different names/kinds per
                # domain, and merging them overwrote aliases
                # (audit C1).  Combined dicts remain for display
                # fallback only (first writer wins).
                domain = ("services" if "services" in lowered_name
                          else "goods")
                code_f = fields.get("partner_code") or fields.get("code")
                name_f = fields.get("name_hu") or fields.get("name")
                kind_f = fields.get("kind")
                for row in rows:
                    if code_f and row.get(code_f):
                        code = str(row[code_f]).strip()
                        if name_f and row.get(name_f):
                            name = str(row[name_f]).strip()
                            result[f"partner_names_{domain}"][code] = name
                            result["partner_names"].setdefault(code, name)
                        if kind_f and row.get(kind_f):
                            kind = str(row[kind_f]).strip()
                            result[f"partner_kinds_{domain}"][code] = kind
                            result["partner_kinds"].setdefault(code, kind)
                        if str(row.get(fields.get("in_annual_cross"),
                                       "")).strip() == "1":
                            result["partners_annual_cross"].add(code)
                        if str(row.get(fields.get("in_quarterly"),
                                       "")).strip() == "1":
                            result["partners_quarterly"].add(code)
            elif any(key in lowered_name for key in ("sitc", "ke_", "goods")) \
                    and "deflat" in lowered_name or "sitc" in lowered_name:
                key_f = fields.get("kn2") or fields.get("product") or fields.get("code")
                val_f = (fields.get("sitc") or fields.get("group")
                         or fields.get("index_group") or fields.get("subgroup"))
                if key_f and val_f:
                    for row in rows:
                        if row.get(key_f) and row.get(val_f):
                            result["goods"][str(row[key_f]).strip().zfill(2)] = \
                                str(row[val_f]).strip()
            elif "sg" in lowered_name or "services" in lowered_name:
                key_f = fields.get("ebops") or fields.get("category") or fields.get("code")
                val_f = (fields.get("sg") or fields.get("group")
                         or fields.get("index_group") or fields.get("sector"))
                scope_f = fields.get("scope")
                fallback_f = fields.get("sg_fallback")
                quality_f = fields.get("quality")
                if key_f and val_f:
                    for row in rows:
                        if row.get(key_f) and row.get(val_f):
                            scope = (str(row[scope_f]).strip()
                                     if scope_f and row.get(scope_f)
                                     else "")
                            def scoped(raw):
                                raw = str(raw).strip()
                                return f"{scope}:{raw}" if scope else raw
                            # (primary, sg_fallback): the fallback
                            # index is used when the primary series
                            # does not exist yet for a period (e.g.
                            # tourism I only from 2016, personal
                            # services 59 -> J before 2016); it was
                            # previously read nowhere (audit M6).
                            fallback = (scoped(row[fallback_f])
                                        if fallback_f
                                        and row.get(fallback_f)
                                        else scoped("TOTAL"))
                            code = str(row[key_f]).strip()
                            result["services"][code] = (
                                scoped(row[val_f]), fallback)
                            if quality_f and row.get(quality_f):
                                result["services_quality"][code] = str(
                                    row[quality_f]).strip()
    return result


# ---------------------------------------------------------------------------
# Deflation (constant prices at a COMMON base quarter, FX-adjusted)
# ---------------------------------------------------------------------------

def quarter_months(quarter):
    """'2026-Q2' -> ['2026-04', '2026-05', '2026-06']."""
    year, q = int(quarter[:4]), int(quarter[-1])
    return [f"{year}-{m:02d}" for m in range(3 * q - 2, 3 * q + 1)]


def common_constant_price_base(goods_indices, services_indices):
    """Latest quarter observed in BOTH deflators (Márton 2026-12-13).

    Goods KE is monthly (frontier e.g. 2026-10), services SG is
    quarterly (frontier e.g. 2026-Q2). Expressing each domain at its
    own frontier mixed two price bases in the Együtt sums and
    confused readers, so constant prices now use ONE base quarter
    for both domains: the latest quarter whose three KE months are
    all observed AND whose SG quarter is observed. The base
    advances only when both deflators have the new quarter; neither
    domain ever runs ahead. Returns 'YYYY-Qn' or None.
    """
    if goods_indices is None or services_indices is None:
        return None
    goods_months = set(goods_indices["period"].unique())
    services_quarters = sorted(services_indices["period"].unique())
    for quarter in reversed(services_quarters):
        if all(m in goods_months for m in quarter_months(quarter)):
            return quarter
    return None


class Deflator:
    """Constant-price conversion from a chained index frame.

    Base period = the common base quarter shared by goods and
    services (see common_constant_price_base); for goods the base
    level is the base quarter's average monthly index and the base
    FX rate the quarter-average MNB rate, so monthly values are
    expressed in base-quarter prices. Trade periods beyond the
    index FRONTIER (not beyond the base) carry the last index and
    are flagged provisional; periods after the base quarter but
    with an observed index deflate exactly and are not provisional.
    Group resolution: explicit mapping (reference CSV or built-in),
    then exact group-code match, then the total index.
    """

    def __init__(self, indices, mapping, fx_averages=None, native_frequency="Havi",
                 base_level_overrides=None, base_fx_override=None,
                 base_label_period=None, base_label_frequency=None,
                 provisional_periods=None, base_period_override=None):
        self.indices = indices
        # Mapping values are a group code or (primary, fallback):
        # the fallback index (sg_fallback in the reference table) is
        # used for periods where the primary series does not exist
        # yet, before the total index (audit M6).
        self.mapping = {}
        self._fallback_by_key = {}
        for key, value in (mapping or {}).items():
            if isinstance(value, (tuple, list)):
                self.mapping[str(key)] = str(value[0])
                if len(value) > 1 and value[1]:
                    self._fallback_by_key[str(key)] = str(value[1])
            elif value:
                self.mapping[str(key)] = str(value)
        self.fx = fx_averages or {}
        # {(flow_or_None, group): level} replacing the base-period level,
        # e.g. annual-average indices expressed at latest-quarter prices.
        self.base_level_overrides = base_level_overrides or {}
        self.base_fx_override = base_fx_override
        self.base_label_period = base_label_period
        self.base_label_frequency = base_label_frequency
        self.provisional_periods = set(provisional_periods or ())
        self.native_frequency = native_frequency
        self.periods = sorted(indices["period"].unique()) if indices is not None else []
        self.frontier_period = self.periods[-1] if self.periods else None
        self.base_period = (base_period_override
                            if base_period_override in self.periods
                            else self.frontier_period)
        self._lookup = {}
        if indices is not None:
            for row in indices.itertuples(index=False):
                flow = None if pd.isna(row.flow) else int(row.flow)
                self._lookup[(row.period, flow, str(row.group))] = float(row.level)
        self.groups = sorted({str(g) for g in indices["group"]}) if indices is not None else []
        self._total_group = self._find_total_group()

    def _find_total_group(self):
        for candidate in ("TOTAL", "total", "Összesen", "OSSZESEN", "S"):
            if candidate in self.groups:
                return candidate
        for group in self.groups:
            if group.upper().endswith(":TOTAL") or "összesen" in group.lower():
                return group
        return self.groups[0] if len(self.groups) == 1 else None

    def _resolve_group(self, mapped):
        if mapped is None:
            return None
        mapped = str(mapped)
        if mapped in self.groups:
            return mapped
        # Scoped index groups ("B-B:62") vs unscoped mapping ("62").
        for group in self.groups:
            if group.endswith(":" + mapped):
                return group
        return None

    def group_for(self, key):
        resolved = self._resolve_group(self.mapping.get(str(key)))
        if resolved is not None:
            return resolved
        if str(key) in self.groups:
            return str(key)
        return self._total_group

    def fallback_group_for(self, key):
        return self._resolve_group(self._fallback_by_key.get(str(key)))

    def _base_level(self, flow, group):
        for flow_key in (flow, None):
            level = self.base_level_overrides.get((flow_key, group))
            if level:
                return level
        return self._level(self.base_period, flow, group)

    def _level(self, period, flow, group):
        if group is None:
            return None
        for flow_key in (flow, None):
            level = self._lookup.get((period, flow_key, group))
            if level:
                return level
        return None

    def factor(self, period, flow, key):
        """Multiplier converting current EUR to base-period prices.

        Returns (factor, provisional). Periods before the index start
        return (nan, False) - no silent extrapolation backwards.
        """
        factor, provisional, _fallback = self.factor_detail(
            period, flow, key)
        return factor, provisional

    def factor_detail(self, period, flow, key):
        """(factor, provisional, fallback_used).

        Resolution order: mapped primary group, the reference
        table's sg_fallback group, then the total index.  A period
        where the primary series does not exist yet (e.g. SG
        tourism before 2016) therefore uses its documented
        fallback, flagged via fallback_used (audit M6).
        """
        if not self.periods or period < self.periods[0]:
            return float("nan"), False, False
        provisional = period > self.frontier_period or period in self.provisional_periods
        index_period = self.frontier_period if period > self.frontier_period else period
        group = self.group_for(key)
        level_t = self._level(index_period, flow, group)
        level_base = self._base_level(flow, group)
        fallback_used = False
        if not level_t or not level_base:
            fallback = self.fallback_group_for(key)
            if fallback is not None and fallback != group:
                level_t = self._level(index_period, flow, fallback)
                level_base = self._base_level(flow, fallback)
                fallback_used = bool(level_t and level_base)
        if not level_t or not level_base:
            # Fall back to the total index for this group/period.
            level_t = self._level(index_period, flow, self._total_group)
            level_base = self._base_level(flow, self._total_group)
            fallback_used = bool(level_t and level_base)
        if not level_t or not level_base:
            return float("nan"), provisional, fallback_used
        factor = level_base / level_t
        fx_t = self.fx.get(period)
        fx_base = self.base_fx_override or self.fx.get(self.base_period)
        if fx_t and fx_base and not provisional:
            factor *= fx_t / fx_base
        elif fx_base and provisional:
            # Index carried; FX at base so the carried value stays at
            # base-period prices until the real index lands.
            factor *= 1.0
        return factor, provisional, fallback_used

    def factors_frame(self, periods, keys):
        """Factor table for DuckDB native-grain deflation.

        One row per (period, flow, key): key is the product/category
        code itself (plus "TOTAL"), so each key's primary/fallback
        index resolution -- e.g. personal services 59 -> J before
        2016 -- is preserved.  Rows whose factor is NaN are omitted,
        so the slice query's LEFT JOIN reports them as missing
        instead of silently summing a partial group.  Also returns
        the {key: key} map for the SQL CASE (identity by design).
        """
        all_keys = sorted({str(k) for k in (keys or ())} | {"TOTAL"})
        rows = []
        for period in periods:
            for flow in (1, 2):
                for key in all_keys:
                    factor, provisional = self.factor(period, flow, key)
                    if factor != factor:  # NaN
                        continue
                    rows.append((str(period), flow, key,
                                 float(factor), bool(provisional)))
        frame = pd.DataFrame(
            rows, columns=["dperiod", "dflow", "dgrp", "factor",
                           "provisional"])
        return frame, {key: key for key in all_keys}

    def apply(self, frame, period_column, key_column=None):
        """Add value_const + provisional columns to an aggregated slice."""
        result = frame.copy()
        factors, flags = [], []
        for row in result.itertuples(index=False):
            row_dict = row._asdict()
            key = row_dict.get(key_column) if key_column else None
            factor, provisional = self.factor(
                row_dict[period_column], int(row_dict["flow"]), key)
            factors.append(factor)
            flags.append(provisional)
        result["value_eur"] = result["value_eur"] * pd.Series(
            factors, index=result.index)
        result["provisional"] = flags
        return result


def goods_deflator(indices, mappings, fx_averages,
                   common_base_quarter=None, fx_quarterly=None):
    """Monthly KE deflator at the common base quarter's prices.

    Base level per flow/group = average of the base quarter's three
    monthly KE levels; base FX = MNB average over the base quarter.
    Without a common base (services index missing) it falls back to
    the KE frontier month, the pre-2026-12-13 behaviour.
    """
    mapping = dict(KN2_TO_SITC_SUBGROUP)
    mapping.update(mappings.get("goods", {}))
    overrides, base_fx, label_period, label_freq = {}, None, None, None
    if common_base_quarter and indices is not None:
        months = quarter_months(common_base_quarter)
        base_rows = indices[indices["period"].isin(months)]
        if sorted(base_rows["period"].unique()) == months:
            for (flow, group), rows in base_rows.groupby(
                    ["flow", "group"], dropna=False):
                overrides[(None if pd.isna(flow) else int(flow),
                           str(group))] = float(rows["level"].mean())
            base_fx = (fx_quarterly or {}).get(common_base_quarter)
            label_period, label_freq = common_base_quarter, "Negyedéves"
    return Deflator(indices, mapping, fx_averages, native_frequency="Havi",
                    base_level_overrides=overrides or None,
                    base_fx_override=base_fx,
                    base_label_period=label_period,
                    base_label_frequency=label_freq)


def services_deflator(indices, mappings, fx_averages,
                      common_base_quarter=None):
    """Quarterly SG deflator at the common base quarter's prices.

    The base quarter may precede the SG frontier (when KE has not
    completed that quarter yet); quarters after the base with an
    observed SG index deflate exactly, only quarters beyond the SG
    frontier are provisional carry-last.
    """
    mapping = {k: v for k, v in EBOPS_TO_SG_INDEX.items() if v}
    mapping.update(mappings.get("services", {}))
    return Deflator(indices, mapping, fx_averages,
                    native_frequency="Negyedéves",
                    base_period_override=common_base_quarter,
                    base_label_period=common_base_quarter,
                    base_label_frequency="Negyedéves"
                    if common_base_quarter else None)
