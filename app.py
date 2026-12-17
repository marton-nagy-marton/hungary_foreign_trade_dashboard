# -*- coding: utf-8 -*-
"""Magyar külkereskedelem — vezető dashboard. Minden felhasználói szöveg magyarul.

A források és módszerek részletei a Módszertan oldalon szerepelnek.
Az adatréteg (src/data_access.py) csak aggregált szeleteket tölt be;
a teljes termékállomány sosem kerül a memóriába egyben.
"""
import html
import io
import json
import os
import re
import sys

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.colors import sample_colorscale
from plotly.subplots import make_subplots

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from src import data_access as da  # noqa: E402
from src.datasets import WINDOW_LAG_DAYS  # noqa: E402
from src.analysis import (  # noqa: E402
    DOMAINS,
    VALUE_CONSTANT,
    VALUE_CURRENT,
    VALUE_GDP,
    VALUE_SHARE,
    allowed_frequencies,
    allowed_value_types,
    availability_table_rows,
    balance_price_phrase,
    build_methodology_changes,
    combined_banner_hu,
    constant_price_label,
    methodology_change_notes,
    like_for_like_previous,
    month_to_period,
    period_label_hu,
    period_label_long_hu,
    previous_year_period,
    provisional_warning_hu,
    quarter_to_period,
    segment_range_text,
    segment_source_label,
    rank_color_map,
    value_type_phrase,
)
from src.overview import (  # noqa: E402
    eu_zone,
    flow_totals,
    kpi_summary,
    ranked_bar_colors,
    ranked_items,
)
from src.product_taxonomy import (  # noqa: E402
    KN2_PRODUCT_EXAMPLES,
    TAXONOMY_LEVELS,
    normalize_taxonomy_level,
    product_categories,
    product_category_names,
    product_codes_for_categories,
    remap_product_categories,
)
from src.reference import (  # noqa: E402
    AGGREGATES,
    COUNTRY_NAMES,
    EU_MEMBERS_HU_NELKUL,
    EU_SPECIAL_PARTNER_CODES,
    NON_EU_SPECIAL_PARTNER_CODES,
    PARTNER_CODES,
    SERVICES_PUBLISHED_AGGREGATES,
    SERVICES_RESIDUAL_NAMES,
    SERVICES_SUMMED_AGGREGATES,
    SPECIAL_PARTNER_CODES,
    SPECIAL_PARTNER_NAMES,
    aggregate_partner_codes,
    combine_partner_terms,
    partner_display_name,
    partner_name_to_codes,
    services_aggregate_covers_code,
    services_aggregate_union_terms,
)
from src.service_taxonomy import (  # noqa: E402
    SERVICE_CATEGORY_EXAMPLES,
    normalize_service_selection,
    service_categories,
    service_category_names,
    service_codes_for_categories,
)
from src.ui_state import (  # noqa: E402
    GOODS_LEVELS,
    convert_category_for_domain,
    gdp_missing_periods,
    goods_level_for,
    normalize_goods_level,
    parse_pooled_category,
    pooled_category_label,
    pooled_category_options,
    reconcile_period_range,
    reconcile_selection,
    reconcile_single,
    ensure_distinct_pair,
    reconcile_value_type,
    remap_goods_selection,
    remap_pooled_selection,
    remap_service_selection,
    selection_reset_to_default,
    value_type_options,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")

PAGES = [
    "Áttekintés",
    "Földrajzi bontás",
    "Kategóriabontás",
    "Összehasonlítás",
    "Lekérdezés",
    "Módszertan",
]

# Goods categorisation level (sidebar reassigns these each run).
# Services have no level: always the 13 detailed categories.
GOODS_LEVEL = "Részletes szint"
PRODUCT_LEVEL = goods_level_for(GOODS_LEVEL)

EGYEB_SZIN = "#9E9E9E"
EGYEB_NEV = "Egyéb"
# Display choice (not data): overview rankings show this many
# entries plus the remainder; titles derive from the same constant.
RANKING_LIMIT = 10
REMAINDER_LABELS = ("Egyéb", "Egyéb / meg nem nevezett")
BETUTIPUS = "Georgia, 'Times New Roman', Times, serif"


def viridis_szinek(n, max_position=1.0):
    """Return n colors evenly sampled across the FULL Viridis palette.

    Sampling always spans purple (0.0) to yellow (1.0) so categories
    are as distinguishable as possible; segment borders and dark
    inside labels keep the yellow end readable on white.
    """
    if n <= 0:
        return []
    pozicio = [0.0] if n == 1 else [
        max_position * i / (n - 1) for i in range(n)]
    szinek = []
    for s in sample_colorscale("Viridis", pozicio):
        r, g, b = (int(float(x)) for x in re.findall(r"[\d.]+", s)[:3])
        szinek.append(f"#{r:02X}{g:02X}{b:02X}")
    return szinek


OVERVIEW_VIRIDIS = viridis_szinek(10)
OVERVIEW_CHART_HEIGHT = 420
BREAKDOWN_VIRIDIS = viridis_szinek(10)
# Balance line colour everywhere (yellow): the same on the single-domain
# trade chart and on the pooled Együtt chart.
BALANCE_COLOR = viridis_szinek(100)[92]


def szoveg_szin(hex_szin):
    """Fekete vagy feher felirat a háttér világossága szerint."""
    r, g, b = (int(hex_szin[i:i + 2], 16) for i in (1, 3, 5))
    return "#1A1A1A" if 0.299 * r + 0.587 * g + 0.114 * b > 110 else "white"


st.set_page_config(
    page_title="Hazai külkereskedelem", layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    html, body, .stApp, .stMarkdown, [data-testid="stSidebar"], input, textarea, button, label, p, li, td, th {font-family: Georgia, 'Times New Roman', Times, serif;}
    .focim, .alcim, .kpi-kartya, .lista-kartya, .szakasz-cim, .leiras, .abra-cim, .abra-legenda {font-family: Georgia, 'Times New Roman', Times, serif;}
    .abra-cim {font-size: 17px; font-weight: 700; color: #0B2C4A; margin: 6px 0 4px 0;}
    .abra-magyarazat {font-size: 12px; color: #5A6B7C; margin: 0 0 6px 0;}
    .abra-legenda {display: flex; flex-wrap: wrap; gap: 4px 16px; margin: 0 0 8px 0; font-size: 13px; color: #1A1A1A;}
    .abra-legenda-elem {display: inline-flex; align-items: center; white-space: nowrap; max-width: 100%; overflow: hidden; text-overflow: ellipsis;}
    .abra-legenda-minta {width: 12px; height: 12px; border-radius: 2px; margin-right: 6px; display: inline-block;}
    .abra-legenda-vonal {width: 18px; height: 0; margin-right: 6px; display: inline-block; border-top: 3px solid;}
    .abra-legenda-apro {display: flex; flex-wrap: wrap; gap: 3px 8px; margin: 0 0 4px 0; font-size: 10px; color: #1A1A1A;}
    .abra-legenda-apro .abra-legenda-elem {flex: 0 0 calc(50% - 8px); min-width: 0; white-space: nowrap; overflow: hidden;}
    .abra-legenda-apro .abra-legenda-minta {flex: 0 0 12px;}
    .abra-legenda-nev {display: inline-block; min-width: 0; overflow: hidden; text-overflow: ellipsis; vertical-align: bottom;}
    .overview-chart-head {height: 140px; box-sizing: border-box;}
    .breakdown-chart-head {min-height: 118px; box-sizing: border-box;}
    .overview-chart-head .abra-cim {font-size: 12px; line-height: 1.1; margin: 0 0 3px 0;}
    .overview-chart-head .abra-magyarazat {font-size: 10px; line-height: 1.15; margin-bottom: 3px;}
    .overview-chart-head .abra-legenda,
    .overview-chart-head .abra-legenda-apro {margin-bottom: 0;}
    @media (min-width: 1600px) {.overview-chart-head {height: 118px;}}
    @media (max-width: 900px) {
      .focim {font-size: 24px;}
      .kpi-ertek {font-size: 21px;}
      .kpi-kartya {padding: 12px 12px 10px 12px;}
      .abra-cim {font-size: 15px;}
      .overview-chart-head {height: auto; min-height: 0;}
      .figyelmeztetes-blokk {padding: 10px 12px 6px 12px;}
    }
    .sor-tavolsag {height: 18px;}
    .focim {font-size: 30px; font-weight: 800; color: #0B2C4A; margin-bottom: 0;}
    .alcim {font-size: 14px; color: #5A6B7C; margin-top: 4px; margin-bottom: 14px;}
    .kpi-kartya {background: #FFFFFF; border: 1px solid #E3E8EE; border-radius: 14px; padding: 16px 16px 12px 16px; box-shadow: 0 1px 4px rgba(0,0,0,0.06);}
    .kpi-cim {font-size: 13px; color: #5A6B7C; font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em;}
    .kpi-ertek {font-size: 26px; font-weight: 800; color: #0B2C4A; margin: 6px 0 2px 0;}
    .kpi-delta {font-size: 13px; font-weight: 600;}
    .kpi-delta-poz {color: #1B7A4D;}
    .kpi-delta-neg {color: #B42318;}
    .kpi-delta-null {color: #5A6B7C;}
    .kpi-al {font-size: 12px; color: #5A6B7C;}
    .kpi-kartya-compact {padding: 12px 10px 10px;}
    .kpi-kartya-compact .kpi-cim {font-size: 11px;}
    .kpi-kartya-compact .kpi-ertek {font-size: 20px;}
    .kpi-kartya-compact .kpi-delta {font-size: 11px;}
    .sidebar-data-note {font-size: 11px !important; color: #5A6B7C; margin: -8px 0 0 0;}
    .sidebar-availability {font-size: 11px; color: #5A6B7C; line-height: 1.5;}
    .sidebar-source {font-size: 14px; color: #5A6B7C;}
    .abra-labjegyzet {font-size: 11px; color: #5A6B7C; line-height: 1.45; margin: 2px 0 10px 0;}
    .gorgetheto-tabla {overflow-x: auto; max-width: 100%; margin-bottom: 12px; border: 1px solid #E3E8EE; border-radius: 8px;}
    .gorgetheto-tabla table {border-collapse: collapse; min-width: 760px; width: max-content; max-width: none; font-size: 13px;}
    .gorgetheto-tabla th {background: #F2F5F8; color: #0B2C4A; text-align: left; padding: 8px 12px; border-bottom: 1px solid #E3E8EE; white-space: nowrap;}
    .gorgetheto-tabla td {padding: 7px 12px; border-bottom: 1px solid #EEF1F4; vertical-align: top; min-width: 150px;}
    .gorgetheto-tabla tr:last-child td {border-bottom: none;}
    .lista-kartya {background: #FFFFFF; border: 1px solid #E3E8EE; border-radius: 14px; padding: 14px 16px;}
    .lista-cim {font-size: 13px; font-weight: 700; color: #0B2C4A; margin-bottom: 8px;}
    .lista-sor {display: flex; justify-content: space-between; font-size: 13px; padding: 4px 0; border-bottom: 1px dashed #EEF1F4;}
    .lista-sor:last-child {border-bottom: none;}
    .lista-nev {color: #1A1A1A;}
    .lista-ertek {font-weight: 700; color: #0B2C4A; white-space: nowrap; margin-left: 12px;}
    .szakasz-cim {font-size: 18px; font-weight: 800; color: #0B2C4A; margin: 18px 0 6px 0;}
    .leiras {font-size: 13px; color: #5A6B7C; margin-bottom: 10px;}
    .figyelmeztetes-blokk {background: #FFF8E6; border: 1px solid #E8C96A; border-left: 5px solid #C79A1B; border-radius: 10px; padding: 12px 16px 8px 16px; margin-bottom: 16px;}
    .figyelmeztetes-cim {font-size: 13px; font-weight: 800; color: #6B5310; text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 6px;}
    .figyelmeztetes-blokk ul {margin: 0 0 6px 0; padding-left: 20px;}
    .figyelmeztetes-blokk li {font-size: 13px; color: #3D3413; margin-bottom: 4px;}
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------- Formázás ----------
def _hu_number(value, decimals=1):
    """Hungarian number: space thousands, comma decimal, no -0,0."""
    rounded = round(float(value), decimals)
    if rounded == 0:
        rounded = 0.0  # never render -0,0
    text = f"{rounded:,.{decimals}f}"
    return text.replace(",", " ").replace(".", ",")


def fmt_szam(v):
    if pd.isna(v):
        return "—"
    return _hu_number(v)


def fmt_osztas(v):
    if pd.isna(v):
        return "—"
    rounded = round(float(v), 1)
    if rounded == 0:
        rounded = 0.0
    text = f"{rounded:,.1f}".replace(",", " ")
    return text.rstrip("0").rstrip(".").replace(".", ",")


def fmt_eur(v):
    """Magyar formátum: Mrd € / M €, rounding-boundary safe.

    999,999,999 EUR is 1 000,0 M € at one decimal, so the unit is
    chosen AFTER rounding: it renders as 1,0 Mrd €.  Zero renders
    as 0,0 M € like every other KPI value, not a bare 0,0 €.
    """
    if pd.isna(v):
        return "—"
    av = abs(v)
    if av >= 999_950_000:
        return f"{fmt_szam(v / 1_000_000_000)} Mrd €"
    if av >= 999_950:
        return f"{fmt_szam(v / 1_000_000)} M €"
    if av >= 999.95:
        return f"{fmt_szam(v / 1_000)} E €"
    if av == 0:
        return "0,0 M €"
    return f"{fmt_szam(v)} €"


def fmt_eur_signed(v):
    """EUR change with explicit sign (colour alone is not enough)."""
    if pd.isna(v):
        return "—"
    return ("+" if float(v) >= 50_000 else "") + fmt_eur(v)


def fmt_szazalek(v):
    if pd.isna(v):
        return "—"
    return f"{_hu_number(v)} %"


def fmt_delta_szazalek(v):
    if pd.isna(v):
        return "—"
    rounded = round(float(v), 1)
    elojel = "+" if rounded >= 0 else ""
    return f"{elojel}{_hu_number(v)} %"


def fmt_delta_pp(v):
    if pd.isna(v):
        return "—"
    rounded = round(float(v), 1)
    elojel = "+" if rounded >= 0 else ""
    return f"{elojel}{_hu_number(v)} százalékpont"


def abra_plotly(fig, key=None):
    """Render a Plotly chart with a transparent canvas to match the page theme."""
    fig.update_layout(
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
    )
    st.plotly_chart(fig, width="stretch", key=key, theme="streamlit",
                    config={"displayModeBar": False})


def methodology_footnote(domain, periods, bontas):
    """Methodology-change footnotes under a chart (never on it)."""
    for note in methodology_change_notes(
            domain, periods, bontas,
            changes=METHODOLOGY_CHANGES_DERIVED):
        st.markdown(
            f'<div class="abra-labjegyzet">{html.escape(note)}</div>',
            unsafe_allow_html=True)


def render_scrollable_table(frame, max_height=None):
    """HTML table in a horizontally scrollable wrapper.

    Wide methodology tables (long source notes, examples) must stay
    fully readable: the wrapper scrolls sideways instead of
    squeezing or clipping columns.
    """
    header = "".join(f"<th>{html.escape(str(column))}</th>"
                     for column in frame.columns)
    rows = []
    for record in frame.itertuples(index=False):
        rows.append("<tr>" + "".join(
            f"<td>{html.escape(str(value))}</td>" for value in record)
            + "</tr>")
    style = (f' style="max-height:{max_height}px; overflow-y:auto;"'
             if max_height else "")
    st.markdown(
        f'<div class="gorgetheto-tabla"{style}><table>'
        f"<thead><tr>{header}</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>",
        unsafe_allow_html=True)


EXCEL_MAX_ROWS = 1_048_576
QUERY_ROW_CAP = 200_000


def excel_fajl_adatok(sheets):
    """Excel workbook from {sheet_name: (header_lines, dataframe)}.

    Header rows state the value type and period above the table, so
    the meaning of the numbers travels with the export.  The header
    row is frozen and filtered, columns are sized to their content,
    and a sheet that would exceed Excel's row limit raises instead
    of producing a corrupt file (audit H2).
    """
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for sheet_name, (header_lines, dataframe) in sheets.items():
            start_row = len(header_lines) + 1
            if len(dataframe) + start_row + 1 > EXCEL_MAX_ROWS:
                raise ValueError(
                    f"A táblázat {len(dataframe)} soros, ami meghaladja "
                    f"az Excel {EXCEL_MAX_ROWS} soros korlátját. "
                    "Szűkítse a lekérdezést.")
            dataframe.to_excel(
                writer, index=False, sheet_name=sheet_name,
                startrow=start_row,
            )
            worksheet = writer.sheets[sheet_name]
            for row_index, line in enumerate(header_lines, start=1):
                worksheet.cell(row=row_index, column=1, value=line)
            header_row = start_row + 1
            worksheet.freeze_panes = worksheet.cell(
                row=header_row + 1, column=1).coordinate
            if len(dataframe):
                worksheet.auto_filter.ref = (
                    f"A{header_row}:"
                    f"{worksheet.cell(row=header_row, column=len(dataframe.columns)).coordinate[:-len(str(header_row))]}"
                    f"{header_row + len(dataframe)}")
            for column_index, column in enumerate(
                    dataframe.columns, start=1):
                sample = dataframe[column].astype(str).head(200)
                width = max([len(str(column))]
                            + [len(value) for value in sample])
                worksheet.column_dimensions[
                    worksheet.cell(row=1, column=column_index)
                    .column_letter].width = min(max(width + 2, 10), 42)
            worksheet.sheet_properties.pageSetUpPr.fitToPage = True
    return buffer.getvalue()


def delta_osztaly(v):
    if pd.isna(v) or v == 0:
        return "kpi-delta-null"
    return "kpi-delta-poz" if v > 0 else "kpi-delta-neg"


def idoszak_cimke(period, bontas):
    return period_label_hu(period, bontas)


# ---------- Adatkatalógus és metaadatok ----------
@st.cache_resource(show_spinner=False)
def duckdb_con():
    return da.connect(memory_limit="256MB", threads=2)


def _marginal_periods(con, info, kind, marginal):
    """Canonical periods present for one services marginal."""
    period_column = info.column("period")
    partner_column = info.column("partner")
    category_column = info.column("category")
    if not info.exists or period_column is None:
        return []
    where = ""
    if partner_column and category_column:
        if marginal == "category":
            where = f'WHERE "{partner_column}" IS NULL'
        elif marginal == "partner":
            where = f'WHERE "{category_column}" IS NULL'
    rows = da._cursor(con).execute(
        f'SELECT DISTINCT CAST("{period_column}" AS VARCHAR) '
        f"FROM read_parquet(?) {where}",
        [info.path],
    ).fetchall()
    canonical = da.canonical_quarter if kind == "quarter" else da.canonical_year
    return sorted({canonical(row[0]) for row in rows if canonical(row[0])})


@st.cache_data(ttl=60, show_spinner=False)
def load_catalog():
    """Dataset discovery + small metadata; vintage re-read every minute.

    Slice caches below are keyed by the per-dataset version stamps in
    this catalog, so a new commit for one dataset invalidates only the
    views depending on it.
    """
    con = duckdb_con()
    infos = da.discover_datasets(con, DATA_DIR)
    catalog = {"infos": {}, "stamps": {}}
    for dataset_id, info in infos.items():
        catalog["infos"][dataset_id] = {
            "path": info.path, "columns": info.columns,
            "vintage": info.vintage,
            "exists": info.exists, "stamp": info.version_stamp,
            "reference_stamp": info.reference_stamp,
        }
        catalog["stamps"][dataset_id] = info.version_stamp

    goods = infos["goods_monthly"]
    catalog["months"] = sorted(da.goods_month_map(con, goods).values()) \
        if goods.exists else []
    catalog["goods_partners"] = da.goods_partners(con, goods) if goods.exists else []

    services_q = infos["services_quarterly"]
    catalog["services_quarters_category"] = _marginal_periods(
        con, services_q, "quarter", "category")
    catalog["services_quarters_partner"] = _marginal_periods(
        con, services_q, "quarter", "partner")
    catalog["services_partners_q"] = da.services_partners(con, services_q) \
        if services_q.exists else []
    catalog["services_categories_q"] = da.services_categories(con, services_q) \
        if services_q.exists else []

    services_a = infos["services_annual_cross"]
    catalog["services_years"] = sorted(
        da.services_year_map(con, services_a).values()) if services_a.exists else []
    catalog["services_partners_a"] = da.services_partners(con, services_a) \
        if services_a.exists else []
    catalog["services_categories_a"] = da.services_categories(con, services_a) \
        if services_a.exists else []

    catalog["gdp_quarterly"], catalog["gdp_annual"] = da.load_gdp(
        con, infos["gdp_quarterly"])
    catalog["fx"] = da.load_mnb_period_averages(con, infos["mnb_eur_huf"])
    catalog["indices_goods"] = da.load_price_indices(
        con, infos["price_goods_ke"], "Havi")
    catalog["indices_services"] = da.load_price_indices(
        con, infos["price_services_sg"], "Negyedéves")
    catalog["mappings"] = da.load_reference_mappings(DATA_DIR)
    return catalog


CATALOG = load_catalog()


def dataset_info(dataset_id):
    raw = CATALOG["infos"][dataset_id]
    return da.DatasetInfo(
        dataset_id=dataset_id, path=raw["path"], columns=raw["columns"],
        vintage=raw["vintage"],
        reference_stamp=raw.get("reference_stamp", ""),
    )


def stamp(dataset_id):
    return CATALOG["stamps"][dataset_id]


MONTHS = CATALOG["months"]
SERVICES_QUARTERS = CATALOG["services_quarters_category"]
SERVICES_YEARS = CATALOG["services_years"]
HAS_SERVICES = bool(SERVICES_QUARTERS or SERVICES_YEARS)
HAS_GOODS_DEFLATOR = CATALOG["indices_goods"] is not None and len(CATALOG["indices_goods"]) > 0
HAS_SERVICES_DEFLATOR = CATALOG["indices_services"] is not None and len(CATALOG["indices_services"]) > 0
HAS_GDP = bool(CATALOG["gdp_quarterly"])
# ONE constant-price base quarter for goods AND services: the latest
# quarter observed in both deflators (KE monthly frontier 2026-10 vs
# SG quarterly frontier 2026-Q2 otherwise mixed two price bases in
# Együtt sums). Advances only when both deflators have the quarter.
COMMON_BASE_QUARTER = da.common_constant_price_base(
    CATALOG["indices_goods"], CATALOG["indices_services"])


# ---------- Láncolt források metaadatai (szövegek alapja) ----------
# Every data-dependent year/period/percentage in the dashboard texts
# is derived from these files (chain-validation metadata written by
# the chaining scripts + per-dataset vintage), never hardcoded: a
# re-chain or a new vintage updates methodology, warnings, footnotes
# and source labels by itself.
def _load_chain_metadata():
    metadata = {}
    for key, filename in (("goods", "kn_chain_validation.json"),
                          ("services", "services_chain_validation.json")):
        path = os.path.join(DATA_DIR, "reference", filename)
        try:
            with open(path, encoding="utf-8") as handle:
                metadata[key] = json.load(handle)
        except (OSError, ValueError):
            metadata[key] = {}
    return metadata


CHAIN_METADATA = _load_chain_metadata()


def _segments(metadata_key, period_key):
    segments = []
    for segment in CHAIN_METADATA.get(metadata_key, {}).get("segments", []):
        if period_key in segment:
            start, end = segment[period_key]
            segments.append((segment["cube"], str(start),
                             None if end == "latest" else str(end)))
    return segments


GOODS_SEGMENTS = _segments("goods", "months")
SERVICES_PARTNER_SEGMENTS = _segments("services", "quarters")
SERVICES_ANNUAL_SEGMENTS = _segments("services", "years")
METHODOLOGY_CHANGES_DERIVED = build_methodology_changes(
    GOODS_SEGMENTS, SERVICES_PARTNER_SEGMENTS,
    SERVICES_ANNUAL_SEGMENTS) or None


def _overlap_total_rel_diff(metadata_key, label_prefix):
    for comparison in CHAIN_METADATA.get(metadata_key, {}).get(
            "comparisons", []):
        if comparison.get("label", "").startswith(label_prefix) and \
                comparison["label"].endswith(" total"):
            return comparison.get("total_rel_diff")
    return None


def _percent_text(rel_diff):
    if rel_diff is None:
        return None
    return _hu_number(abs(rel_diff) * 100)


def _lag_days_text(dataset_id):
    """Typical release lag in days, from the update gate windows."""
    low, high = WINDOW_LAG_DAYS[dataset_id]
    return str(int(round((low + high) / 2 / 5.0)) * 5)


def _no_proxy_service_examples(limit=4):
    """Service categories without an SG proxy, from the mapping
    table (quality=no_proxy_total_fallback), for methodology text."""
    import csv as _csv
    path = os.path.join(DATA_DIR, "reference",
                        "deflator_services_sg_mapping.csv")
    names = service_category_names()
    examples = []
    try:
        with open(path, encoding="utf-8") as handle:
            for row in _csv.DictReader(handle):
                if row.get("quality") == "no_proxy_total_fallback" \
                        and row.get("ebops") in names:
                    examples.append(names[row["ebops"]].lower())
    except OSError:
        return ""
    return ", ".join(examples[:limit])


def _coverage(dataset_id):
    vintage = CATALOG["infos"][dataset_id]["vintage"] or {}
    return vintage.get("coverage_start"), vintage.get("coverage_end")


def complete_goods_periods(bontas):
    counts = {}
    for month in MONTHS:
        period = month_to_period(month, bontas)
        counts[period] = counts.get(period, 0) + 1
    expected = {"Havi": 1, "Negyedéves": 3, "Éves": 12}[bontas]
    return sorted(p for p, n in counts.items() if n >= expected)


def goods_period_options(bontas):
    return sorted({month_to_period(month, bontas) for month in MONTHS})


BREAKDOWN_PAGES = ("Földrajzi bontás", "Kategóriabontás",
                   "Összehasonlítás")


def services_total_years():
    """Annual overview years from the quarterly marginals (audit M3).

    The quarterly category marginal is complete from 2010, so the
    annual overview must not start at 2019 just because the annual
    partner x category cross does.  Includes the still-open final
    year (observed quarters only), like goods annual.
    """
    return sorted({quarter[:4] for quarter in SERVICES_QUARTERS})


def services_complete_years():
    counts = {}
    for quarter in SERVICES_QUARTERS:
        counts[quarter[:4]] = counts.get(quarter[:4], 0) + 1
    return sorted(year for year, n in counts.items() if n >= 4)


def period_options(domain, page, bontas):
    if domain == "Termékek":
        return goods_period_options(bontas)
    if domain == "Szolgáltatások":
        if bontas == "Negyedéves":
            return SERVICES_QUARTERS
        # Breakdown/comparison/query annual = partner x category
        # cross (2019+); overview annual = quarterly marginals.
        if page in BREAKDOWN_PAGES + ("Lekérdezés",) and SERVICES_YEARS:
            return SERVICES_YEARS
        return services_total_years()
    # Együtt: only common periods are ever offered for the headline.
    if bontas == "Negyedéves":
        common = set(complete_goods_periods("Negyedéves")) & set(SERVICES_QUARTERS)
        return sorted(common)
    if page in BREAKDOWN_PAGES + ("Lekérdezés",) and SERVICES_YEARS:
        return sorted(set(complete_goods_periods("Éves"))
                      & set(SERVICES_YEARS))
    # Annual overview: complete common years only -- goods Jan-Oct
    # and services Q1-Q3 coverage of the open year differ, so an
    # incomplete pooled year would mix coverages.
    return sorted(set(complete_goods_periods("Éves"))
                  & set(services_complete_years()))


def availability_ranges():
    ranges = {}
    if MONTHS:
        ranges["goods_monthly"] = (MONTHS[0], MONTHS[-1])
        quarters = complete_goods_periods("Negyedéves")
        years = complete_goods_periods("Éves")
        if quarters:
            ranges["goods_quarterly"] = (quarters[0], quarters[-1])
        if years:
            ranges["goods_annual"] = (years[0], years[-1])
    if SERVICES_QUARTERS:
        ranges["services_quarterly_category"] = (
            SERVICES_QUARTERS[0], SERVICES_QUARTERS[-1])
    partner_quarters = CATALOG["services_quarters_partner"]
    if partner_quarters:
        ranges["services_quarterly_partner"] = (
            partner_quarters[0], partner_quarters[-1])
    if SERVICES_YEARS:
        ranges["services_annual"] = (SERVICES_YEARS[0], SERVICES_YEARS[-1])
    overview_years = services_total_years()
    if overview_years:
        ranges["services_annual_overview"] = (
            overview_years[0], overview_years[-1])
    combined_q = period_options("Együtt", "Áttekintés", "Negyedéves")
    if combined_q:
        ranges["combined_quarterly"] = (combined_q[0], combined_q[-1])
    combined_y = period_options("Együtt", "Földrajzi bontás", "Éves")
    if combined_y:
        ranges["combined_annual"] = (combined_y[0], combined_y[-1])
    combined_overview_y = period_options("Együtt", "Áttekintés", "Éves")
    if combined_overview_y:
        ranges["combined_annual_overview"] = (
            combined_overview_y[0], combined_overview_y[-1])
    if CATALOG["gdp_quarterly"]:
        gdp_quarters = sorted(CATALOG["gdp_quarterly"])
        ranges["gdp_quarterly"] = (gdp_quarters[0], gdp_quarters[-1])
    if CATALOG["gdp_annual"]:
        gdp_years = sorted(CATALOG["gdp_annual"])
        ranges["gdp_annual"] = (gdp_years[0], gdp_years[-1])
    if HAS_GOODS_DEFLATOR and MONTHS:
        index_periods = sorted(CATALOG["indices_goods"]["period"].unique())
        ranges["constant_goods"] = (
            max(index_periods[0], MONTHS[0]),
            (MONTHS[-1], MONTHS[-1] > index_periods[-1]),
        )
    if HAS_SERVICES_DEFLATOR and SERVICES_QUARTERS:
        index_periods = sorted(CATALOG["indices_services"]["period"].unique())
        ranges["constant_services"] = (
            max(index_periods[0], SERVICES_QUARTERS[0]),
            (SERVICES_QUARTERS[-1], SERVICES_QUARTERS[-1] > index_periods[-1]),
        )
    return ranges


# ---------- Aggregált szeletek (cache-elve, verzióbélyeggel) ----------
# Cache entries are bounded (32) and slices are aggregated in
# DuckDB at the view grain, so constant-price full-history views
# never materialise the monthly partner x product frame in pandas
# (audit H3).
@st.cache_data(max_entries=8, show_spinner=False)
def cached_factors(domain, native_periods, keys, annual_cross=False):
    """Native-grain deflator factor table for DuckDB joins."""
    if domain == "Termékek":
        deflator = da.goods_deflator(
            CATALOG["indices_goods"], CATALOG["mappings"],
            CATALOG["fx"].get("Havi", {}),
            common_base_quarter=COMMON_BASE_QUARTER,
            fx_quarterly=CATALOG["fx"].get("Negyedéves", {}))
    elif annual_cross:
        # Annual partner x category cells have no quarterly cross,
        # so annual-average index/FX factors are the documented
        # approximation for this source only (audit M4).
        deflator, _, _ = deflator_at_frequency(
            "Szolgáltatások", "Éves",
            SERVICES_QUARTERS[-1] if SERVICES_QUARTERS else None)
    else:
        deflator = da.services_deflator(
            CATALOG["indices_services"], CATALOG["mappings"],
            CATALOG["fx"].get("Negyedéves", {}),
            common_base_quarter=COMMON_BASE_QUARTER)
    if deflator is None:
        return None, {}
    return deflator.factors_frame(list(native_periods), list(keys))


def _goods_deflation(months):
    if ERTEKTIPUS != VALUE_CONSTANT or not HAS_GOODS_DEFLATOR:
        return None
    keys = tuple(sorted(product_category_names("Részletes (KN2)")))
    factors, key_map = cached_factors("Termékek", tuple(months), keys)
    return (factors, key_map) if factors is not None else None


def _services_deflation(native_periods, annual_cross=False):
    if ERTEKTIPUS != VALUE_CONSTANT or not HAS_SERVICES_DEFLATOR:
        return None
    keys = tuple(sorted(_partition_categories() or ()))
    factors, key_map = cached_factors(
        "Szolgáltatások", tuple(native_periods), keys,
        annual_cross=annual_cross)
    return (factors, key_map) if factors is not None else None


@st.cache_data(max_entries=32, show_spinner=False)
def cached_goods_slice(_stamp, months, partners, products, grain,
                       include_source, bucket_items, eu_zone_grain,
                       product_group_items, deflate=False):
    bucket_map = dict(bucket_items) if bucket_items else None
    product_groups = None
    if product_group_items:
        product_groups = [(label, tuple(codes))
                          for label, codes in product_group_items]
    return da.goods_slice(
        duckdb_con(), dataset_info("goods_monthly"), list(months),
        partners=set(partners) if partners is not None else None,
        products=set(products) if products is not None else None,
        grain=tuple(grain), include_source=include_source,
        bucket_map=bucket_map,
        eu_codes=(list(EU_MEMBERS_HU_NELKUL)
                  + [c for c in EU_SPECIAL_PARTNER_CODES if c != "QY"])
        if eu_zone_grain else None,
        product_groups=product_groups,
        deflation=_goods_deflation(list(months)) if deflate else None,
    )


@st.cache_data(max_entries=32, show_spinner=False)
def cached_services_quarterly(_stamp, quarters, marginal, partners,
                              categories, include_source, bucket_items,
                              deflate=False):
    return da.services_quarterly_slice(
        duckdb_con(), dataset_info("services_quarterly"), list(quarters),
        marginal,
        partners=set(partners) if partners is not None else None,
        categories=set(categories) if categories is not None else None,
        include_source=include_source,
        bucket_map=dict(bucket_items) if bucket_items else None,
        deflation=_services_deflation(list(quarters)) if deflate else None,
    )


@st.cache_data(max_entries=32, show_spinner=False)
def cached_services_annual(_stamp, years, partners, categories, grain,
                           include_source, deflate=False):
    return da.services_annual_slice(
        duckdb_con(), dataset_info("services_annual_cross"), list(years),
        partners=set(partners) if partners is not None else None,
        categories=set(categories) if categories is not None else None,
        grain=tuple(grain), include_source=include_source,
        deflation=_services_deflation(list(years), annual_cross=True)
        if deflate else None,
    )


def months_for_periods(periods, bontas):
    wanted = set(periods)
    return [m for m in MONTHS if month_to_period(m, bontas) in wanted]


def bucket_items_for_months(months, bontas):
    if bontas == "Havi":
        return None
    return tuple(sorted(
        (month, month_to_period(month, bontas)) for month in months))


def quarters_for_periods(periods, bontas):
    wanted = set(periods)
    return [q for q in SERVICES_QUARTERS
            if quarter_to_period(q, bontas) in wanted]


# ---------- Deflátor az adott gyakoriságra (változatlan árakon) ----------
def deflator_at_frequency(domain, bontas, trade_latest_native):
    """Deflator at the COMMON base quarter's prices (both domains).

    Native indices are averaged to the view frequency; the base
    level is the common base quarter's (goods: average of its three
    KE months; services: its SG quarter) and the base FX rate the
    base quarter's MNB average, so the label is e.g. '2026. II.
    Q2' in every domain and view. Trade periods beyond
    the domain's own index frontier are provisional (carry-last,
    D5b); periods after the base quarter with an observed index
    deflate exactly.
    Returns (deflator, base_label, provisional_buckets) or (None, '', set()).
    """
    if domain == "Termékek":
        indices = CATALOG["indices_goods"]
        native_frequency = "Havi"
        mapping = {}
        from src.reference import KN2_TO_SITC_SUBGROUP
        mapping.update(KN2_TO_SITC_SUBGROUP)
        mapping.update(CATALOG["mappings"].get("goods", {}))
    else:
        indices = CATALOG["indices_services"]
        native_frequency = "Negyedéves"
        from src.reference import EBOPS_TO_SG_INDEX
        mapping = {k: v for k, v in EBOPS_TO_SG_INDEX.items() if v}
        mapping.update(CATALOG["mappings"].get("services", {}))
    if indices is None or indices.empty:
        return None, "", set()

    native_periods = sorted(indices["period"].unique())
    frontier_native = native_periods[-1]
    if COMMON_BASE_QUARTER:
        base_label = constant_price_label(COMMON_BASE_QUARTER,
                                          "Negyedéves")
        base_native_periods = (
            da.quarter_months(COMMON_BASE_QUARTER)
            if native_frequency == "Havi" else [COMMON_BASE_QUARTER])
    else:  # one deflator missing: fall back to own frontier
        base_label = constant_price_label(frontier_native,
                                          native_frequency)
        base_native_periods = [frontier_native]

    def bucket(native_period):
        if native_frequency == "Havi":
            return month_to_period(native_period, bontas)
        return quarter_to_period(native_period, bontas)

    aggregated = indices.copy()
    aggregated["period"] = aggregated["period"].map(bucket)
    aggregated = aggregated.groupby(
        ["period", "flow", "group"], as_index=False, dropna=False,
    )["level"].mean()

    base_rows = indices[indices["period"].isin(base_native_periods)]
    base_overrides = {}
    for (flow, group), rows in base_rows.groupby(
            ["flow", "group"], dropna=False):
        base_overrides[(None if pd.isna(flow) else int(flow),
                        str(group))] = float(rows["level"].mean())
    fx_native = CATALOG["fx"].get(native_frequency, {})
    fx_view = CATALOG["fx"].get(bontas, {})
    base_fx = (CATALOG["fx"].get("Negyedéves", {}).get(
        COMMON_BASE_QUARTER) if COMMON_BASE_QUARTER
        else fx_native.get(frontier_native))

    provisional = set()
    if trade_latest_native and trade_latest_native > frontier_native:
        # Every bucket containing trade months/quarters past the index.
        if native_frequency == "Havi":
            later = [m for m in MONTHS
                     if frontier_native < m <= trade_latest_native]
        else:
            later = [q for q in SERVICES_QUARTERS
                     if frontier_native < q <= trade_latest_native]
        provisional = {bucket(p) for p in later}

    deflator = da.Deflator(
        aggregated, mapping, fx_view, native_frequency=bontas,
        base_level_overrides=base_overrides,
        base_fx_override=base_fx,
        base_label_period=COMMON_BASE_QUARTER or frontier_native,
        base_label_frequency=("Negyedéves" if COMMON_BASE_QUARTER
                              else native_frequency),
        provisional_periods=provisional,
    )
    deflator.frontier_native_period = frontier_native
    return deflator, base_label, provisional


# ---------- Értéktípus-transzformáció ----------
def _ensure_provisional(frame):
    if frame is not None and "provisional" not in frame.columns:
        frame = frame.copy()
        frame["provisional"] = pd.Series(
            False, index=frame.index, dtype=bool)
    return frame


def _empty_totals_frame(columns):
    """Empty frame with numeric value/flow dtypes.

    Bare ``pd.DataFrame(columns=...)`` columns are object dtype, so
    arithmetic on an empty ``value_eur`` raises "Can only string
    multiply by an integer" -- the live crash when a selected
    country is not reported separately in the services files.
    """
    dtypes = {"flow": "int8", "value_eur": "float64",
              "provisional": bool}
    return pd.DataFrame({
        column: pd.Series(dtype=dtypes.get(column, object))
        for column in columns
    })


def aggregate_frame(frame, dimensions):
    """Sum an aggregated slice to the requested dimensions."""
    if frame is None or frame.empty:
        columns = list(dimensions) + ["value_eur", "provisional"]
        return _empty_totals_frame(columns)
    frame = _ensure_provisional(frame)
    grouped = frame.groupby(
        list(dimensions), as_index=False, observed=True,
    ).agg(value_eur=("value_eur", "sum"),
          provisional=("provisional", "max"))
    return grouped


# ---------- Partnerkiválasztás feloldása (tartományonként) ----------
# A selection is a list of display names (aggregates + countries).
# It resolves PER DOMAIN: goods codes (XS for Serbia, specials with
# their EU zone) and services published-aggregate terms / detail
# codes (RS for Serbia).  The pooled Együtt view resolves both and
# never passes one union code set to both domains (audit C1/C2).
GOODS_CONFIDENTIAL_PARKING = ("QY", "QZ")  # already inside partner totals


def goods_detail_countries():
    return sorted(
        code for code in CATALOG["goods_partners"]
        if code not in SPECIAL_PARTNER_CODES
        and code not in ("TOTAL", "EU", "HU", "XX"))


def services_detail_countries(annual=False):
    kinds = CATALOG["mappings"].get("partner_kinds_services", {})
    codes = CATALOG["services_partners_a" if annual
                    else "services_partners_q"]
    return sorted(
        code for code in codes
        if kinds.get(code) == "country" or code == "NB")


def _goods_aggregate_codes(name):
    codes = list(aggregate_partner_codes(name, "goods"))
    # QY/QZ park confidential trade that is already inside the
    # published partner totals (pre-2022); including them in an
    # aggregate total would double-count (audit M2).  They remain
    # selectable individually.
    return [c for c in codes if c not in GOODS_CONFIDENTIAL_PARKING]


def resolve_partner_selection(selection, domain, bontas, page):
    """Resolve display names to per-domain partner specs + warnings."""
    annual_cross = bontas == "Éves" and page in BREAKDOWN_PAGES + (
        "Lekérdezés",)
    goods_codes = set()
    services_published_names = []
    services_codes = set()
    warnings = []
    name_to_goods = partner_name_to_codes("goods")
    name_to_services = partner_name_to_codes("services")
    annual_universe = set(services_detail_countries(annual=True))
    aggregate_names = [item for item in selection if item in AGGREGATES]
    for item in selection:
        if item in AGGREGATES:
            if domain in ("Termékek", "Együtt"):
                goods_codes.update(_goods_aggregate_codes(item))
            if domain in ("Szolgáltatások", "Együtt"):
                published = SERVICES_PUBLISHED_AGGREGATES.get(item)
                if published:
                    if item not in services_published_names:
                        services_published_names.append(item)
                    if annual_cross and item == "Óceánia":
                        warnings.append(
                            "Az Óceánia szolgáltatásforgalma éves "
                            "bontásban csak a részletezett "
                            "Ausztráliát tartalmazza; a térség többi "
                            "része az Egyéb és nem részletezett "
                            "országok csoportban szerepel.")
                else:
                    members = aggregate_partner_codes(item, "services")
                    services_codes.update(members)
                    if annual_cross:
                        missing = [c for c in members
                                   if c not in annual_universe
                                   and c not in SPECIAL_PARTNER_CODES]
                        if missing:
                            names = ", ".join(
                                display_partner_name(c) for c in missing)
                            warnings.append(
                                f"A(z) {item} szolgáltatásforgalma éves "
                                "bontásban csak a részletezett "
                                "országokra számítható; hiányzik: "
                                f"{names}. Az éves összesen ezért "
                                "alulbecsüli a csoportot.")
        else:
            if domain in ("Termékek", "Együtt"):
                goods_codes.update(name_to_goods.get(item, []))
            if domain in ("Szolgáltatások", "Együtt"):
                codes = name_to_services.get(item, [])
                services_codes.update(codes)
                if annual_cross and domain == "Együtt" and codes and \
                        not set(codes) & annual_universe:
                    warnings.append(
                        f"{item} szolgáltatásforgalma éves bontásban "
                        "nem részletezett, ezért az együttes értékben "
                        "csak a termékforgalom szerepel ennél az "
                        "országnál.")
    # Overlapping selections are a union, in any order: published
    # aggregates combine over disjoint atoms (EU + non-EU = world,
    # world + EU = world, Európa + EU = Európa), and a detail or
    # summed-aggregate code already inside a selected published
    # aggregate is dropped so it counts once (EU + Németország =
    # EU; V4 + non-EU keeps the V4 countries, which are not inside
    # non-EU).  Goods codes are a plain set union already.
    services_terms = services_aggregate_union_terms(
        services_published_names)
    if services_published_names:
        services_codes = {
            code for code in services_codes
            if not any(services_aggregate_covers_code(name, code)
                       for name in services_published_names)
        }
    if any(name_to_goods.get(item, [None])[0]
           in GOODS_CONFIDENTIAL_PARKING for item in selection) and \
            aggregate_names:
        warnings.append(
            "A meg nem nevezett (bizalmas) partnerkód külön is "
            "kiválasztva szerepel: ez az érték a partnerországok "
            "összesenében már benne van, ezért az együttes érték "
            "kétszer számolja.")
    return {"goods_codes": goods_codes,
            "services_terms": tuple(services_terms),
            "services_codes": services_codes,
            "warnings": warnings,
            "annual_cross": annual_cross}


def _spec_goods_codes(partners):
    if partners is None:
        return None
    if isinstance(partners, dict):
        return partners.get("goods_codes")
    return set(partners)


def _spec_services(partners):
    if partners is None:
        return (), None
    if isinstance(partners, dict):
        return partners.get("services_terms", ()), \
            partners.get("services_codes")
    return (), set(partners)


def goods_world_codes():
    return set(_goods_aggregate_codes("Világ összesen"))


def goods_frame(periods, bontas, partners=None, products=None,
                group_dimension=None, include_source=False):
    """Goods slice at view frequency, deflated if constant prices.

    Totals read the published partner TOTAL rows.  Category
    breakdowns read chapter cells and
    add the explicit confidential remainder so the breakdown sums
    to the partner total.  Constant prices deflate at native month
    grain inside DuckDB, then aggregate (audit M4/H3).
    """
    months = months_for_periods(periods, bontas)
    constant = ERTEKTIPUS == VALUE_CONSTANT
    codes = _spec_goods_codes(partners)
    bucket = bucket_items_for_months(months, bontas)

    def fetch(partner_set, product_set, grain, eu_zone_grain=False,
              product_group_items=None):
        frame = cached_goods_slice(
            stamp("goods_monthly"), tuple(months),
            tuple(sorted(partner_set)) if partner_set is not None else None,
            tuple(sorted(product_set)) if product_set is not None else None,
            grain, include_source, bucket, eu_zone_grain,
            product_group_items, deflate=constant)
        return _ensure_provisional(
            frame.rename(columns={"month": "idoszak"}))

    if group_dimension == "partner":
        # Partner totals per detail country (published TOTAL rows),
        # unless an explicit product selection is given.
        partner_set = codes if codes is not None \
            else set(goods_detail_countries())
        product_set = products if products is not None else {"TOTAL"}
        frame = fetch(partner_set, product_set, ("partner",))
        dimensions = ["idoszak", "flow", "partner"]
    elif group_dimension == "eu_zone":
        partner_set = codes if codes is not None else goods_world_codes()
        frame = fetch(partner_set, {"TOTAL"}, (), eu_zone_grain=True)
        dimensions = ["idoszak", "flow", "eu_zone"]
    elif group_dimension in ("product", "termekkategoria"):
        partner_set = codes if codes is not None else goods_world_codes()
        # Chapter cells exclude the confidential parking partners:
        # their cells are the same money as the remainder below.
        cell_partners = {c for c in partner_set
                         if c not in GOODS_CONFIDENTIAL_PARKING} \
            if not (codes and codes & set(GOODS_CONFIDENTIAL_PARKING)
                    and not codes - set(GOODS_CONFIDENTIAL_PARKING)) \
            else partner_set
        if group_dimension == "product":
            frame = fetch(cell_partners, products, ("product",))
            dimensions = ["idoszak", "flow", "product"]
        else:
            names = product_category_names(PRODUCT_LEVEL)
            groups = {}
            for code, label in names.items():
                groups.setdefault(label, []).append(code)
            product_group_items = tuple(
                (label, tuple(sorted(group_codes)))
                for label, group_codes in groups.items())
            frame = fetch(cell_partners, products, (),
                          product_group_items=product_group_items)
            dimensions = ["idoszak", "flow", "termekkategoria"]
        if products is None:
            # Confidential remainder: partner total minus chapter
            # cells, per period/flow (signed, usually >= 0 pre-2022,
            # ~0 from 2022).  Only when all products are shown.
            totals = fetch(partner_set, {"TOTAL"}, ())
            cells = aggregate_frame(frame, ["idoszak", "flow"])
            remainder = _remainder_rows(
                totals, cells, dimensions[-1],
                "Meg nem nevezett (bizalmas) termék")
            if remainder is not None and len(remainder):
                frame = pd.concat([frame, remainder], ignore_index=True)
    else:
        partner_set = codes if codes is not None else goods_world_codes()
        if products is not None:
            frame = fetch(partner_set, products, ())
        else:
            frame = fetch(partner_set, {"TOTAL"}, ())
        dimensions = ["idoszak", "flow"]
    if include_source and "source" in frame.columns:
        return frame
    return aggregate_frame(frame, dimensions)


def _remainder_rows(totals, cells, dimension, label):
    """total - cells per (idoszak, flow) as labelled remainder rows."""
    if totals is None or totals.empty:
        return None
    total_map = {(row.idoszak, int(row.flow)): row.value_eur
                 for row in aggregate_frame(
                     totals, ["idoszak", "flow"]).itertuples(index=False)}
    cell_map = {(row.idoszak, int(row.flow)): row.value_eur
                for row in cells.itertuples(index=False)} \
        if cells is not None and len(cells) else {}
    rows = []
    for (period, flow), total in sorted(total_map.items()):
        remainder = total - cell_map.get((period, flow), 0.0)
        if abs(remainder) > 1.0:
            rows.append({"idoszak": period, "flow": flow,
                         dimension: label, "value_eur": remainder,
                         "provisional": False})
    return pd.DataFrame(rows) if rows else None


def _partition_categories():
    partition = CATALOG["mappings"].get("ebops_partition")
    return sorted(partition) if partition else None


def services_frame(periods, bontas, partners=None, categories=None,
                   group_dimension=None, include_source=False,
                   annual_cross=None):
    """Services slice at view frequency.

    Aggregate partner selections read the published aggregate rows
    (TOTAL/B6/E1/...) or differences of them -- never a sum over
    the truncated annual country list (audit C2/C3).  Partner
    detail ranks listed countries only; residuals/institutions are
    never ranked (audit M1).  Annual overview comes from the
    quarterly marginals; annual breakdown from the cross (M3).
    """
    constant = ERTEKTIPUS == VALUE_CONSTANT
    terms, codes = _spec_services(partners)
    if annual_cross is None:
        annual_cross = bontas == "Éves" and bool(SERVICES_YEARS) and (
            group_dimension in ("partner", "category")
            or partners is not None or categories is not None)
        # Overview callers pass annual_cross=False explicitly.
    partition = _partition_categories()

    if bontas == "Negyedéves" or not annual_cross:
        quarters = quarters_for_periods(periods, bontas) \
            if bontas == "Éves" else list(periods)
        bucket = tuple(sorted(
            (q, quarter_to_period(q, bontas)) for q in quarters)) \
            if bontas == "Éves" else None
        if group_dimension == "partner":
            partner_set = codes if codes is not None \
                else set(services_detail_countries())
            frame = cached_services_quarterly(
                stamp("services_quarterly"), tuple(quarters), "partner",
                tuple(sorted(partner_set)), None, include_source,
                bucket, deflate=constant)
            frame = _ensure_provisional(
                frame.rename(columns={"quarter": "idoszak"}))
            dimensions = ["idoszak", "flow", "partner"]
        elif group_dimension == "category" or (
                partners is None and categories is None and constant) or (
                categories is not None and partners is None):
            category_set = categories if categories is not None \
                else partition
            frame = cached_services_quarterly(
                stamp("services_quarterly"), tuple(quarters), "category",
                None,
                tuple(sorted(category_set))
                if category_set is not None else None,
                include_source, bucket, deflate=constant)
            frame = _ensure_provisional(
                frame.rename(columns={"quarter": "idoszak"}))
            if categories is None:
                frame = frame[~frame["category"].astype(str).str.upper()
                              .isin(["TOTAL", "S"])]
            dimensions = ["idoszak", "flow", "category"] \
                if group_dimension == "category" else ["idoszak", "flow"]
        else:
            # Partner-spec totals from the partner marginal (2010Q1+)
            # or the published total marginal for the world.
            if partners is None:
                frame = cached_services_quarterly(
                    stamp("services_quarterly"), tuple(quarters),
                    "total", None, None, include_source, bucket,
                    deflate=constant)
                frame = _ensure_provisional(
                    frame.rename(columns={"quarter": "idoszak"}))
            else:
                frame = _services_terms_frame_quarterly(
                    quarters, terms, codes, bucket, include_source,
                    constant)
            dimensions = ["idoszak", "flow"]
        if include_source and "source" in frame.columns:
            return frame
        return aggregate_frame(frame, dimensions)

    # Annual partner x category cross.
    if group_dimension == "partner":
        partner_set = codes if codes is not None \
            else set(services_detail_countries(annual=True))
        category_set = categories if categories is not None else {"TOTAL"}
        frame = cached_services_annual(
            stamp("services_annual_cross"), tuple(periods),
            tuple(sorted(partner_set)), tuple(sorted(category_set)),
            ("partner",), include_source, deflate=constant)
        frame = _ensure_provisional(frame.rename(columns={"year": "idoszak"}))
        dimensions = ["idoszak", "flow", "partner"]
    elif group_dimension == "category":
        category_set = categories if categories is not None else partition
        frame = _services_terms_frame_annual(
            periods, terms, codes, category_set, ("category",),
            include_source, constant)
        dimensions = ["idoszak", "flow", "category"]
    else:
        if partners is None and categories is None and not constant:
            frame = cached_services_annual(
                stamp("services_annual_cross"), tuple(periods),
                ("TOTAL",), ("TOTAL",), (), include_source,
                deflate=False)
            frame = _ensure_provisional(
                frame.rename(columns={"year": "idoszak"}))
        elif partners is None:
            category_set = categories if categories is not None \
                else partition
            frame = cached_services_annual(
                stamp("services_annual_cross"), tuple(periods),
                ("TOTAL",), tuple(sorted(category_set)), (),
                include_source, deflate=constant)
            frame = _ensure_provisional(
                frame.rename(columns={"year": "idoszak"}))
        else:
            category_set = categories if categories is not None \
                else (partition if constant else {"TOTAL"})
            frame = _services_terms_frame_annual(
                periods, terms, codes, category_set, (),
                include_source, constant)
        dimensions = ["idoszak", "flow"]
    if include_source and "source" in frame.columns:
        return frame
    return aggregate_frame(frame, dimensions)


def _apply_terms(frame, terms_by_code):
    frame = frame.copy()
    # Coerce both sides numeric: an empty slice (partner not
    # reported separately in the services files) must stay an
    # empty numeric frame, never object/string dtype arithmetic.
    coefficients = pd.to_numeric(
        frame["partner"].astype(str).map(terms_by_code),
        errors="coerce").fillna(1.0)
    frame["value_eur"] = pd.to_numeric(
        frame["value_eur"], errors="coerce") * coefficients
    return frame


def _services_terms_frame_quarterly(quarters, terms, codes, bucket,
                                    include_source, constant):
    partner_set = {code for _coeff, code in terms} | set(codes or ())
    if not partner_set:
        return _empty_totals_frame(
            ["idoszak", "flow", "value_eur", "provisional"])
    frame = cached_services_quarterly(
        stamp("services_quarterly"), tuple(quarters), "partner",
        tuple(sorted(partner_set)), None, include_source, bucket,
        deflate=constant)
    frame = _ensure_provisional(frame.rename(columns={"quarter": "idoszak"}))
    # Sum coefficients by code; overwriting made the result depend
    # on selection order (EU + non-EU vs non-EU + EU).
    terms_by_code = {code: coeff for coeff, code in
                     combine_partner_terms(terms)}
    return aggregate_frame(_apply_terms(frame, terms_by_code),
                           ["idoszak", "flow"])


def _services_terms_frame_annual(periods, terms, codes, category_set,
                                 grain, include_source, constant):
    partner_set = {code for _coeff, code in terms} | set(codes or ())
    if not partner_set:
        columns = ["idoszak", "flow", *grain, "value_eur", "provisional"]
        return _empty_totals_frame(columns)
    frame = cached_services_annual(
        stamp("services_annual_cross"), tuple(periods),
        tuple(sorted(partner_set)),
        tuple(sorted(category_set)) if category_set is not None else None,
        ("partner",) + tuple(grain), include_source, deflate=constant)
    frame = _ensure_provisional(frame.rename(columns={"year": "idoszak"}))
    # Sum coefficients by code; overwriting made the result depend
    # on selection order (EU + non-EU vs non-EU + EU).
    terms_by_code = {code: coeff for coeff, code in
                     combine_partner_terms(terms)}
    dimensions = ["idoszak", "flow", *grain]
    return aggregate_frame(_apply_terms(frame, terms_by_code), dimensions)


def domain_totals(domain, periods, bontas, partners=None, products=None,
                  categories=None, annual_cross=None):
    """Totals frame (idoszak, flow, value_eur[, domain]) for a domain."""
    if domain == "Termékek":
        return goods_frame(periods, bontas, partners=partners,
                           products=products)
    if domain == "Szolgáltatások":
        return services_frame(periods, bontas, partners=partners,
                              categories=categories,
                              annual_cross=annual_cross)
    goods = goods_frame(periods, bontas, partners=partners,
                        products=products)
    goods["domain"] = "Termékek"
    services = services_frame(periods, bontas, partners=partners,
                              categories=categories,
                              annual_cross=annual_cross)
    services["domain"] = "Szolgáltatások"
    return pd.concat([goods, services], ignore_index=True)


def world_totals(domain, periods, bontas, annual_cross=None):
    """{period: {flow: value}} for share denominators (full universe)."""
    frame = domain_totals(domain, periods, bontas,
                          annual_cross=annual_cross)
    if domain == "Együtt" and "domain" in frame.columns:
        frame = aggregate_frame(frame, ["idoszak", "flow"])
    return flow_totals(frame, periods)


def gdp_for_period(period, bontas):
    if bontas == "Negyedéves":
        return CATALOG["gdp_quarterly"].get(period)
    if bontas == "Éves":
        return CATALOG["gdp_annual"].get(period)
    return None


def percent_denominator(domain, period, flow, bontas, world):
    if ERTEKTIPUS == VALUE_GDP:
        return gdp_for_period(period, bontas)
    if ERTEKTIPUS == VALUE_SHARE:
        return world.get(period, {}).get(flow)
    return None


def is_percent_mode():
    return ERTEKTIPUS in (VALUE_GDP, VALUE_SHARE)


def _level_text(domain):
    goods = f"termékkategóriák: {GOODS_LEVEL.lower()}"
    services = (f"{len(service_categories())} részletes "
                "szolgáltatáskategória")
    if domain == "Termékek":
        return goods
    if domain == "Szolgáltatások":
        return services
    return f"{goods}; {services}"


def _final_period_incomplete(domain, periods, bontas):
    if not periods or bontas == "Havi":
        return False
    goods = domain in ("Termékek", "Együtt") and not \
        like_for_like_previous(periods[-1], bontas, MONTHS,
                               "Havi")["complete"]
    services = domain in ("Szolgáltatások", "Együtt") and \
        bontas == "Éves" and not like_for_like_previous(
            periods[-1], bontas, SERVICES_QUARTERS,
            "Negyedéves")["complete"]
    return bool(goods or services)


DOMAIN_LABELS = {"Együtt": "Teljes külkereskedelem"}


def domain_label(domain):
    """User-facing domain name; internal value stays "Együtt" so
    widget/query-param state from earlier sessions keeps working."""
    return DOMAIN_LABELS.get(domain, domain)



def _chart_phrases(domain=None):
    """(percent axis label, price phrase, balance phrase) for charts."""
    domain = domain or DOMAIN
    base = BASE_LABELS.get(domain)
    percent_label = value_type_phrase(ERTEKTIPUS, base, domain)
    return {
        "percent_label": percent_label,
        "price_phrase": value_type_phrase(ERTEKTIPUS, base, domain),
        "balance_phrase": balance_price_phrase(ERTEKTIPUS, base),
    }


def _selection_text(names, limit=3):
    """Short selection summary for chart titles."""
    names = [partner_option_label(str(name)) for name in names]
    if len(names) <= limit:
        return ", ".join(names)
    return (", ".join(names[:limit])
            + f" és további {len(names) - limit}")



def display_partner_name(code):
    code = str(code)
    if code in COUNTRY_NAMES:
        return COUNTRY_NAMES[code]
    if code in SPECIAL_PARTNER_NAMES:
        return SPECIAL_PARTNER_NAMES[code]
    if code in SERVICES_RESIDUAL_NAMES:
        return SERVICES_RESIDUAL_NAMES[code]
    if code == "NB":
        return "Országok szerint nem bontható összeg"
    names = CATALOG["mappings"].get("partner_names", {})
    return names.get(code, partner_display_name(code))


# Detailed per-row source labels for the query page/downloads:
# table code plus the segment it covers, derived from the chain
# metadata above (never hardcoded years).
def source_display_name(source):
    """Detailed source label for query tables/downloads."""
    text = str(source)
    code = text.split(":", 1)[1] if ":" in text else text
    for segments, description in (
            (GOODS_SEGMENTS, "KN-tábla"),
            (SERVICES_PARTNER_SEGMENTS,
             "szolgáltatáspartnerek, negyedéves"),
            (SERVICES_ANNUAL_SEGMENTS,
             "szolgáltatások, éves bontás")):
        label = segment_source_label(code, segments, description)
        if label:
            return label
    if code == "KDA12":
        return ("KSH Statinfo KDA12 (szolgáltatáskategóriák, "
                "negyedéves)")
    if text.upper().startswith("KSH"):
        return "KSH Statinfo"
    return text


def _source_codes(dataset_id):
    vintage = CATALOG["infos"][dataset_id]["vintage"] or {}
    return vintage.get("source_cubes") or []


def _join_codes(codes):
    codes = list(codes)
    if len(codes) <= 1:
        return codes[0] if codes else ""
    return ", ".join(codes[:-1]) + " és " + codes[-1]


def source_descriptions():
    """Methodology source table generated from chain/vintage
    metadata: table codes, segment ranges and coverage all follow
    the data actually stored."""
    goods_codes = _join_codes(code for code, _s, _e in GOODS_SEGMENTS)
    partner_codes = _join_codes(
        code for code, _s, _e in SERVICES_PARTNER_SEGMENTS)
    annual_codes = _join_codes(
        code for code, _s, _e in SERVICES_ANNUAL_SEGMENTS)
    category_codes = [code for code in _source_codes("services_quarterly")
                      if code not in
                      {c for c, _s, _e in SERVICES_PARTNER_SEGMENTS}]
    goods_start, _ = _coverage("goods_monthly")
    services_start, _ = _coverage("services_quarterly")
    annual_start, _ = _coverage("services_annual_cross")
    return [
        ("Termékforgalom",
         f"KSH Statinfo, {goods_codes} táblák",
         "Havi adatok euróban, ország és termékkategória szerint, "
         f"{len(GOODS_SEGMENTS)} egymást követő táblából összefűzve "
         f"({segment_range_text(GOODS_SEGMENTS)}); az átfedő "
         "időszakokban a frissebb tábla adata szerepel. "
         "Behozatalnál a feladó, kivitelnél a rendeltetési ország "
         "szerepel partnerként."),
        ("Szolgáltatásforgalom, negyedéves",
         "KSH Statinfo, "
         + ", ".join(category_codes + ["(kategóriák)"])
         + f", {partner_codes} (partnerek)",
         f"Negyedéves adatok euróban, {str(services_start)[:4]}-től. "
         f"A partnerbontás {len(SERVICES_PARTNER_SEGMENTS)} egymást "
         "követő táblából áll össze "
         f"({segment_range_text(SERVICES_PARTNER_SEGMENTS)}); az "
         "átfedő időszakban a frissebb tábla adata szerepel. A "
         "kategória- és az országbontás csak külön-külön érhető el; "
         "a kettő együttes bontása negyedévente nem készül."),
        ("Szolgáltatásforgalom, éves bontás",
         f"KSH Statinfo, {annual_codes} táblák",
         f"Éves adatok euróban, {str(annual_start)[:4]}-től, ország "
         "és szolgáltatáskategória szerinti együttes bontásban, "
         f"{len(SERVICES_ANNUAL_SEGMENTS)} egymást követő táblából "
         f"összefűzve ({segment_range_text(SERVICES_ANNUAL_SEGMENTS)})."),
        ("Termékárindexek",
         f"KSH Statinfo, {_join_codes(_source_codes('price_goods_ke'))} "
         "táblák",
         "Külkereskedelmi árindexek termékcsoportonként. Ezek "
         "alapján számítjuk át a forgalmat változatlan árakra, az "
         "árfolyam változásának hatását is figyelembe véve "
         "(részletek alább)."),
        ("Szolgáltatási árak",
         f"KSH Statinfo, {_join_codes(_source_codes('price_services_sg'))} "
         "táblák",
         "Szolgáltatási kibocsátásiár-indexek ágazatonként. Ez "
         "közelítés: nem kifejezetten külkereskedelmi árindex, és "
         "egyes kategóriákra nincs megfelelő index; ott az "
         "összesített szolgáltatási indexet használjuk."),
        ("GDP",
         "KSH STADAT 21.2.1.3. tábla és MNB-középárfolyam",
         "A negyedéves GDP folyó áron, forintban, a részletes "
         "közlésből; euróra az MNB hivatalos napi középárfolyamának "
         "negyedéves átlagával számítjuk át."),
    ]


def services_labelled_frame(frame):
    """Map service category codes to the 13 detailed labels and
    aggregate (services have no overview level)."""
    if frame is None or frame.empty or "category" not in frame.columns:
        return frame
    labelled = frame.copy()
    labelled["category"] = labelled["category"].astype(str).map(
        service_category_names())
    labelled = labelled.dropna(subset=["category"])
    dimensions = [c for c in ("idoszak", "flow", "partner", "category",
                              "source") if c in labelled.columns]
    return aggregate_frame(labelled, dimensions)


def partner_option_label(name):
    """Display label.  Geo-aggregate composition is documented once,
    on the Módszertan page, not repeated in every label."""
    return name


def partner_options(domain, page=None, bontas=None):
    """Selectable partner names for this domain/page/frequency.

    Restricted to names that actually resolve to stored codes in
    the relevant source (audit C1/C2/H5): services annual pages
    offer only the annual-cross country universe (selecting e.g.
    Szerbia there was a silent zero), residuals/institutions are
    never selectable, and goods special partners present in the
    data are selectable by name.
    """
    aggregates = [name for name in AGGREGATES
                  if name != "Különleges partnerkódok"]
    annual_cross = bontas == "Éves" and page in BREAKDOWN_PAGES + (
        "Lekérdezés",)
    names = set()
    if domain in ("Termékek", "Együtt"):
        for code in goods_detail_countries():
            names.add(display_partner_name(code))
        for code in CATALOG["goods_partners"]:
            if code in SPECIAL_PARTNER_NAMES:
                names.add(SPECIAL_PARTNER_NAMES[code])
    if domain in ("Szolgáltatások", "Együtt"):
        for code in services_detail_countries(annual=annual_cross
                                              and domain == "Szolgáltatások"):
            names.add(display_partner_name(code))
        if domain == "Együtt" and annual_cross:
            # Goods universe already added; annual services gaps for
            # goods-only countries are warned, not hidden.
            pass
    # Only names the canonical maps can resolve.
    resolvable = set(partner_name_to_codes("combined"))
    names = {name for name in names if name in resolvable}
    return aggregates + sorted(names)


# ---------- Diagramok ----------
def period_axis_value(period, bontas):
    label = idoszak_cimke(period, bontas)
    return f"year:{label}" if bontas == "Éves" else label


def period_axis_options(categories, labels):
    options = {
        "type": "category",
        "categoryorder": "array",
        "categoryarray": categories,
    }
    if categories != labels:
        options.update(tickmode="array", tickvals=categories, ticktext=labels)
    return options


def top_n_atcsoportositas(agg, n, remainder_label=None):
    """agg: idoszak, flow, csoport, value_eur. Flow-onként top N + Egyéb.

    Ordering is value-descending with a label tie-break so Top-N
    membership is deterministic; negative groups stay in the signed
    remainder instead of being dropped.
    """
    remainder_label = remainder_label or EGYEB_NEV
    out_list = []
    for flow in [1, 2]:
        resz = agg[agg["flow"] == flow].copy()
        if resz.empty:
            continue
        totals = resz.groupby(
            "csoport", observed=True)["value_eur"].sum().reset_index()
        totals = totals.sort_values(
            ["value_eur", "csoport"], ascending=[False, True],
            kind="stable")
        megtart = totals.head(n)["csoport"].tolist()
        resz["csoport2"] = resz["csoport"].apply(
            lambda c: c if c in megtart else remainder_label)
        resz = resz.groupby(
            ["idoszak", "flow", "csoport2"], as_index=False,
            observed=True)["value_eur"].sum()
        out_list.append(resz.rename(columns={"csoport2": "csoport"}))
    if not out_list:
        return pd.DataFrame(columns=["idoszak", "flow", "csoport", "value_eur"])
    return pd.concat(out_list, ignore_index=True)


def _stacked_range(values_by_period):
    """(min, max) of stacked positive/negative sums per period."""
    pos = [sum(v for v in values if v > 0)
           for values in values_by_period]
    neg = [sum(v for v in values if v < 0)
           for values in values_by_period]
    return (min(neg, default=0.0), max(pos, default=0.0))


def _thin_tick_labels(labels, max_labels=24):
    """Tick vals/text thinning for long monthly/quarterly axes."""
    if len(labels) <= max_labels:
        return labels, labels
    step = -(-len(labels) // max_labels)
    chosen = labels[::step]
    if labels[-1] not in chosen:
        chosen = chosen + [labels[-1]]
    return chosen, chosen


def halmozott_diagram(agg, cim, szazalekos, nevezok, x_cim, bontas="Havi",
                      x_range=None, color_map=None, domain="Termékek",
                      group_label="Csoport"):
    """Stacked horizontal bars; nevezok: {period: percent denominator}."""
    if agg.empty:
        fig = go.Figure()
        fig.add_annotation(text="Nincs adat", showarrow=False, x=0.5, y=0.5)
        fig.update_layout(height=380, showlegend=False,
                          font=dict(family=BETUTIPUS, color="#1A1A1A"))
        return fig
    agg = agg.copy()
    ossz = agg.groupby("idoszak", observed=True)["value_eur"].sum().to_dict()
    rendezett_idoszakok = sorted(agg["idoszak"].unique().tolist(), reverse=True)
    idoszak_sorrend = [idoszak_cimke(p, bontas) for p in rendezett_idoszakok]
    idoszak_kategoriak = [period_axis_value(p, bontas)
                          for p in rendezett_idoszakok]
    fig = go.Figure()
    csoport_sorrend = agg.groupby(
        "csoport", observed=True)["value_eur"].sum().sort_values(
            ascending=False, kind="stable").index.tolist()
    csoport_sorrend = [g for g in csoport_sorrend
                       if g not in REMAINDER_LABELS] + [
                           g for g in csoport_sorrend
                           if g in REMAINDER_LABELS]
    palette = viridis_szinek(
        sum(g not in REMAINDER_LABELS for g in csoport_sorrend),
        max_position=1.0)
    if color_map is None:
        color_map = rank_color_map(csoport_sorrend, palette, REMAINDER_LABELS)
    else:
        # Stable colours by group identity (comparison sides share
        # the map); unseen groups fall back to the palette order.
        fallback = rank_color_map(csoport_sorrend, palette, REMAINDER_LABELS)
        color_map = {**fallback, **color_map}
    all_periods = sorted(agg["idoszak"].unique().tolist())
    for cs in csoport_sorrend:
        resz = agg[agg["csoport"] == cs].copy()
        resz = resz.set_index("idoszak").reindex(all_periods).reset_index()
        resz["value_eur"] = resz["value_eur"].fillna(0)
        denom = [nevezok.get(p, 0) or 0 for p in resz["idoszak"]]
        if szazalekos:
            x_ertekek = [v / d * 100 if d else 0
                         for v, d in zip(resz["value_eur"], denom)]
        else:
            x_ertekek = resz["value_eur"].tolist()
        szazalekok = []
        for (_, sor), d in zip(resz.iterrows(), denom):
            o = ossz.get(sor["idoszak"], 0)
            if szazalekos:
                sz = sor["value_eur"] / d * 100 if d else 0
            else:
                sz = sor["value_eur"] / o * 100 if o else 0
            szazalekok.append(f"{fmt_osztas(sz)} %" if sz != 0 else "")
        fig.add_trace(go.Bar(
            y=[period_axis_value(p, bontas) for p in resz["idoszak"]],
            x=x_ertekek, name=str(cs), orientation="h",
            marker=dict(color=color_map[cs],
                        line=dict(color="white", width=0.6)),
            customdata=[[idoszak_cimke(per, bontas),
                         fmt_szazalek(val) if szazalekos
                         else fmt_eur(val)]
                        for per, val in zip(resz["idoszak"], x_ertekek)],
            text=szazalekok, textposition="inside",
            textfont=dict(color=szoveg_szin(color_map[cs]), size=11,
                          family=BETUTIPUS),
            hovertemplate=(
                f"{group_label}: {cs}<br>Időszak: %{{customdata[0]}}<br>"
                + (f"Arány ({value_type_phrase(ERTEKTIPUS, BASE_LABELS.get(domain), domain)}): %{{customdata[1]}}"
                   if szazalekos
                   else f"Érték ({value_type_phrase(ERTEKTIPUS, BASE_LABELS.get(domain), domain)}): %{{customdata[1]}}")
                + "<extra></extra>"),
            cliponaxis=False,
        ))
    for period in all_periods:
        o = ossz.get(period, 0)
        if szazalekos:
            d = nevezok.get(period, 0) or 0
            felirat = fmt_szazalek(o / d * 100) if d else "—"
            xpos = o / d * 100 if d else 0
        else:
            felirat = fmt_eur(o)
            xpos = o
        fig.add_annotation(
            x=xpos, y=period_axis_value(period, bontas), text=felirat,
            showarrow=False, xanchor="left", xshift=6,
            font=dict(size=12, color="#0B2C4A", family=BETUTIPUS))
    # Axis range from the STACKED positive/negative sums, never
    # from the largest single segment (audit H1); negative segments
    # extend left of zero instead of clipping.
    values_by_period = {}
    for trace in fig.data:
        for period_label, ertek in zip(trace.y, trace.x):
            values_by_period.setdefault(period_label, []).append(ertek)
    min_x, max_x = _stacked_range(list(values_by_period.values()))
    if x_range is not None:
        min_x, max_x = x_range
    span = max_x - min_x
    axis_range = [min_x - span * 0.05 if min_x < 0 else 0,
                  max_x + span * 0.2 if span else 1]
    if szazalekos:
        tickvals = [min_x + span * i / 5 for i in range(6)]
        ticktext = [f"{fmt_osztas(t)} %" for t in tickvals]
    else:
        egyseg = 1_000_000_000 if max(abs(min_x), abs(max_x)) >= 1_000_000_000 else 1_000_000
        prefix = "Mrd €" if egyseg == 1_000_000_000 else "M €"
        tickvals = [min_x + span * i / 5 for i in range(6)]
        ticktext = [f"{fmt_osztas(t / egyseg)} {prefix}" for t in tickvals]
        if x_cim == "Érték":
            x_cim = (f"Érték ({prefix}, "
                     f"{value_type_phrase(ERTEKTIPUS, BASE_LABELS.get(domain), domain)})")
    fig.update_layout(
        barmode="relative",
        height=min(1600, max(380, len(idoszak_sorrend) * 42 + 80)),
        uniformtext_minsize=11, uniformtext_mode="hide",
        margin=dict(l=90, r=90, t=20, b=60),
        xaxis=dict(tickmode="array", tickvals=tickvals, ticktext=ticktext,
                   range=axis_range, zeroline=True,
                   zerolinecolor="#7A8793"),
        showlegend=False,
        font=dict(family=BETUTIPUS, color="#1A1A1A"),
        hoverlabel=dict(font=dict(family=BETUTIPUS)),
        xaxis_title=x_cim, yaxis_title="Időszak",
        yaxis=period_axis_options(idoszak_kategoriak, idoszak_sorrend),
        plot_bgcolor="white", paper_bgcolor="white",
    )
    fig.update_xaxes(gridcolor="#EEF1F4")
    fig.update_yaxes(gridcolor="#EEF1F4")
    return fig



def abra_megjelenit(fig, cim, szazalekos, key=None, domain=None,
                   periods=None, bontas=None):
    """Cím + jelmagyarázat + magyarázat (HTML), alcím nélkül."""
    if not fig.data:
        st.markdown(
            f'<div class="abra-cim">{html.escape(cim)}</div>'
            '<div class="abra-magyarazat">Nincs adat a kiválasztott '
            'beállításokra.</div>', unsafe_allow_html=True)
        return
    phrase = value_type_phrase(
        ERTEKTIPUS, BASE_LABELS.get(domain or DOMAIN), domain or DOMAIN)
    if ERTEKTIPUS == VALUE_GDP:
        magyarazat = ("A sávok hossza és a sávon belüli címkék a GDP "
                      "százalékában mutatják az értéket; a sáv végén az "
                      "ábrán szereplő forgalom együttes GDP-aránya áll.")
    elif szazalekos:
        magyarazat = (f"A sávok hossza és a sávon belüli címkék "
                      f"{phrase} mutatják az értéket; a sáv végén az "
                      "ábrán szereplő forgalom együttes aránya áll.")
    else:
        magyarazat = ("A sávon belüli százalékok azt mutatják, az egyes "
                      "csoportok mekkora részt tesznek ki az ábrán "
                      f"szereplő forgalomból; a sáv végén ez a forgalom "
                      f"áll euróban, {phrase}.")
    magyarazat += (
        f" A legnagyobb {N_KATEGORIA} csoport külön szerepel; a "
        "többi és a nem részletezett forgalom az „Egyéb / meg nem "
        "nevezett” sávban összesítve.")
    elemek = "".join(
        f'<span class="abra-legenda-elem"><span class="abra-legenda-minta" '
        f'style="background:{t.marker.color}"></span>{html.escape(str(t.name))}</span>'
        for t in fig.data
    )
    st.markdown(
        f'<div class="breakdown-chart-head">'
        f'<div class="abra-cim">{html.escape(cim)}</div>'
        f'<div class="abra-legenda">{elemek}</div>'
        f'<div class="abra-magyarazat">{html.escape(magyarazat)}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )
    abra_plotly(fig, key=key)
    if domain is not None and periods:
        methodology_footnote(domain, periods, bontas)


def overview_eur_scale(values):
    maximum = max((abs(float(v)) for v in values), default=0)
    if maximum >= 1_000_000_000:
        return 1_000_000_000, "Mrd €"
    if maximum >= 1_000_000:
        return 1_000_000, "M €"
    if maximum >= 1_000:
        return 1_000, "E €"
    return 1, "€"


def overview_axis_ticks(values, percent=False):
    if percent:
        maximum = max((abs(float(v)) for v in values), default=0)
        limit = maximum * 1.15 if maximum else 1
        ticks = [limit * step / 3 for step in range(-3, 4)]
        return ticks, [fmt_osztas(t) for t in ticks], [-limit, limit], "%"
    scale, unit = overview_eur_scale(values)
    maximum = max((abs(float(v)) for v in values), default=0)
    limit = maximum * 1.15 if maximum else scale
    ticks = [limit * step / 3 for step in range(-3, 4)]
    return ticks, [fmt_osztas(t / scale) for t in ticks], [-limit, limit], unit


def overview_chart_header(fig, title, explanation, compact=False):
    legend_items = []
    for trace in fig.data:
        if trace.showlegend is False:
            continue
        if trace.type == "scatter":
            color = trace.line.color or "#1A1A1A"
            swatch = (f'<span class="abra-legenda-vonal" '
                      f'style="border-color:{html.escape(str(color), quote=True)}"></span>')
        else:
            color = trace.marker.color or "#1A1A1A"
            opacity = getattr(trace, "opacity", None)
            style = f"background:{html.escape(str(color), quote=True)}"
            if opacity is not None and opacity < 1:
                style += f";opacity:{opacity}"
            swatch = (f'<span class="abra-legenda-minta" '
                      f'style="{style}"></span>')
        legend_items.append(
            f'<span class="abra-legenda-elem">{swatch}'
            f'{html.escape(str(trace.name))}</span>')
    body = (
        f'<div class="abra-cim">{html.escape(title)}</div>'
        f'<div class="abra-legenda">{"".join(legend_items)}</div>'
        f'<div class="abra-magyarazat">{html.escape(explanation)}</div>')
    if compact:
        # Fixed-height head so the three side-by-side Együtt charts
        # start at the same vertical position.
        body = f'<div class="overview-chart-head">{body}</div>'
    st.markdown(body, unsafe_allow_html=True)


def overview_ranked_bar_figure(items, percent=False, axis_title=None,
                               value_phrase=None):
    labels = [item[0] for item in items]
    values = [item[1] for item in items]
    maximum = max(values, default=0)
    minimum = min(values, default=0)
    scale, unit = (1, "%") if percent else overview_eur_scale(values)
    # Grey only for the exact top-N remainder label "Egyéb"; real
    # categories containing the word (Egyéb üzleti szolgáltatások,
    # Egyéb termékek) keep the base/domain colour.
    colors = ranked_bar_colors(
        items, BREAKDOWN_VIRIDIS[0], REMAINDER_LABELS, EGYEB_SZIN)
    fig = go.Figure()
    if items:
        # Only the selected értéktípus value is labelled -- no
        # "% of flow" share alongside it (Márton, 2026-12-13).
        fig.add_trace(go.Bar(
            x=values, y=labels, orientation="h", marker_color=colors,
            text=[fmt_szazalek(v) if percent else fmt_eur(v)
                  for v in values],
            textposition="outside",
            textfont=dict(family=BETUTIPUS, size=11, color="#1A1A1A"),
            customdata=[fmt_szazalek(v) if percent else fmt_eur(v)
                        for v in values],
            hovertemplate="%{y}<br>Érték: %{customdata}<extra></extra>",
            cliponaxis=False,
        ))
    else:
        fig.add_annotation(text="Nincs adat", showarrow=False, x=0.5, y=0.5)
    tick_limit = maximum if maximum else scale
    tick_values = [tick_limit * step / 4 for step in range(5)]
    if minimum < 0:
        tick_values = [minimum] + tick_values
    fig.update_layout(
        height=max(OVERVIEW_CHART_HEIGHT, 175 + len(items) * 28),
        margin=dict(l=12, r=105, t=8, b=52),
        showlegend=False,
        font=dict(family=BETUTIPUS, color="#1A1A1A"),
        hoverlabel=dict(font=dict(family=BETUTIPUS)),
        xaxis=dict(
            title=axis_title or (f"Érték ({unit}, {value_phrase})"
                                 if value_phrase and not percent
                                 else f"Érték ({unit})"),
            tickmode="array",
            tickvals=tick_values,
            ticktext=[fmt_osztas(v / scale) for v in tick_values],
            range=[minimum * 1.30 if minimum < 0 else 0,
                   maximum * 1.30 if maximum else 1],
            gridcolor="#EEF1F4"),
        yaxis=dict(categoryorder="array", categoryarray=labels,
                   autorange="reversed", automargin=True),
    )
    return fig


def ranked_bar_panel(items, title, key, explanation, percent=False,
                     axis_title=None, legend_items=None, figure=None):
    legend = ""
    if legend_items:
        legend = '<div class="abra-legenda">' + "".join(
            f'<span class="abra-legenda-elem">'
            f'<span class="abra-legenda-minta" '
            f'style="background:{color}"></span>'
            f'{html.escape(label)}</span>'
            for label, color in legend_items) + "</div>"
    st.markdown(
        f'<div class="abra-cim">{html.escape(title)}</div>'
        f'{legend}'
        f'<div class="abra-magyarazat">{html.escape(explanation)}</div>',
        unsafe_allow_html=True,
    )
    abra_plotly(figure if figure is not None else
                overview_ranked_bar_figure(
                    items, percent=percent, axis_title=axis_title,
                    value_phrase=_chart_phrases()["price_phrase"]),
                key=key)


def stacked_ranked_bar_figure(rows, percent=False, axis_title=None,
                              value_phrase=None):
    """Ranked horizontal bars stacked by domain.

    rows: [(label, goods_value, services_value)] already in the
    display unit (EUR or %).  One annotation per bar: the total.
    A remainder row (label "Egyéb / meg nem nevezett") is grey.
    """
    labels = [row[0] for row in rows]
    totals = [row[1] + row[2] for row in rows]
    maximum = max(totals, default=0)
    minimum = min(totals, default=0)
    scale, unit = (1, "%") if percent else overview_eur_scale(totals)
    fig = go.Figure()
    for index, (name, color) in enumerate(
            (("Termékek", OVERVIEW_VIRIDIS[0]),
             ("Szolgáltatások", OVERVIEW_VIRIDIS[6]))):
        values = [row[1 + index] for row in rows]
        fig.add_trace(go.Bar(
            x=values, y=labels, orientation="h", name=name,
            marker_color=[EGYEB_SZIN if label == "Egyéb / meg nem nevezett"
                          else color for label in labels],
            customdata=[fmt_szazalek(v) if percent else fmt_eur(v)
                        for v in values],
            hovertemplate=("%{y}<br>" + name +
                           ": %{customdata}<extra></extra>"),
            cliponaxis=False,
        ))
    for label, total in zip(labels, totals):
        fig.add_annotation(
            x=total, y=label,
            text=fmt_szazalek(total) if percent else fmt_eur(total),
            showarrow=False, xanchor="left", xshift=6,
            font=dict(size=11, color="#1A1A1A", family=BETUTIPUS))
    tick_limit = maximum if maximum else scale
    tick_values = [tick_limit * step / 4 for step in range(5)]
    if minimum < 0:
        tick_values = [minimum] + tick_values
    fig.update_layout(
        barmode="relative",
        height=max(OVERVIEW_CHART_HEIGHT, 175 + len(rows) * 28),
        margin=dict(l=12, r=105, t=8, b=52),
        showlegend=False,
        font=dict(family=BETUTIPUS, color="#1A1A1A"),
        hoverlabel=dict(font=dict(family=BETUTIPUS)),
        xaxis=dict(
            title=axis_title or (f"Érték ({unit}, {value_phrase})"
                                 if value_phrase and not percent
                                 else f"Érték ({unit})"),
            tickmode="array",
            tickvals=tick_values,
            ticktext=[fmt_osztas(v / scale) for v in tick_values],
            range=[minimum * 1.30 if minimum < 0 else 0,
                   maximum * 1.30 if maximum else 1],
            gridcolor="#EEF1F4"),
        yaxis=dict(categoryorder="array", categoryarray=labels,
                   autorange="reversed", automargin=True),
    )
    return fig



def overview_trade_chart(data, periods, bontas, percent=False,
                         balance_values=None, percent_label=None,
                         price_phrase=None, balance_phrase=None):
    totals = flow_totals(data, periods)
    exports = [totals[p][2] for p in periods]
    imports = [totals[p][1] for p in periods]
    balance = balance_values if balance_values is not None else \
        [totals[p]["balance"] for p in periods]
    labels = [idoszak_cimke(p, bontas) for p in periods]
    colors = [OVERVIEW_VIRIDIS[0], OVERVIEW_VIRIDIS[6], BALANCE_COLOR]
    fmt = fmt_szazalek if percent else fmt_eur
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Bar(
        x=labels, y=exports, name="Kivitel", marker_color=colors[0],
        customdata=[fmt(v) for v in exports],
        hovertemplate="%{x}<br>Kivitel: %{customdata}<extra></extra>"),
        secondary_y=False)
    fig.add_trace(go.Bar(
        x=labels, y=[-v for v in imports], name="Behozatal",
        marker_color=colors[1],
        customdata=[fmt(v) for v in imports],
        hovertemplate="%{x}<br>Behozatal: %{customdata}<extra></extra>"),
        secondary_y=False)
    # Egyenleg always in euros, even in % értéktípus modes.
    fig.add_trace(go.Scatter(
        x=labels, y=balance, name="Kereskedelmi egyenleg",
        mode="lines+markers", line=dict(color=colors[2], width=3),
        marker=dict(size=6),
        customdata=[fmt_eur(v) for v in balance],
        hovertemplate="%{x}<br>Kereskedelmi egyenleg: %{customdata}<extra></extra>"),
        secondary_y=True)
    left_ticks, left_text, left_range, left_unit = overview_axis_ticks(
        exports + [-v for v in imports], percent=percent)
    right_ticks, right_text, right_range, right_unit = overview_axis_ticks(
        balance, percent=False)
    fig.update_layout(
        barmode="relative", height=OVERVIEW_CHART_HEIGHT,
        margin=dict(l=56, r=58, t=10, b=70), showlegend=False,
        font=dict(family=BETUTIPUS, color="#1A1A1A"),
        hoverlabel=dict(font=dict(family=BETUTIPUS)),
        plot_bgcolor="white", paper_bgcolor="white")
    tick_vals, tick_text_x = _thin_tick_labels(labels)
    fig.update_xaxes(title_text=f"Időszak ({bontas.lower()} bontás)",
                     tickangle=-45, automargin=True, gridcolor="#EEF1F4",
                     tickmode="array", tickvals=tick_vals,
                     ticktext=tick_text_x,
                     categoryorder="array", categoryarray=labels)
    left_title = (f"Kivitel / behozatal ({percent_label})"
                  if percent and percent_label else
                  f"Kivitel / behozatal ({left_unit}"
                  + (f", {price_phrase})" if price_phrase else ")"))
    fig.update_yaxes(title_text=left_title,
                     tickmode="array", tickvals=left_ticks,
                     ticktext=left_text, range=left_range,
                     gridcolor="#EEF1F4", secondary_y=False)
    fig.update_yaxes(
        title_text=f"Egyenleg ({right_unit}"
        + (f", {balance_phrase})" if balance_phrase else ")"),
                     tickmode="array", tickvals=right_ticks,
                     ticktext=right_text, range=right_range,
                     showgrid=False, secondary_y=True)
    return fig


def overview_balance_chart(series, periods, bontas, percent=False,
                           balance_phrase=None):
    """series: [(name, {period: balance})] lines, always in euros.

    ``percent`` is accepted for call-site symmetry but ignored:
    egyenleg never responds to the % értéktípus options.
    """
    labels = [idoszak_cimke(p, bontas) for p in periods]
    colors = [OVERVIEW_VIRIDIS[0], OVERVIEW_VIRIDIS[6], OVERVIEW_VIRIDIS[3]]
    fmt = fmt_eur
    fig = go.Figure()
    all_values = []
    for index, (name, values_by_period) in enumerate(series):
        values = [values_by_period.get(p, float("nan")) for p in periods]
        all_values.extend(v for v in values if pd.notna(v))
        fig.add_trace(go.Scatter(
            x=labels, y=values, name=name, mode="lines+markers",
            line=dict(color=colors[index % len(colors)], width=3),
            marker=dict(size=6),
            customdata=[fmt(v) for v in values],
            hovertemplate="%{x}<br>%{fullData.name}: %{customdata}<extra></extra>"))
    ticks, tick_text, axis_range, unit = overview_axis_ticks(
        all_values, percent=False)
    fig.update_layout(
        height=OVERVIEW_CHART_HEIGHT,
        margin=dict(l=56, r=18, t=10, b=70), showlegend=False,
        font=dict(family=BETUTIPUS, color="#1A1A1A"),
        hoverlabel=dict(font=dict(family=BETUTIPUS)),
        plot_bgcolor="white", paper_bgcolor="white")
    tick_vals, tick_text_x = _thin_tick_labels(labels)
    fig.update_xaxes(title_text=f"Időszak ({bontas.lower()} bontás)",
                     tickangle=-45, automargin=True, gridcolor="#EEF1F4",
                     tickmode="array", tickvals=tick_vals,
                     ticktext=tick_text_x,
                     categoryorder="array", categoryarray=labels)
    fig.update_yaxes(
        title_text=f"Egyenleg ({unit}"
        + (f", {balance_phrase})" if balance_phrase else ")"),
        tickmode="array",
                     tickvals=ticks, ticktext=tick_text, range=axis_range,
                     gridcolor="#EEF1F4", zeroline=True,
                     zerolinecolor="#7A8793")
    return fig


def contribution_chart(data, periods, bontas, percent=False,
                       balance_values=None, percent_label=None,
                       price_phrase=None, balance_phrase=None):
    """Stacked goods/services export (+) / import (-) + balance line."""
    labels = [idoszak_cimke(p, bontas) for p in periods]
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    colors = {"Termékek": OVERVIEW_VIRIDIS[0],
              "Szolgáltatások": OVERVIEW_VIRIDIS[6]}
    all_values = []
    stacked_by_period = {p: [] for p in periods}
    for domain in ("Termékek", "Szolgáltatások"):
        subset = data[data["domain"] == domain]
        totals = flow_totals(subset, periods)
        for flow, sign, suffix in ((2, 1, "kivitel"), (1, -1, "behozatal")):
            values = [sign * totals[p][flow] for p in periods]
            all_values.extend(values)
            for period, value in zip(periods, values):
                stacked_by_period[period].append(value)
            fig.add_trace(go.Bar(
                x=labels, y=values, name=f"{domain} — {suffix}",
                marker_color=colors[domain],
                opacity=1.0 if flow == 2 else 0.55,
                customdata=[fmt_szazalek(abs(v)) if percent else fmt_eur(abs(v))
                            for v in values],
                hovertemplate=f"%{{x}}<br>{domain} {suffix}: %{{customdata}}<extra></extra>"),
                secondary_y=False)
    if balance_values is not None:
        # Same teal balance line as the single-domain chart;
        # egyenleg always in euros.
        fig.add_trace(go.Scatter(
            x=labels, y=balance_values, name="Egyenleg összesen",
            mode="lines+markers",
            line=dict(color=BALANCE_COLOR, width=3), marker=dict(size=6),
            customdata=[fmt_eur(v) for v in balance_values],
            hovertemplate="%{x}<br>Egyenleg összesen: %{customdata}<extra></extra>"),
            secondary_y=True)
    # Range from stacked goods+services sums per period (audit H1:
    # the largest single segment clipped the 187bn stacked bar).
    stacked_min, stacked_max = _stacked_range(
        list(stacked_by_period.values()))
    ticks, tick_text, axis_range, unit = overview_axis_ticks(
        [stacked_min, stacked_max], percent=percent)
    fig.update_layout(
        barmode="relative", height=OVERVIEW_CHART_HEIGHT,
        margin=dict(l=56, r=58, t=10, b=70), showlegend=False,
        font=dict(family=BETUTIPUS, color="#1A1A1A"),
        hoverlabel=dict(font=dict(family=BETUTIPUS)),
        plot_bgcolor="white", paper_bgcolor="white")
    tick_vals, tick_text_x = _thin_tick_labels(labels)
    fig.update_xaxes(title_text=f"Időszak ({bontas.lower()} bontás)",
                     tickangle=-45, automargin=True, gridcolor="#EEF1F4",
                     tickmode="array", tickvals=tick_vals,
                     ticktext=tick_text_x,
                     categoryorder="array", categoryarray=labels)
    left_title = (f"Kivitel / behozatal ({percent_label})"
                  if percent and percent_label else
                  f"Kivitel / behozatal ({unit}"
                  + (f", {price_phrase})" if price_phrase else ")"))
    fig.update_yaxes(title_text=left_title, tickmode="array",
                     tickvals=ticks, ticktext=tick_text, range=axis_range,
                     gridcolor="#EEF1F4", zeroline=True,
                     zerolinecolor="#7A8793", secondary_y=False)
    if balance_values is not None:
        b_ticks, b_text, b_range, b_unit = overview_axis_ticks(
            [v for v in balance_values if pd.notna(v)], percent=False)
        fig.update_yaxes(
            title_text=f"Egyenleg ({b_unit}"
            + (f", {balance_phrase})" if balance_phrase else ")"),
                         tickmode="array", tickvals=b_ticks,
                         ticktext=b_text, range=b_range, showgrid=False,
                         secondary_y=True)
    return fig


# ---------- KPI-kártyák ----------
def kpi_kartya(cim, ertek_szoveg, delta_szoveg, delta_ert, al_szoveg,
               compact=False):
    if delta_ert is None:
        delta_html = '<div class="kpi-delta kpi-delta-null">—</div>'
    else:
        # Every KPI card: green for a positive YoY change, red for
        # a negative one, neutral grey for zero / no comparison.
        css = delta_osztaly(delta_ert)
        delta_html = (f'<div class="kpi-delta {css}">'
                      f'{html.escape(delta_szoveg)}</div>')
    st.markdown(
        f'<div class="kpi-kartya{" kpi-kartya-compact" if compact else ""}">'
        f'<div class="kpi-cim">{html.escape(cim)}</div>'
        f'<div class="kpi-ertek">{html.escape(ertek_szoveg)}</div>'
        f'{delta_html}<div class="kpi-al">{html.escape(al_szoveg)}</div></div>',
        unsafe_allow_html=True,
    )


def _gdp_previous_denominator(period, bontas):
    """Previous-year GDP denominator matching the like-for-like trade
    window: when the current period is incomplete, the previous
    GDP is scaled by the observed fraction so the pp delta compares
    like with like instead of subset trade vs full-year GDP."""
    previous = previous_year_period(period, bontas)
    gdp_prev = gdp_for_period(previous, bontas)
    if not gdp_prev:
        return None
    if bontas == "Éves":
        observed_months = [m for m in MONTHS if m[:4] == period]
        observed_quarters = [q for q in SERVICES_QUARTERS
                             if q[:4] == period]
        fraction = max(len(observed_months) / 12,
                       len(observed_quarters) / 4)
        if 0 < fraction < 1:
            return gdp_prev * fraction
    return gdp_prev


def kpi_card_values(kpi, period, bontas, world_current, world_previous,
                    titles=("Hazai kivitel", "Hazai behozatal",
                            "Hazai kereskedelmi egyenleg"),
):
    """(title, value, delta text, delta, subtitle) per KPI card,
    honouring the selected value type.

    A missing previous period (first period / no comparable year)
    propagates as None and renders "—" -- never as the current
    value itself (audit C5).
    """
    period_text = idoszak_cimke(period, bontas)
    cards = []
    for title, key, flow in ((titles[0], "kivitel", 2),
                             (titles[1], "behozatal", 1),
                             (titles[2], "egyenleg", None)):
        value = kpi[key]
        previous = kpi[f"{key}_elozo"]
        if key == "egyenleg":
            # Egyenleg only ever in euros (today's prices if that
            # értéktípus is selected, else current prices); the %
            # options do not convert it.
            change = kpi["egyenleg_valtozas"]
            cards.append((title, fmt_eur(value),
                          f"Változás: {fmt_eur_signed(change)} az előző év azonos időszakához képest",
                          None if change is None else
                          (0 if change == 0 else (1 if change > 0 else -1)),
                          period_text))
        elif ERTEKTIPUS == VALUE_GDP:
            gdp = gdp_for_period(period, bontas)
            gdp_prev = _gdp_previous_denominator(period, bontas)
            ratio = value / gdp * 100 if gdp else float("nan")
            ratio_prev = previous / gdp_prev * 100 \
                if previous is not None and gdp_prev else None
            delta = ratio - ratio_prev if ratio_prev is not None \
                and pd.notna(ratio) else None
            cards.append((title, fmt_szazalek(ratio),
                          f"{fmt_delta_pp(delta)} az előző év azonos időszakához képest",
                          delta, period_text))
        elif ERTEKTIPUS == VALUE_SHARE:
            denom = world_current.get(flow)
            denom_prev = (world_previous or {}).get(flow)
            share = value / denom * 100 if denom else float("nan")
            share_prev = previous / denom_prev * 100 \
                if previous is not None and denom_prev else None
            delta = share - share_prev if share_prev is not None \
                and pd.notna(share) else None
            cards.append((title, fmt_szazalek(share),
                          f"{fmt_delta_pp(delta)} az előző év azonos időszakához képest",
                          delta, period_text))
        else:
            delta = kpi[f"{key}_delta"]
            cards.append((title, fmt_eur(value),
                          f"{fmt_delta_szazalek(delta)} az előző év azonos időszakához képest",
                          delta, period_text))
    return cards


def render_kpi_row(kpi, period, bontas, world_current, world_previous,
                   titles=("Hazai kivitel", "Hazai behozatal",
                           "Hazai kereskedelmi egyenleg"),
                   compact=False):
    cards = kpi_card_values(kpi, period, bontas, world_current,
                            world_previous, titles=titles)
    columns = st.columns(3, gap="large")
    for index, (column, (title, value_text, delta_text, delta, sub)) in \
            enumerate(zip(columns, cards)):
        with column:
            kpi_kartya(title, value_text, delta_text, delta, sub,
                       compact=compact)


def top3_lista(cim, sorok, period_label, percent_denominator=None):
    html_parts = [f'<div class="lista-kartya"><div class="lista-cim">'
                  f'{html.escape(cim)}</div>']
    for nev, ert in sorok:
        if percent_denominator:
            ertek = fmt_szazalek(ert / percent_denominator * 100)
        else:
            ertek = fmt_eur(ert)
        html_parts.append(
            f'<div class="lista-sor"><span class="lista-nev">'
            f'{html.escape(str(nev))}</span><span class="lista-ertek">'
            f'{ertek}</span></div>')
    if not sorok:
        html_parts.append('<div class="lista-sor"><span class="lista-nev">'
                          'Nincs adat</span><span></span></div>')
    html_parts.append(f'<div class="kpi-al">{html.escape(period_label)}</div>')
    html_parts.append("</div>")
    st.markdown("".join(html_parts), unsafe_allow_html=True)


def breakdown_charts(frame, group_column, title_export, title_import,
                     domain, periods, bontas, world,
                     world_remainder=False, group_label="Csoport"):
    """Export/import stacked breakdown pair for a selection frame.

    With world_remainder, an explicit signed "Egyéb / meg nem
    nevezett" slice (world total minus detail sum) is added so the
    stack always sums to the full flow (audit M1/M2/M8).
    """
    agg = frame.rename(columns={group_column: "csoport"})
    agg = agg[["idoszak", "flow", "csoport", "value_eur"]]
    if world_remainder:
        detail = agg.groupby(["idoszak", "flow"], observed=True)[
            "value_eur"].sum().to_dict()
        remainder_rows = []
        for period in periods:
            for flow in (1, 2):
                world_value = (world or {}).get(period, {}).get(flow)
                if world_value is None:
                    continue
                remainder = world_value - detail.get((period, flow), 0.0)
                if abs(remainder) > 1.0:
                    remainder_rows.append({
                        "idoszak": period, "flow": flow,
                        "csoport": "Egyéb / meg nem nevezett",
                        "value_eur": remainder})
        if remainder_rows:
            agg = pd.concat([agg, pd.DataFrame(remainder_rows)],
                            ignore_index=True)
    agg = top_n_atcsoportositas(
        agg, N_KATEGORIA, remainder_label="Egyéb / meg nem nevezett")
    percent = is_percent_mode()
    columns = st.columns(2, gap="large")
    for column, flow, title in ((columns[0], 2, title_export),
                                (columns[1], 1, title_import)):
        subset = agg[agg["flow"] == flow]
        denominators = {
            p: (percent_denominator(domain, p, flow, bontas, world) or 0)
            for p in periods
        }
        phrase = value_type_phrase(
            ERTEKTIPUS, BASE_LABELS.get(domain), domain, flow=flow)
        x_title = f"Érték ({phrase})" if percent else "Érték"
        fig = halmozott_diagram(subset, title, percent, denominators,
                                x_title, bontas, domain=domain,
                                group_label=group_label)
        with column:
            abra_megjelenit(
                fig, title, percent,
                key=f"breakdown-{domain}-{flow}-{title}",
                domain=domain, periods=periods, bontas=bontas)


# ---------- Oldalsáv: globális beállítások ----------
# Page-widget selections are mirrored into "_saved_page_<key>" entries so
# they survive page/domain switches (Streamlit drops the state of
# widgets that were not rendered); before a widget is rendered its
# stored value is reconciled with the currently offered options.
PAGE_WIDGET_KEYS = (
    "geo_selected_partners", "category_selected",
    "services_category_selected", "comparison_mode",
    "comparison_partner_a", "comparison_partner_b",
    "comparison_category_a", "comparison_category_b",
    "query_countries", "query_categories", "query_services_categories",
    "query_flow",
)

_QUERY_PARAM_SLUGS = {
    "domain": {"termekek": "Termékek", "szolgaltatasok": "Szolgáltatások",
               "egyutt": "Együtt"},
    "page": {"attekintes": "Áttekintés", "foldrajzi": "Földrajzi bontás",
             "kategoria": "Kategóriabontás",
             "osszehasonlitas": "Összehasonlítás",
             "lekerdezes": "Lekérdezés", "modszertan": "Módszertan"},
    "frequency": {"havi": "Havi", "negyedeves": "Negyedéves", "eves": "Éves"},
    "value_type": {"folyo": VALUE_CURRENT, "valtozatlan": VALUE_CONSTANT,
                   "gdp": VALUE_GDP, "arany": VALUE_SHARE},
}


def _init_from_query_params():
    if st.session_state.get("_query_params_applied"):
        return
    st.session_state["_query_params_applied"] = True
    params = st.query_params
    for param, key in (("tartomany", "domain"), ("oldal", "page"),
                       ("gyakorisag", "frequency"),
                       ("ertektipus", "value_type")):
        slug = params.get(param)
        value = _QUERY_PARAM_SLUGS[key].get(slug) if slug else None
        if value:
            st.session_state[key] = value


def _write_query_params(domain, page, bontas, value_type):
    reverse = {key: {v: k for k, v in mapping.items()}
               for key, mapping in _QUERY_PARAM_SLUGS.items()}
    st.query_params["tartomany"] = reverse["domain"][domain]
    st.query_params["oldal"] = reverse["page"][page]
    st.query_params["gyakorisag"] = reverse["frequency"][bontas]
    st.query_params["ertektipus"] = reverse["value_type"][value_type]


def save_widget_state(key):
    """Mirror one widget's value so it survives not being rendered."""
    if key in st.session_state:
        value = st.session_state[key]
        st.session_state[f"_saved_page_{key}"] = (
            list(value) if isinstance(value, list) else value)


def persist_page_widget_state():
    for key in PAGE_WIDGET_KEYS:
        save_widget_state(key)


def stored_widget_value(key, default=None):
    if key in st.session_state:
        return st.session_state[key]
    return st.session_state.get(f"_saved_page_{key}", default)


def ensure_widget_state(key, options, default, multiple=False):
    """Reconcile a stored selection with the offered options.

    Call before rendering the widget; sets both the widget key and its
    saved mirror, and returns the reconciled value.
    """
    stored = stored_widget_value(key, default)
    if multiple:
        value = reconcile_selection(stored, options, default)
    else:
        value = reconcile_single(stored, options, default)
    if selection_reset_to_default(stored, options, default):
        # Silent widening/narrowing back to the default is surfaced
        # in the warnings block instead of happening invisibly.
        resets = st.session_state.setdefault("_selection_resets", [])
        if key not in resets:
            resets.append(key)
    st.session_state[key] = list(value) if isinstance(value, list) else value
    save_widget_state(key)
    return value


def update_selections_for_level():
    """Remap category selections when the goods level changes.

    Goods selections are remapped through the goods taxonomy;
    comparison categories follow the domain they were chosen in
    (pooled labels in Együtt view).  Services have no level, so
    their selections are only normalised: a stored legacy
    overview-level label expands to the detailed categories it
    covered, a detailed selection is untouched.
    """
    previous = normalize_goods_level(st.session_state.get(
        "_previous_goods_level",
        st.session_state.get("_previous_joint_level", GOODS_LEVELS[1])))
    current = normalize_goods_level(st.session_state["category_level"])
    st.session_state["_previous_goods_level"] = current

    def remap(key, function):
        stored = stored_widget_value(key)
        if stored is None:
            return
        mapped = function(stored, previous, current)
        st.session_state[key] = mapped
        save_widget_state(key)

    for key in ("services_category_selected", "query_services_categories"):
        remap(key, remap_service_selection)
    if previous == current:
        return
    for key in ("category_selected", "query_categories"):
        remap(key, remap_goods_selection)
    comparison_domain = st.session_state.get(
        "_comparison_category_domain", "Termékek")
    if comparison_domain == "Együtt":
        function = remap_pooled_selection
    elif comparison_domain == "Szolgáltatások":
        function = remap_service_selection
    else:
        function = remap_goods_selection
    for key in ("comparison_category_a", "comparison_category_b"):
        remap(key, function)


def base_price_labels():
    """ONE constant-price base label for every domain.

    The base is the common base quarter (latest quarter observed in
    both deflators), so Termékek, Szolgáltatások and Együtt always
    show the same label, e.g. '2026 Q2'.
    """
    if COMMON_BASE_QUARTER:
        label = constant_price_label(COMMON_BASE_QUARTER, "Negyedéves")
        return {domain: label for domain in DOMAINS}
    labels = {}
    if HAS_GOODS_DEFLATOR:
        latest = sorted(CATALOG["indices_goods"]["period"].unique())[-1]
        labels["Termékek"] = constant_price_label(latest, "Havi")
    if HAS_SERVICES_DEFLATOR:
        latest = sorted(CATALOG["indices_services"]["period"].unique())[-1]
        labels["Szolgáltatások"] = constant_price_label(latest, "Negyedéves")
    if "Termékek" in labels and "Szolgáltatások" in labels:
        labels["Együtt"] = (f"termékek: {labels['Termékek']}; "
                            f"szolgáltatások: {labels['Szolgáltatások']}")
    return labels


BASE_LABELS = base_price_labels()

_init_from_query_params()

with st.sidebar:
    st.markdown("### Adatkör")
    ensure_widget_state("domain", list(DOMAINS), "Termékek")
    DOMAIN = st.radio(
        "Adatkör", list(DOMAINS), key="domain",
        format_func=domain_label,
        label_visibility="collapsed",
        help="Termékforgalom, szolgáltatásforgalom, vagy a teljes "
             "külkereskedelem (a kettő együtt). "
             "Szolgáltatásoknál az ország- és kategóriabontás együtt "
             "csak éves adatból érhető el.",
        on_change=persist_page_widget_state,
    )
    st.markdown("### Oldal kiválasztása")
    ensure_widget_state("page", PAGES, PAGES[0])
    OLDAL = st.radio(
        "Oldal", PAGES, key="page", label_visibility="collapsed",
        help="Váltás az áttekintés, a bontások, az összehasonlítás, a "
             "lekérdezés és a módszertan között.",
        on_change=persist_page_widget_state,
    )
    st.markdown("---")
    st.markdown("### Beállítások")
    # On Módszertan the settings do not change the content: show
    # them disabled (state is preserved) instead of as dead controls.
    SETTINGS_DISABLED = OLDAL == "Módszertan"
    if SETTINGS_DISABLED:
        st.markdown(
            '<div class="sidebar-data-note">A beállítások ezen az '
            'oldalon nem módosítják a tartalmat.</div>',
            unsafe_allow_html=True)

    allowed_freq = allowed_frequencies(DOMAIN, OLDAL)

    def _remember_frequency():
        # User choice: remember it as the preference.  (The old code
        # overwrote the widget value from the preference before
        # rendering, so every click jumped back to negyedéves.)
        st.session_state["_frequency_preference"] = \
            st.session_state["frequency"]
        st.session_state["_frequency_forced"] = False

    # Forced-annual breakdown pages must not destroy the stored
    # preference: it is restored once, when a page offering a real
    # choice is shown again.  A manual choice always wins.
    preference = st.session_state.get("_frequency_preference")
    if len(allowed_freq) == 1:
        st.session_state["frequency"] = allowed_freq[0]
        st.session_state["_frequency_forced"] = True
    elif st.session_state.get("_frequency_forced") and \
            preference in allowed_freq:
        st.session_state["frequency"] = preference
        st.session_state["_frequency_forced"] = False
    elif st.session_state.get("frequency") not in allowed_freq:
        # Current choice not offered here (e.g. Havi under
        # Szolgáltatások): fall back for now, restore the
        # preference when it is offered again.
        if preference in allowed_freq:
            st.session_state["frequency"] = preference
        else:
            st.session_state["frequency"] = (
                "Negyedéves" if "Negyedéves" in allowed_freq
                else allowed_freq[0])
            if preference:
                st.session_state["_frequency_forced"] = True
    BONTAS = st.radio(
        "Időbeli bontás", list(allowed_freq), key="frequency",
        on_change=_remember_frequency,
        # One-option radio (annual-only breakdowns) is not a choice.
        disabled=SETTINGS_DISABLED or len(allowed_freq) == 1,
        help="Milyen időegységben mutassuk az adatokat: havonta, "
             "negyedévente vagy évente. Finomabb bontásra váltva a "
             "kezdő időszak az elejétől indul, a záró a legfrissebb "
             "elérhető időszak lesz; durvább bontásra váltva a "
             "kiválasztott időszakokat tartalmazó negyedév, illetve "
             "év lesz a kezdő és a záró időszak. Havi bontás csak "
             "termékeknél van; a szolgáltatások ország- és "
             "kategóriabontása együtt csak éves adatból érhető el.",
    )
    if len(allowed_freq) > 1 and \
            "_frequency_preference" not in st.session_state:
        st.session_state["_frequency_preference"] = BONTAS

    # Period range: one pair of keys for every domain/page/frequency,
    # converted and clamped when the aggregation or the available
    # window changes, so the chosen range carries over logically.
    options = period_options(DOMAIN, OLDAL, BONTAS)
    previous_frequency = st.session_state.get("_previous_frequency", BONTAS)
    if not options:
        START_PERIOD = END_PERIOD = None
        IDOSZAKOK = []
    else:
        default_start = previous_year_period(options[-1], BONTAS)
        if default_start not in options:
            default_start = options[0]
        stored_start = st.session_state.get("time_start", default_start)
        stored_end = st.session_state.get("time_end", options[-1])
        start, end = reconcile_period_range(
            stored_start, stored_end, options,
            from_frequency=previous_frequency, to_frequency=BONTAS)
        st.session_state["time_start"] = start
        st.session_state["time_end"] = end
        START_PERIOD = st.selectbox(
            "Kezdő időszak", options, key="time_start",
            disabled=SETTINGS_DISABLED,
            format_func=lambda p: idoszak_cimke(p, BONTAS),
            help="A vizsgált időszak kezdete a kiválasztott bontásban.")
        end_options = [p for p in options if p >= START_PERIOD]
        if st.session_state.get("time_end") not in end_options:
            st.session_state["time_end"] = reconcile_period_range(
                START_PERIOD, st.session_state.get("time_end"),
                end_options)[1]
        END_PERIOD = st.selectbox(
            "Záró időszak", end_options, key="time_end",
            disabled=SETTINGS_DISABLED,
            format_func=lambda p: idoszak_cimke(p, BONTAS),
            help="A vizsgált időszak vége a kiválasztott bontásban.")
        IDOSZAKOK = [p for p in options if START_PERIOD <= p <= END_PERIOD]
    st.session_state["_previous_frequency"] = BONTAS

    # Value type: GDP % is only offered when every selected period has
    # GDP data; if it was selected and the range moved beyond the GDP
    # window, fall back to current prices (noted in the warnings block).
    has_deflator = (
        HAS_GOODS_DEFLATOR if DOMAIN == "Termékek"
        else HAS_SERVICES_DEFLATOR if DOMAIN == "Szolgáltatások"
        else HAS_GOODS_DEFLATOR and HAS_SERVICES_DEFLATOR)
    GDP_MISSING = gdp_missing_periods(
        IDOSZAKOK, BONTAS, CATALOG["gdp_quarterly"], CATALOG["gdp_annual"])
    value_options = value_type_options(
        allowed_value_types(BONTAS, has_deflator=has_deflator,
                            has_gdp=HAS_GDP),
        IDOSZAKOK, BONTAS, CATALOG["gdp_quarterly"], CATALOG["gdp_annual"])
    # GDP% auto-fallback remembers the preference and restores it
    # when the range covers GDP data again (instead of silently
    # staying on current prices forever).
    if st.session_state.get("_gdp_auto_switched") and \
            VALUE_GDP in value_options:
        st.session_state["value_type"] = VALUE_GDP
        st.session_state["_gdp_auto_switched"] = False
    selected_value_type, value_type_switched = reconcile_value_type(
        st.session_state.get("value_type", VALUE_CURRENT), value_options)
    GDP_SWITCHED = value_type_switched and GDP_MISSING
    if GDP_SWITCHED:
        st.session_state["_gdp_auto_switched"] = True
    st.session_state["value_type"] = selected_value_type

    def value_type_label(value):
        if value == VALUE_CONSTANT:
            label = BASE_LABELS.get(DOMAIN, "")
            return f"Változatlan árakon ({label})" if label else "Változatlan árakon"
        return value

    ERTEKTIPUS = st.radio(
        "Értéktípus", value_options, key="value_type",
        disabled=SETTINGS_DISABLED,
        format_func=value_type_label,
        help="Hogyan fejezzük ki az értékeket: folyó áron euróban; "
             "változatlan árakon, vagyis az árak változását kiszűrve; "
             "a GDP százalékában (csak ha a kiválasztott időszak "
             "minden részére van GDP-adat); vagy a teljes forgalom "
             "arányában. Az egyenleg mindig euróban szerepel "
             "(százalékos nézetben folyó áron).",
    )

    # Categorisation-level selector for goods only; services always
    # use their 13 detailed categories.
    if "category_level" not in st.session_state:
        legacy = st.session_state.get("product_level", "Részletes szint")
        st.session_state["category_level"] = normalize_goods_level(legacy)
    ensure_widget_state("category_level", list(GOODS_LEVELS),
                        "Részletes szint")
    if "_previous_goods_level" not in st.session_state:
        st.session_state["_previous_goods_level"] = normalize_goods_level(
            st.session_state.get(
                "_previous_joint_level",
                st.session_state["category_level"]))
    if DOMAIN in ("Termékek", "Együtt") and OLDAL != "Módszertan":
        GOODS_LEVEL = normalize_goods_level(st.selectbox(
            "Termékkategóriák szintje", list(GOODS_LEVELS),
            key="category_level",
            on_change=update_selections_for_level,
            help="Áttekintő szint: kevés, tág termékkategória. Részletes "
                 "szint: sok, szűk termékkategória. A beállítás csak a "
                 "termékekre vonatkozik; a szolgáltatások mindig a "
                 f"{len(service_categories())} részletes kategóriában "
                 "jelennek meg.",
        ))
    else:
        GOODS_LEVEL = normalize_goods_level(
            st.session_state.get("category_level", "Részletes szint"))
    PRODUCT_LEVEL = goods_level_for(GOODS_LEVEL)
    ensure_widget_state("number_categories", list(range(3, 16)), 5)
    if OLDAL in BREAKDOWN_PAGES:
        N_KATEGORIA = st.selectbox(
            "Megjelenített csoportok száma", list(range(3, 16)),
            key="number_categories",
            help="A bontási diagramokon külön megjelenített legnagyobb "
                 "országok, illetve kategóriák száma; a többi „Egyéb / "
                 "meg nem nevezett” néven összesítve szerepel.")
    else:
        N_KATEGORIA = st.session_state.get("number_categories", 5)

    st.markdown('<div class="sidebar-source">Forrás: KSH</div>', unsafe_allow_html=True)

_write_query_params(DOMAIN, OLDAL, BONTAS, ERTEKTIPUS)
LEGFRISSEBB = IDOSZAKOK[-1] if IDOSZAKOK else None


# ---------- Figyelmeztetések: egyetlen blokk a cím fölött ----------
def _period_text(period, bontas):
    return period_label_long_hu(period, bontas)


def _vintage_period_text(raw):
    text = str(raw or "—")
    match = re.fullmatch(r"(\d{4})Q([1-4])", text)
    if match:
        return _period_text(f"{match.group(1)}-Q{match.group(2)}",
                            "Negyedéves")
    if re.fullmatch(r"\d{4}-\d{2}", text):
        return _period_text(text, "Havi")
    if re.fullmatch(r"\d{4}", text):
        return f"{text}."
    return text


def collect_warnings():
    """Every page-relevant note, as one list for the top block.

    Nothing else in the main area renders warnings or notes; chart
    titles/legends and section introductions are the only other text.
    """
    warnings = []

    def add(text):
        if text and text not in warnings:
            warnings.append(text)

    if not MONTHS and not HAS_SERVICES:
        add("Az adatok nem találhatók, ezért az oldal nem jeleníthető meg.")
        return warnings
    if DOMAIN != "Termékek" and not HAS_SERVICES:
        add("A szolgáltatásadatok még nem érhetők el. A termékforgalom a "
            "Termékek nézetben vizsgálható; a szolgáltatások és a "
            'teljes külkereskedelem '
            "nézetek az adatok megjelenésekor válnak elérhetővé.")
        return warnings
    if not IDOSZAKOK:
        add("A kiválasztott beállításokhoz nincs elérhető időszak.")
        return warnings

    # A dataset whose expected period has not landed past its
    # window (+2d grace), from the persisted missed_release state
    # or the expected window -- the old branch checked status
    # values that are never emitted, so it was dead (audit Med).
    # Phrased by period availability, never by an update date.
    from datetime import date as _date, timedelta as _timedelta
    _today = _date.today()
    # Only datasets the current view actually uses: no GDP/MNB
    # warning on a folyó áras termék page, etc.
    _relevant = {
        "goods_monthly": DOMAIN in ("Termékek", "Együtt"),
        "services_quarterly": DOMAIN in ("Szolgáltatások", "Együtt"),
        "services_annual_cross": DOMAIN in ("Szolgáltatások", "Együtt")
            and BONTAS == "Éves",
        "price_goods_ke": ERTEKTIPUS == VALUE_CONSTANT
            and DOMAIN in ("Termékek", "Együtt"),
        "price_services_sg": ERTEKTIPUS == VALUE_CONSTANT
            and DOMAIN in ("Szolgáltatások", "Együtt"),
        "gdp_quarterly": ERTEKTIPUS == VALUE_GDP,
        "mnb_eur_huf": ERTEKTIPUS in (VALUE_GDP, VALUE_CONSTANT),
    }
    for dataset_id, label in (
            ("goods_monthly", "A termékadatok"),
            ("services_quarterly", "A szolgáltatásadatok"),
            ("services_annual_cross",
             "A szolgáltatások éves bontásának adatai"),
            ("price_goods_ke", "A termékárindexek"),
            ("price_services_sg", "A szolgáltatási árak"),
            ("gdp_quarterly", "A GDP-adatok"),
            ("mnb_eur_huf", "Az MNB-árfolyamok")):
        if not _relevant[dataset_id]:
            continue
        vintage = CATALOG["infos"][dataset_id]["vintage"] or {}
        missed = vintage.get("missed_release") or {}
        window_end = missed.get("window_end") or (
            vintage.get("expected_window") or {}).get("end")
        expected = missed.get("expected_period") or vintage.get(
            "expected_next_period")
        latest = vintage.get("latest_period")
        overdue = False
        if missed and expected and latest and str(latest) < str(expected):
            overdue = True
        elif window_end and expected and latest and \
                str(latest) < str(expected):
            try:
                overdue = _today > _date.fromisoformat(
                    window_end) + _timedelta(days=2)
            except ValueError:
                overdue = False
        if overdue:
            add(f"{label} legutóbbi elérhető időszaka: "
                f"{_vintage_period_text(latest)}. A következő időszak "
                f"({_vintage_period_text(expected)}) adata még nem "
                "érhető el; megjelenésekor automatikusan bekerül az "
                "oldalra.")

    # Selection resets (stored value no longer offered -> default):
    # detect here, before page widgets render, so the note appears
    # in the same run.
    _reset_keys = list(st.session_state.pop("_selection_resets", []))
    for _key, _default in (("geo_selected_partners", ["Világ összesen"]),
                           ("query_countries",
                            ["Németország", "Ausztria"])):
        _stored = stored_widget_value(_key)
        if _stored and selection_reset_to_default(
                _stored, partner_options(DOMAIN, OLDAL, BONTAS), _default):
            _reset_keys.append(_key)
    for key in _reset_keys:
        add("Egy korábbi kiválasztás a jelenlegi beállításokkal nem "
            "érhető el, ezért az alapértelmezett kiválasztást "
            "mutatjuk. A kiválasztás módosítható az oldalon.")
        break

    if OLDAL == "Módszertan":
        return warnings

    if GDP_SWITCHED:
        add("A GDP százalékában kifejezett érték a kiválasztott időszak "
            "egészére nem számítható, mert egy részére még nincs "
            "GDP-adat. Ezért folyó áras értékeket mutatunk. Ha az "
            "időszakot a GDP-adatokkal lefedett részre szűkíti, a GDP "
            "százalékában nézet újra választható lesz.")
    elif GDP_MISSING and BONTAS != "Havi" and \
            st.session_state.get("_gdp_auto_switched"):
        add("A GDP százalékában nézet jelenleg nem választható, mert a "
            "kiválasztott időszak egy részére még nincs GDP-adat. "
            "Szűkebb időszakkal újra elérhető lesz.")
    if not has_deflator:
        add("A változatlan árakon kifejezett értékhez árindexadat szükséges, "
            "amely ehhez az adatkörhöz még nem érhető el.")
    if ERTEKTIPUS == VALUE_CONSTANT and BASE_LABELS.get(DOMAIN):
        add(f"Az értékek változatlan árakon szerepelnek "
            f"({BASE_LABELS[DOMAIN]}). Így az árak változása nem "
            "torzítja az időszakok összehasonlítását.")
    if ERTEKTIPUS == VALUE_GDP:
        gdp_periods = sorted(
            CATALOG["gdp_quarterly"] if BONTAS == "Negyedéves"
            else CATALOG["gdp_annual"])
        if gdp_periods:
            add("A kivitel és a behozatal a GDP százalékában "
                "szerepel; az egyenleg minden nézetben euróban, "
                "folyó áron látható. GDP-adat "
                f"{_period_text(gdp_periods[-1], BONTAS)} időszakig "
                "érhető el.")
    if ERTEKTIPUS == VALUE_SHARE:
        add("A kivitel a teljes kivitel, a behozatal a teljes "
            "behozatal arányában szerepel; az egyenleg minden "
            "nézetben euróban, folyó áron látható.")

    if DOMAIN != "Termékek" and OLDAL in BREAKDOWN_PAGES:
        add("Szolgáltatásoknál az ország- és kategóriabontás éves "
            f"adatokból készül ({SERVICES_YEARS[0]}-től érhető el), "
            "ezért ez az oldal éves bontásban látható. Az éves "
            "összesen és a kategóriarangsor az Áttekintés oldalon "
            f"{SERVICES_QUARTERS[0][:4]}-től elérhető.")

    if DOMAIN == "Együtt" and MONTHS and BONTAS != "Havi":
        goods_complete = complete_goods_periods(BONTAS)
        common = period_options("Együtt", OLDAL, BONTAS)
        if common and goods_complete and goods_complete[-1] > common[-1]:
            add(combined_banner_hu(common[-1], goods_complete[-1], BONTAS))

    if ERTEKTIPUS == VALUE_CONSTANT:
        for domain_name, trade_latest, native_frequency in (
                ("Termékek", MONTHS[-1] if MONTHS else None, "Havi"),
                ("Szolgáltatások",
                 SERVICES_QUARTERS[-1] if SERVICES_QUARTERS else None,
                 "Negyedéves")):
            if DOMAIN not in (domain_name, "Együtt"):
                continue
            deflator, _, provisional = deflator_at_frequency(
                domain_name, BONTAS, trade_latest)
            selected = [p for p in IDOSZAKOK if p in provisional]
            if deflator is not None and selected:
                add(provisional_warning_hu(
                    domain_name, selected[-1], BONTAS,
                    getattr(deflator, "frontier_native_period",
                            deflator.base_label_period),
                    carried_frequency=native_frequency))

    # Incomplete final period: the values cover only the observed
    # sub-periods, and every YoY delta is computed like-for-like
    # against the same sub-periods one year earlier
    # (previous_totals_for_kpi).  Goods are observed by month,
    # services by quarter.
    goods_incomplete = DOMAIN in ("Termékek", "Együtt") and \
        BONTAS != "Havi" and not like_for_like_previous(
            END_PERIOD, BONTAS, MONTHS, "Havi")["complete"]
    services_incomplete = DOMAIN in ("Szolgáltatások", "Együtt") and \
        BONTAS == "Éves" and not like_for_like_previous(
            END_PERIOD, BONTAS, SERVICES_QUARTERS, "Negyedéves")["complete"]
    if goods_incomplete and services_incomplete:
        add(f"A kiválasztott záró időszak "
            f"({_period_text(END_PERIOD, BONTAS)}) még nem teljes: "
            "az értékek a termékeknél csak a már elérhető hónapokat, "
            "a szolgáltatásoknál csak a már elérhető negyedéveket "
            "tartalmazzák. Az előző évhez viszonyított változást "
            "ugyanezen hónapok, illetve negyedévek előző évi "
            "értékeihez számítjuk.")
    elif goods_incomplete:
        add(f"A kiválasztott záró időszak "
            f"({_period_text(END_PERIOD, BONTAS)}) még nem teljes: "
            "az értékek csak a már elérhető hónapokat tartalmazzák. "
            "Az előző évhez viszonyított változást ugyanezen hónapok "
            "előző évi értékeihez számítjuk.")
    elif services_incomplete:
        add(f"A kiválasztott záró időszak "
            f"({_period_text(END_PERIOD, BONTAS)}) még nem teljes: "
            "az értékek csak a már elérhető negyedéveket tartalmazzák. "
            "Az előző évhez viszonyított változást ugyanezen "
            "negyedévek előző évi értékeihez számítjuk.")

    _latest_goods_seam = (GOODS_SEGMENTS[-1][1]
                          if len(GOODS_SEGMENTS) > 1 else None)
    if DOMAIN in ("Termékek", "Együtt") and _latest_goods_seam \
            and IDOSZAKOK[0] < month_to_period(_latest_goods_seam,
                                               BONTAS):
        add("A termék- és szolgáltatásadatok minden időszakban "
            "KSH-adatok; a módszertani változásokat a "
            "diagramok alatti lábjegyzetek jelzik; a részletek a "
            "Módszertan oldalon olvashatók.")

    # Interior gaps: a period inside the range with no data at all
    # would otherwise render as a silent zero.
    # Services partner marginal chained from 2010Q1 (KDA22+KDA42);
    # annual partner x category cross from 2017 (KDA02_W+KDA32_W).
    if DOMAIN in ("Szolgáltatások", "Együtt") and BONTAS == "Éves" \
            and OLDAL in BREAKDOWN_PAGES \
            and IDOSZAKOK[0] < SERVICES_YEARS[0]:
        add("A szolgáltatások ország és kategória szerinti együttes "
            f"bontása {SERVICES_YEARS[0]}-től érhető el; a korábbi "
            "évekre az "
            "áttekintésben a partner- és kategóriarangsor külön "
            "megtekinthető.")

    # Partner-selection resolution warnings (annual universe gaps).
    _selection_keys = {
        "Földrajzi bontás": "geo_selected_partners",
        "Lekérdezés": "query_countries",
    }
    if OLDAL in _selection_keys:
        stored = stored_widget_value(_selection_keys[OLDAL])
        if stored:
            for warning in resolve_partner_selection(
                    stored, DOMAIN, BONTAS, OLDAL)["warnings"]:
                add(warning)
    if OLDAL == "Összehasonlítás" and \
            stored_widget_value("comparison_mode", "Országokat") == "Országokat":
        for key in ("comparison_partner_a", "comparison_partner_b"):
            stored = stored_widget_value(key)
            if stored:
                for warning in resolve_partner_selection(
                        [stored], DOMAIN, BONTAS, OLDAL)["warnings"]:
                    add(warning)

    # Page-specific notes and predictable validation messages.
    if OLDAL == "Áttekintés":
        if DOMAIN == "Szolgáltatások" and BONTAS == "Negyedéves":
            add("Negyedévente a partner- és a kategóriabontás csak "
                "külön-külön érhető el, ezért a két rangsor nem "
                "kapcsolható össze egymással. A kettő együttes "
                "bontása éves adatokból készül.")
        if DOMAIN == "Együtt":
            add("A helyzetkép kategóriarangsorában a termék- és "
                "szolgáltatáskategóriák együtt szerepelnek; a két "
                "adatkört a sávok színe különbözteti meg.")
    elif OLDAL == "Földrajzi bontás":
        if stored_widget_value("geo_selected_partners") == []:
            add("Válasszon legalább egy országot vagy országcsoportot.")
    elif OLDAL == "Kategóriabontás":
        if DOMAIN in ("Termékek", "Együtt") and \
                stored_widget_value("category_selected") == []:
            add("Válasszon legalább egy termékkategóriát.")
        if DOMAIN in ("Szolgáltatások", "Együtt") and \
                stored_widget_value("services_category_selected") == []:
            add("Válasszon legalább egy szolgáltatáskategóriát.")
    elif OLDAL == "Összehasonlítás":
        mode = stored_widget_value("comparison_mode", "Országokat")
        keys = ("comparison_partner_a", "comparison_partner_b") \
            if mode == "Országokat" else \
            ("comparison_category_a", "comparison_category_b")
        first, second = (stored_widget_value(key) for key in keys)
        if first is not None and first == second:
            add("Válasszon két különböző elemet az összehasonlításhoz.")
    elif OLDAL == "Lekérdezés":
        if stored_widget_value("query_countries") == []:
            add("Válasszon legalább egy országot.")
        if DOMAIN in ("Termékek", "Együtt") and \
                stored_widget_value("query_categories") == []:
            add("Válasszon legalább egy termékkategóriát.")
        if DOMAIN in ("Szolgáltatások", "Együtt") and \
                stored_widget_value("query_services_categories") == []:
            add("Válasszon legalább egy szolgáltatáskategóriát.")
        if DOMAIN in ("Szolgáltatások", "Együtt") \
                and BONTAS == "Negyedéves":
            add("Negyedéves szolgáltatásadatoknál az ország- és "
                "kategóriabontás nem kapcsolható össze, ezért a "
                "táblázatban a szolgáltatássorok bontás szerint "
                "külön szerepelnek: összesen, kategóriák szerint és "
                "partnerek szerint. Ezt a „Bontás” oszlop jelöli. "
                "A három bontás sorai nem adhatók össze: ugyanazt a "
                "forgalmat mutatják háromféleképpen.")
    return warnings


WARNINGS = collect_warnings()
if WARNINGS:
    items = "".join(f"<li>{html.escape(text)}</li>" for text in WARNINGS)
    st.markdown(
        '<div class="figyelmeztetes-blokk">'
        '<div class="figyelmeztetes-cim">Fontos tudnivalók</div>'
        f"<ul>{items}</ul></div>",
        unsafe_allow_html=True)

# ---------- Fejléc ----------
st.markdown('<div class="focim">Hazai külkereskedelem</div>',
            unsafe_allow_html=True)
_subtitles = {
    "Termékek": "Magyarország termékkivitele és -behozatala",
    "Szolgáltatások": "Magyarország szolgáltatáskivitele és -behozatala",
    "Együtt": "Magyarország teljes külkereskedelme: termék- és "
              "szolgáltatásforgalom",
}
st.markdown(f'<div class="alcim">{_subtitles[DOMAIN]}</div>',
            unsafe_allow_html=True)

if not MONTHS and not HAS_SERVICES:
    st.stop()
if DOMAIN != "Termékek" and not HAS_SERVICES:
    st.stop()
if not IDOSZAKOK:
    st.stop()


# ---------- Közös oldal-segédek ----------
def totals_for_kpi(domain, period, bontas, partners=None, products=None,
                   categories=None, annual_cross=None):
    frame = domain_totals(domain, [period], bontas, partners=partners,
                          products=products, categories=categories,
                          annual_cross=annual_cross)
    if domain == "Együtt" and "domain" in frame.columns:
        frame = aggregate_frame(frame, ["idoszak", "flow"])
    return flow_totals(frame, [period])[period]


def _sum_flow_totals(frame, periods):
    """Flow totals summed over several native periods."""
    totals = flow_totals(frame, periods)
    exports = sum(totals[p][2] for p in periods)
    imports = sum(totals[p][1] for p in periods)
    return {1: imports, 2: exports, "balance": exports - imports}


def _goods_previous_totals(period, bontas, partners=None, products=None):
    """Like-for-like previous-year goods totals, or None if unavailable.

    An incomplete current period (e.g. annual 2026 with Jan-Oct
    observed, or 2026-Q4 with October only) is compared against the
    same months one year earlier, fetched at monthly grain -- never
    against the full previous year/quarter.  A complete period keeps
    the existing whole-period fetch.
    """
    info = like_for_like_previous(period, bontas, MONTHS, "Havi")
    if not info["observed_subperiods"] or len(
            info["previous_subperiods"]) != len(info["observed_subperiods"]):
        return None
    if info["complete"]:
        return totals_for_kpi(
            "Termékek", info["previous_period"], bontas,
            partners=partners, products=products)
    frame = goods_frame(info["previous_subperiods"], "Havi",
                        partners=partners, products=products)
    return _sum_flow_totals(frame, info["previous_subperiods"])


def _services_previous_totals(period, bontas, partners=None,
                              categories=None, annual_cross=None):
    """Like-for-like previous-year services totals, or None.

    Services are native quarterly: an incomplete annual period is
    compared against the same quarters one year earlier, fetched
    from the quarterly marginals (partner or category, matching the
    selection; KPI selections never cross both).  A complete period
    keeps the existing whole-period fetch, including the annual
    partner x category cross.
    """
    info = like_for_like_previous(
        period, bontas, SERVICES_QUARTERS, "Negyedéves")
    if not info["observed_subperiods"] or len(
            info["previous_subperiods"]) != len(info["observed_subperiods"]):
        return None
    if info["complete"]:
        if bontas == "Éves" and annual_cross and SERVICES_YEARS and \
                period in SERVICES_YEARS and \
                info["previous_period"] not in SERVICES_YEARS:
            # Current value comes from the annual cross, which has no
            # previous year: no comparable previous total.
            return None
        return totals_for_kpi(
            "Szolgáltatások", info["previous_period"], bontas,
            partners=partners, categories=categories,
            annual_cross=annual_cross)
    previous_quarters = info["previous_subperiods"]
    if partners is not None and categories is None:
        frame = services_frame(previous_quarters, "Negyedéves",
                               partners=partners,
                               group_dimension="partner")
    elif categories is not None and partners is None:
        frame = services_frame(previous_quarters, "Negyedéves",
                               categories=categories,
                               group_dimension="category")
    elif partners is None and categories is None:
        frame = services_frame(previous_quarters, "Negyedéves")
    else:
        # Partner x category cannot be split into quarters; this
        # combination does not occur in KPI selections.
        return totals_for_kpi(
            "Szolgáltatások", info["previous_period"], bontas,
            partners=partners, categories=categories)
    return _sum_flow_totals(frame, previous_quarters)


def previous_totals_for_kpi(domain, period, bontas, partners=None,
                            products=None, categories=None,
                            annual_cross=None):
    """Previous-year totals on a like-for-like sub-period basis.

    This is the single YoY comparison used by every KPI card
    (overview, geographic/category breakdowns and comparison), so
    the delta always matches the on-page note: only what is observed
    in the current period is taken into account from the previous
    period.  Együtt pools each domain's own like-for-like window
    (goods months, services quarters); if either domain has no
    comparable previous window, None is returned and no delta is
    shown at all (audit C5 -- never a zero sentinel).
    """
    if domain == "Termékek":
        return _goods_previous_totals(
            period, bontas, partners=partners, products=products)
    if domain == "Szolgáltatások":
        return _services_previous_totals(
            period, bontas, partners=partners,
            categories=categories, annual_cross=annual_cross)
    goods = _goods_previous_totals(
        period, bontas, partners=partners, products=products)
    services = _services_previous_totals(
        period, bontas, partners=partners, categories=categories,
        annual_cross=annual_cross)
    if goods is None or services is None:
        return None
    return {flow: goods[flow] + services[flow] for flow in (1, 2)} | {
        "balance": goods["balance"] + services["balance"]}


def previous_world_totals(domain, period, bontas, annual_cross=None):
    """Like-for-like previous-year world totals (share denominators)."""
    return previous_totals_for_kpi(domain, period, bontas,
                                   annual_cross=annual_cross)


def render_selection_kpis(domain, period, bontas, world, titles=None,
                          compact=False, annual_cross=None, **selection):
    current = totals_for_kpi(domain, period, bontas,
                             annual_cross=annual_cross, **selection)
    previous = previous_totals_for_kpi(
        domain, period, bontas, annual_cross=annual_cross, **selection)
    kpi = kpi_summary(current, previous)
    world_previous = previous_world_totals(
        domain, period, bontas, annual_cross=annual_cross)
    kwargs = {"compact": compact}
    if titles:
        kwargs["titles"] = titles
    render_kpi_row(kpi, period, bontas, world.get(period, {}),
                   world_previous, **kwargs)
    return kpi


def partner_multiselect(label, domain, key, default):
    options = partner_options(domain, OLDAL, BONTAS)
    ensure_widget_state(key, options, default, multiple=True)
    return st.multiselect(
        label, options, key=key,
        on_change=save_widget_state, args=(key,),
        format_func=partner_option_label,
        help="Válasszon egy vagy több országot vagy országcsoportot. "
             "Átfedő csoportok esetén az országok csak egyszer "
             "szerepelnek. A „Világ összesen” a teljes forgalmat "
             "jelenti, nem az országok összegét.")


def goods_category_multiselect(label, key, default_labels=None):
    options = product_categories(PRODUCT_LEVEL)
    default = default_labels if default_labels is not None else options
    ensure_widget_state(key, options, default, multiple=True)
    return st.multiselect(
        label, options, key=key,
        on_change=save_widget_state, args=(key,),
        help="A kategóriák a bal oldali beállításokban kiválasztott "
             "szint szerint jelennek meg.")


def services_category_multiselect(label, key, default_all=True):
    """The 13 detailed service categories; returns partition codes.

    A stored selection from before the service overview level was
    removed is first expanded to the detailed categories it covered,
    so it neither resets to the default nor silently widens.
    """
    options = service_categories()
    default = options if default_all else options[:2]
    stored = stored_widget_value(key)
    if stored is not None:
        normalised = normalize_service_selection(stored)
        st.session_state[key] = normalised
        save_widget_state(key)
    ensure_widget_state(key, options, default, multiple=True)
    chosen = st.multiselect(
        label, options, key=key,
        on_change=save_widget_state, args=(key,),
        help=f"A szolgáltatások mindig a {len(service_categories())} "
             "részletes kategóriában jelennek meg.")
    return service_codes_for_categories(chosen)


def percent_denominator_for(period, flow, world):
    """Denominator for percent value types (GDP or total flow)."""
    if ERTEKTIPUS == VALUE_GDP:
        return gdp_for_period(period, BONTAS)
    if ERTEKTIPUS == VALUE_SHARE:
        return world.get(period, {}).get(flow)
    return None


def ranked_panel_from_frame(frame, period, flow, dimension, limit, title,
                            key, name_map=None, kind_label="kategóriákat",
                            world=None, color_map=None, legend_items=None,
                            label_transform=None):
    """Ranked bar panel honouring the selected value type.

    Values are euros at current/today's prices, GDP % in GDP mode and
    share of the total flow in share mode.  Only that value is
    labelled on the bars.
    """
    denominator = (world or {}).get(period, {}).get(flow)
    items = ranked_items(frame, period, flow, dimension, limit, name_map,
                         denominator=denominator,
                         remainder_label="Egyéb / meg nem nevezett")
    percent = ERTEKTIPUS in (VALUE_GDP, VALUE_SHARE)
    if percent:
        denominator = percent_denominator_for(period, flow, world or {})
        if denominator:
            items = [(label, value / denominator * 100, share)
                     for label, value, share in items]
    if color_map:
        items = [(label, value, share, color_map.get(label))
                 for label, value, share in items]
    if label_transform:
        items = [(label_transform(item[0]),) + tuple(item[1:])
                 for item in items]
    phrase = value_type_phrase(
        ERTEKTIPUS, BASE_LABELS.get(DOMAIN), DOMAIN, flow=flow)
    axis_title = f"Érték ({phrase})" if percent else None
    if legend_items and any(
            item[0] == "Egyéb / meg nem nevezett" for item in items) \
            and not any(label == "Egyéb / meg nem nevezett"
                        for label, _c in legend_items):
        legend_items = list(legend_items) + [
            ("Egyéb / meg nem nevezett", EGYEB_SZIN)]
    ranked_bar_panel(
        items, title, key,
        f"Értékek {period_label_long_hu(period, BONTAS)} időszakban, "
        f"{phrase}. A sáv végén az érték áll. Az „Egyéb / meg nem "
        f"nevezett” a további {kind_label} és a nem részletezett "
        "forgalmat összesíti.",
        percent=percent, axis_title=axis_title,
        legend_items=legend_items)


def pooled_partner_ranked_panel(goods_frame_, services_frame_, period,
                                flow, limit, title, key, world):
    """Együtt country ranking: bars stacked goods/services per
    country, one annotation with the total (selected értéktípus)."""
    def totals(frame):
        selected = frame[(frame["idoszak"] == period)
                         & (frame["flow"] == flow)]
        return selected.groupby("partner", observed=True)[
            "value_eur"].sum().to_dict()
    goods = totals(goods_frame_)
    services = totals(services_frame_)
    codes = set(goods) | set(services)
    combined = sorted(
        codes,
        key=lambda code: (-(goods.get(code, 0.0)
                            + services.get(code, 0.0)),
                          display_partner_name(code)))
    top = combined[:limit]
    rows = [(display_partner_name(code), goods.get(code, 0.0),
             services.get(code, 0.0)) for code in top]
    world_total = (world or {}).get(period, {}).get(flow)
    if world_total is not None:
        remainder_goods = sum(
            value for code, value in goods.items() if code not in top)
        remainder_services = sum(
            value for code, value in services.items()
            if code not in top)
        # World total also carries unlisted/residual trade; put the
        # unexplained part on the goods segment of the remainder so
        # the stack still sums to the published total.
        remainder_goods += world_total - (
            sum(goods.values()) + sum(services.values()))
        if abs(remainder_goods + remainder_services) > 1.0:
            rows.append(("Egyéb / meg nem nevezett",
                         remainder_goods, remainder_services))
    percent = ERTEKTIPUS in (VALUE_GDP, VALUE_SHARE)
    if percent:
        denominator = percent_denominator_for(period, flow, world or {})
        if denominator:
            rows = [(label, g / denominator * 100,
                     s / denominator * 100) for label, g, s in rows]
    phrase = value_type_phrase(
        ERTEKTIPUS, BASE_LABELS.get(DOMAIN), DOMAIN, flow=flow)
    axis_title = f"Érték ({phrase})" if percent else None
    legend = [("Termékek", POOLED_COLORS["Termékek"]),
              ("Szolgáltatások", POOLED_COLORS["Szolgáltatások"])]
    if rows and rows[-1][0] == "Egyéb / meg nem nevezett":
        legend.append(("Egyéb / meg nem nevezett", EGYEB_SZIN))
    ranked_bar_panel(
        [], title, key,
        f"Értékek {period_label_long_hu(period, BONTAS)} időszakban, "
        f"{phrase}; a sávok termékekre és szolgáltatásokra bontva, "
        "a felirat az együttes érték. Az „Egyéb / meg nem nevezett” "
        "a további országokat és a nem részletezett forgalmat "
        "összesíti.",
        percent=percent, axis_title=axis_title, legend_items=legend,
        figure=stacked_ranked_bar_figure(
            rows, percent=percent, axis_title=axis_title,
            value_phrase=phrase))


def percent_transformed(frame, bontas, world=None):
    """Express values in GDP % / share % for time-series charts.

    Current-price and today's-price values pass through unchanged
    (today's-price conversion already happened when the slice was
    fetched).  In share mode each flow is divided by that flow's
    total, so stacked goods+services shares sum to 100 %.
    """
    if frame is None or frame.empty or ERTEKTIPUS not in (
            VALUE_GDP, VALUE_SHARE):
        return frame
    result = frame.copy()

    def convert(period, flow, value):
        if ERTEKTIPUS == VALUE_GDP:
            denominator = gdp_for_period(period, bontas)
        else:
            denominator = (world or {}).get(period, {}).get(int(flow))
        return value / denominator * 100 if denominator else float("nan")

    result["value_eur"] = [
        convert(period, flow, value)
        for period, flow, value in zip(
            result["idoszak"], result["flow"], result["value_eur"])]
    return result


def balance_values(frame, periods, bontas, world=None):
    """Balance per period, always in euros.

    Egyenleg is shown only in EUR values (Márton, 2026-12-13): at
    today's prices when that értéktípus is selected (the slice was
    deflated at fetch time), otherwise at current prices.  The %
    értéktípus options (GDP %, forgalom %) never convert it.
    """
    totals = flow_totals(frame, periods)
    return [totals[period]["balance"] for period in periods]


def pooled_category_frame(period, bontas):
    """Goods + service categories for one period, pooled.

    Columns: idoszak, flow, kategoria (prefixed label), adatkör,
    value_eur, provisional.  Goods categories follow the selected
    goods level; service categories are always the 13 detailed ones.
    """
    goods = goods_frame([period], bontas,
                        group_dimension="termekkategoria")
    goods = goods.rename(columns={"termekkategoria": "kategoria"})
    goods["kategoria"] = goods["kategoria"].astype(str).map(
        lambda name: pooled_category_label("Termékek", name))
    goods["adatkör"] = "Termékek"
    services = services_labelled_frame(
        services_frame([period], bontas, group_dimension="category",
                       annual_cross=False))
    services = services.rename(columns={"category": "kategoria"})
    services["kategoria"] = services["kategoria"].astype(str).map(
        lambda name: pooled_category_label("Szolgáltatások", name))
    services["adatkör"] = "Szolgáltatások"
    columns = ["idoszak", "flow", "kategoria", "adatkör", "value_eur",
               "provisional"]
    return pd.concat([goods[columns], services[columns]],
                     ignore_index=True)


POOLED_COLORS = {"Termékek": OVERVIEW_VIRIDIS[0],
                 "Szolgáltatások": OVERVIEW_VIRIDIS[6]}


def pooled_color_map(frame):
    colors = {}
    for label, domain in zip(frame["kategoria"], frame["adatkör"]):
        colors[str(label)] = POOLED_COLORS[domain]
    return colors


def eu_zone_frame(domain, periods, bontas):
    """Totals by EU zone; Együtt pools goods and services.

    EU-27 fixed composition (EU-27_2020 membership) every period,
    both domains: UK always non-EU, Croatia always EU.  Services:
    EU = derived EU27 row (26 member-country sum), non-EU =
    TOTAL - EU27, so the two zones sum to the world total exactly
    (published B6/D1 aggregates never used).  Goods: partner
    TOTAL rows zoned by code, specials QR/QV in the EU and
    QP/QQ/QS/QU/QW/QX outside it, QY/QZ excluded (already inside
    partner totals) -- identical in current and constant prices.
    Periods without service partner data are dropped for Együtt /
    Szolgáltatások so the pooled balance never silently becomes
    goods-only.
    """
    frames = []
    if domain in ("Termékek", "Együtt"):
        frames.append(goods_frame(periods, bontas,
                                  group_dimension="eu_zone"))
    if domain in ("Szolgáltatások", "Együtt"):
        annual_cross = False
        spec = {"services_terms": ((1, "EU27"),), "services_codes": set()}
        eu_frame = services_frame(periods, bontas, partners=spec,
                                  annual_cross=annual_cross)
        eu_frame["eu_zone"] = "EU-n belüli országok"
        total_frame = services_frame(periods, bontas,
                                     annual_cross=annual_cross)
        non_eu = total_frame.copy()
        eu_map = {(row.idoszak, int(row.flow)): row.value_eur
                  for row in eu_frame.itertuples(index=False)}
        non_eu["value_eur"] = [
            value - eu_map.get((period, int(flow)), 0.0)
            for period, flow, value in zip(
                non_eu["idoszak"], non_eu["flow"], non_eu["value_eur"])]
        non_eu["eu_zone"] = "EU-n kívüli országok"
        # Only periods where the partner marginal exists are
        # covered (quarterly chained KDA22+KDA42 from 2010Q1;
        # annual sums the quarterly marginal).
        covered = set(eu_frame["idoszak"])
        services_zones = pd.concat([eu_frame, non_eu], ignore_index=True)
        services_zones = services_zones[
            services_zones["idoszak"].isin(covered)]
        frames.append(aggregate_frame(
            services_zones, ["idoszak", "flow", "eu_zone"]))
        if domain == "Együtt":
            frames[0] = frames[0][frames[0]["idoszak"].isin(covered)]
    if not frames:
        return pd.DataFrame(
            columns=["idoszak", "flow", "eu_zone", "value_eur",
                     "provisional"])
    return aggregate_frame(pd.concat(frames, ignore_index=True),
                           ["idoszak", "flow", "eu_zone"])


def eu_balance_series(domain, periods, bontas, world):
    """[(zone, {period: balance})] in the selected value type."""
    zone_frame = eu_zone_frame(domain, periods, bontas)
    zone_frame = zone_frame.copy()
    zone_frame["eu_zone"] = zone_frame["eu_zone"].replace({
        "EU-n belüli": "EU-n belüli országok",
        "EU-n kívüli": "EU-n kívüli országok"})
    series = []
    for zone in ("EU-n belüli országok", "EU-n kívüli országok"):
        subset = zone_frame[zone_frame["eu_zone"] == zone]
        values = balance_values(subset, periods, bontas, world)
        present = set(subset["idoszak"])
        series.append((zone, {
            period: value if period in present else float("nan")
            for period, value in zip(periods, values)}))
    return series


# ---------- Áttekintés ----------
if OLDAL == "Áttekintés":
    st.markdown('<div class="szakasz-cim">Áttekintés</div>',
                unsafe_allow_html=True)
    st.markdown(
        '<div class="leiras">A teljes magyar külkereskedelmi forgalom '
        'összefoglalója a kiválasztott adatkörben. A mutatók és '
        'diagramok a bal oldalon kiválasztott értéktípust követik; '
        'az egyenleg mindig euróban szerepel.</div>',
        unsafe_allow_html=True)
    world = world_totals(DOMAIN, IDOSZAKOK, BONTAS, annual_cross=False)
    render_selection_kpis(DOMAIN, LEGFRISSEBB, BONTAS, world,
                          annual_cross=False)

    st.markdown('<div class="szakasz-cim">Helyzetkép</div>',
                unsafe_allow_html=True)
    st.markdown(
        f'<div class="leiras">A kiválasztott záró időszak '
        f'({html.escape(idoszak_cimke(LEGFRISSEBB, BONTAS))}) legnagyobb '
        'kiviteli és behozatali partnerei, valamint kategóriái.</div>',
        unsafe_allow_html=True)

    if DOMAIN == "Termékek":
        partner_frame = goods_frame([LEGFRISSEBB], BONTAS,
                                    group_dimension="partner")
        category_frame = goods_frame([LEGFRISSEBB], BONTAS,
                                     group_dimension="termekkategoria")
        columns = st.columns(2, gap="large")
        with columns[0]:
            ranked_panel_from_frame(
                partner_frame, LEGFRISSEBB, 2, "partner", RANKING_LIMIT,
                f"Magyarország legnagyobb {RANKING_LIMIT} termékkiviteli partnere",
                "overview-export-partners",
                name_map={c: display_partner_name(c)
                          for c in partner_frame["partner"].astype(str).unique()},
                kind_label="országokat", world=world)
        with columns[1]:
            ranked_panel_from_frame(
                partner_frame, LEGFRISSEBB, 1, "partner", RANKING_LIMIT,
                f"Magyarország legnagyobb {RANKING_LIMIT} termékbehozatali partnere",
                "overview-import-partners",
                name_map={c: display_partner_name(c)
                          for c in partner_frame["partner"].astype(str).unique()},
                kind_label="országokat", world=world)
        columns = st.columns(2, gap="large")
        with columns[0]:
            ranked_panel_from_frame(
                category_frame, LEGFRISSEBB, 2, "termekkategoria", RANKING_LIMIT,
                f"Magyarország legnagyobb {RANKING_LIMIT} kiviteli termékkategóriája",
                "overview-export-products", world=world)
        with columns[1]:
            ranked_panel_from_frame(
                category_frame, LEGFRISSEBB, 1, "termekkategoria", RANKING_LIMIT,
                f"Magyarország legnagyobb {RANKING_LIMIT} behozatali termékkategóriája",
                "overview-import-products", world=world)
    elif DOMAIN == "Szolgáltatások":
        partner_frame = services_frame([LEGFRISSEBB], BONTAS,
                                       group_dimension="partner",
                                       annual_cross=False)
        category_frame = services_labelled_frame(services_frame(
            [LEGFRISSEBB], BONTAS, group_dimension="category",
            annual_cross=False))
        columns = st.columns(2, gap="large")
        with columns[0]:
            ranked_panel_from_frame(
                partner_frame, LEGFRISSEBB, 2, "partner", RANKING_LIMIT,
                f"Magyarország legnagyobb {RANKING_LIMIT} szolgáltatás-kiviteli partnere",
                "overview-export-partners",
                name_map={c: display_partner_name(c)
                          for c in partner_frame["partner"].astype(str).unique()},
                kind_label="országokat", world=world)
        with columns[1]:
            ranked_panel_from_frame(
                partner_frame, LEGFRISSEBB, 1, "partner", RANKING_LIMIT,
                f"Magyarország legnagyobb {RANKING_LIMIT} szolgáltatás-behozatali partnere",
                "overview-import-partners",
                name_map={c: display_partner_name(c)
                          for c in partner_frame["partner"].astype(str).unique()},
                kind_label="országokat", world=world)
        columns = st.columns(2, gap="large")
        with columns[0]:
            ranked_panel_from_frame(
                category_frame, LEGFRISSEBB, 2, "category", RANKING_LIMIT,
                f"Magyarország legnagyobb {RANKING_LIMIT} "
                "szolgáltatás-kiviteli kategóriája",
                "overview-export-categories", world=world)
        with columns[1]:
            ranked_panel_from_frame(
                category_frame, LEGFRISSEBB, 1, "category", RANKING_LIMIT,
                f"Magyarország legnagyobb {RANKING_LIMIT} "
                "szolgáltatás-behozatali kategóriája",
                "overview-import-categories", world=world)
    else:  # Együtt: pooled partners and pooled categories.
        goods_partners = goods_frame([LEGFRISSEBB], BONTAS,
                                     group_dimension="partner")
        services_partners = services_frame([LEGFRISSEBB], BONTAS,
                                           group_dimension="partner",
                                           annual_cross=False)
        goods_partners["partner"] = goods_partners["partner"].astype(str)
        services_partners["partner"] = services_partners[
            "partner"].astype(str).replace({"RS": "XS"})
        columns = st.columns(2, gap="large")
        with columns[0]:
            pooled_partner_ranked_panel(
                goods_partners, services_partners, LEGFRISSEBB, 2, RANKING_LIMIT,
                f"Magyarország legnagyobb {RANKING_LIMIT} kiviteli partnere",
                "overview-export-partners", world)
        with columns[1]:
            pooled_partner_ranked_panel(
                goods_partners, services_partners, LEGFRISSEBB, 1, RANKING_LIMIT,
                f"Magyarország legnagyobb {RANKING_LIMIT} behozatali partnere",
                "overview-import-partners", world)
        # Single export + single import chart pooling goods and service
        # categories, coloured by domain.
        pooled = pooled_category_frame(LEGFRISSEBB, BONTAS)
        colors = pooled_color_map(pooled)
        # No "Termék:"/"Szolgáltatás:" prefixes on the bars: the
        # domain colour + legend below each title carry that.
        legend_items = [(domain, POOLED_COLORS[domain])
                        for domain in ("Termékek", "Szolgáltatások")]
        strip_prefix = lambda label: re.sub(
            r"^(Termék|Szolgáltatás): ", "", str(label))
        columns = st.columns(2, gap="large")
        with columns[0]:
            ranked_panel_from_frame(
                pooled, LEGFRISSEBB, 2, "kategoria", RANKING_LIMIT,
                f"Magyarország legnagyobb {RANKING_LIMIT} kiviteli kategóriája",
                "overview-export-categories-pooled",
                world=world, color_map=colors,
                legend_items=legend_items,
                label_transform=strip_prefix)
        with columns[1]:
            ranked_panel_from_frame(
                pooled, LEGFRISSEBB, 1, "kategoria", RANKING_LIMIT,
                f"Magyarország legnagyobb {RANKING_LIMIT} behozatali kategóriája",
                "overview-import-categories-pooled",
                world=world, color_map=colors,
                legend_items=legend_items,
                label_transform=strip_prefix)

    st.markdown('<div class="szakasz-cim">Idősorok</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="sor-tavolsag"></div>', unsafe_allow_html=True)
    totals_frame = domain_totals(DOMAIN, IDOSZAKOK, BONTAS,
                                 annual_cross=False)
    percent = ERTEKTIPUS in (VALUE_GDP, VALUE_SHARE)
    if DOMAIN == "Együtt":
        # Three time-series charts in a 2x2 grid (row 2, column 2
        # empty): trade stacked by domain + overall balance;
        # intra-/extra-EU balance; balance per domain.
        row_top = st.columns(2, gap="large")
        row_bottom = st.columns(2, gap="large")
        with row_top[0]:
            chart_frame = percent_transformed(totals_frame, BONTAS, world)
            overall = aggregate_frame(totals_frame, ["idoszak", "flow"])
            fig = contribution_chart(
                chart_frame, IDOSZAKOK, BONTAS, percent=percent,
                balance_values=balance_values(overall, IDOSZAKOK, BONTAS,
                                              world),
                **_chart_phrases())
            overview_chart_header(
                fig, "Termék- és szolgáltatáskivitel, -behozatal és "
                "egyenleg",
                "Oszlopok: kivitel (+), behozatal (−), termékekre és "
                "szolgáltatásokra bontva (bal tengely). Vonal: az "
                "együttes egyenleg euróban, "
                f"{_chart_phrases()['balance_phrase']} (jobb tengely).")
            abra_plotly(fig, key="overview-combined-trade")
            methodology_footnote(DOMAIN, IDOSZAKOK, BONTAS)
        with row_top[1]:
            fig = overview_balance_chart(
                eu_balance_series(DOMAIN, IDOSZAKOK, BONTAS, world),
                IDOSZAKOK, BONTAS, percent=percent,
                balance_phrase=_chart_phrases()["balance_phrase"])
            overview_chart_header(
                fig, "Egyenleg EU-n belül és kívül",
                "Vonalak: a termék- és szolgáltatásforgalom együttes "
                "egyenlege euróban, az Európai Unión belüli és kívüli "
                "országokkal.")
            abra_plotly(fig, key="overview-eu-balance")
            methodology_footnote(DOMAIN, IDOSZAKOK, BONTAS)
        with row_bottom[0]:
            series = []
            for domain_name in ("Termékek", "Szolgáltatások"):
                subset = totals_frame[totals_frame["domain"] == domain_name]
                values = balance_values(subset, IDOSZAKOK, BONTAS, world)
                series.append((f"{domain_name} egyenlege", dict(
                    zip(IDOSZAKOK, values))))
            fig = overview_balance_chart(
                series, IDOSZAKOK, BONTAS, percent=percent,
                balance_phrase=_chart_phrases()["balance_phrase"])
            overview_chart_header(
                fig, "Egyenleg termékekre és szolgáltatásokra külön",
                "Vonalak: kivitel mínusz behozatal euróban, a két "
                "adatkörre külön-külön.")
            abra_plotly(fig, key="overview-domain-balance")
            methodology_footnote(DOMAIN, IDOSZAKOK, BONTAS)
        # row_bottom[1] intentionally left empty (2x2 grid).
    else:
        columns = st.columns(2, gap="large")
        with columns[0]:
            overall = aggregate_frame(totals_frame, ["idoszak", "flow"])
            chart_frame = percent_transformed(overall, BONTAS, world)
            fig = overview_trade_chart(
                chart_frame, IDOSZAKOK, BONTAS, percent=percent,
                balance_values=balance_values(overall, IDOSZAKOK, BONTAS,
                                              world),
                **_chart_phrases())
            overview_chart_header(
                fig, f"{DOMAIN} — kivitel, behozatal és egyenleg",
                "Oszlopok: kivitel (+), behozatal (−), bal tengely. "
                "Vonal: egyenleg euróban, "
                f"{_chart_phrases()['balance_phrase']}, jobb tengely.")
            abra_plotly(fig, key="overview-trade")
            methodology_footnote(DOMAIN, IDOSZAKOK, BONTAS)
        with columns[1]:
            fig = overview_balance_chart(
                eu_balance_series(DOMAIN, IDOSZAKOK, BONTAS, world),
                IDOSZAKOK, BONTAS, percent=percent,
                balance_phrase=_chart_phrases()["balance_phrase"])
            overview_chart_header(
                fig, f"{DOMAIN} egyenlege — EU-n belül és kívül",
                "Vonalak: kivitel mínusz behozatal euróban, "
                f"{_chart_phrases()['balance_phrase']}, EU-n belüli "
                "és kívüli országokkal számítva.")
            abra_plotly(fig, key="overview-eu-balance")
            methodology_footnote(DOMAIN, IDOSZAKOK, BONTAS)


# ---------- Földrajzi bontás ----------
elif OLDAL == "Földrajzi bontás":
    st.markdown(
        '<div class="szakasz-cim">Földrajzi bontás: mivel kereskedünk az '
        'egyes partnerekkel?</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="leiras">Válassza ki a vizsgált országokat vagy '
        'országcsoportokat.</div>', unsafe_allow_html=True)
    selection = partner_multiselect(
        "Külkereskedelmi partnerek", DOMAIN, "geo_selected_partners",
        ["Világ összesen"])
    if not selection:
        st.stop()  # message is in the warnings block at the top
    partner_spec = resolve_partner_selection(selection, DOMAIN, BONTAS,
                                             OLDAL)
    world = world_totals(DOMAIN, IDOSZAKOK, BONTAS)
    render_selection_kpis(
        DOMAIN, LEGFRISSEBB, BONTAS, world, partners=partner_spec,
        titles=None if selection == ["Világ összesen"] else (
            "Kivitel a kiválasztott partnerekkel",
            "Behozatal a kiválasztott partnerektől",
            "Egyenleg a kiválasztott partnerekkel"))

    # Együtt: ONE pooled composition view (goods + service
    # categories together), no separate per-domain charts.
    frames = []
    if DOMAIN in ("Termékek", "Együtt"):
        goods = goods_frame(IDOSZAKOK, BONTAS, partners=partner_spec,
                            group_dimension="termekkategoria")
        goods = goods.rename(columns={"termekkategoria": "kategoria"})
        if DOMAIN == "Együtt":
            # Pooled view: every segment names its domain, so a
            # product and a service category can never be confused.
            goods["kategoria"] = goods["kategoria"].astype(str).map(
                lambda name: pooled_category_label("Termékek", name))
        frames.append(goods[["idoszak", "flow", "kategoria",
                             "value_eur"]])
    if DOMAIN in ("Szolgáltatások", "Együtt"):
        services = services_labelled_frame(services_frame(
            IDOSZAKOK, BONTAS, partners=partner_spec,
            group_dimension="category"))
        services = services.rename(columns={"category": "kategoria"})
        if DOMAIN == "Együtt":
            services["kategoria"] = services["kategoria"].astype(
                str).map(lambda name: pooled_category_label(
                    "Szolgáltatások", name))
        frames.append(services[["idoszak", "flow", "kategoria",
                                "value_eur"]])
    frame = pd.concat(frames, ignore_index=True)

    def _top3(flow):
        totals = frame[(frame["idoszak"] == LEGFRISSEBB)
                       & (frame["flow"] == flow)].groupby(
                           "kategoria", observed=True)[
                               "value_eur"].sum().reset_index()
        totals = totals.sort_values(
            ["value_eur", "kategoria"],
            ascending=[False, True], kind="stable").head(3)
        return list(zip(totals["kategoria"], totals["value_eur"]))

    st.markdown('<div class="sor-tavolsag"></div>', unsafe_allow_html=True)
    columns = st.columns(2, gap="large")
    with columns[0]:
        top3_lista(
            "3 legnagyobb kiviteli kategória a kiválasztott partnerekkel",
            _top3(2), idoszak_cimke(LEGFRISSEBB, BONTAS),
            percent_denominator_for(LEGFRISSEBB, 2, world))
    with columns[1]:
        top3_lista(
            "3 legnagyobb behozatali kategória a kiválasztott partnerekkel",
            _top3(1), idoszak_cimke(LEGFRISSEBB, BONTAS),
            percent_denominator_for(LEGFRISSEBB, 1, world))
    st.markdown('<div class="sor-tavolsag"></div>', unsafe_allow_html=True)
    _partners_text = _selection_text(selection)
    _domain_prefix = {"Termékek": "Termék", "Szolgáltatások": "Szolgáltatás",
                      "Együtt": "Termék- és szolgáltatás"}[DOMAIN]
    breakdown_charts(
        frame, "kategoria",
        f"{_domain_prefix}kivitel kategóriák szerint — "
        f"{_partners_text}",
        f"{_domain_prefix}behozatal kategóriák szerint — "
        f"{_partners_text}",
        DOMAIN, IDOSZAKOK, BONTAS, world, group_label="Kategória")

# ---------- Termék-/kategóriabontás ----------
elif OLDAL == "Kategóriabontás":
    st.markdown(
        '<div class="szakasz-cim">Kategóriabontás: mely '
        'országokkal kereskedünk az adott kategóriákban?</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="leiras">Válassza ki a vizsgálni kívánt '
        'kategóriákat.</div>', unsafe_allow_html=True)
    world = world_totals(DOMAIN, IDOSZAKOK, BONTAS)

    product_codes = None
    category_codes = None
    chosen_goods_labels = []
    # Együtt: the two category selectors side by side, like the
    # query page grid; single domains keep one full-width selector.
    if DOMAIN == "Együtt":
        selector_columns = st.columns(2, gap="large")
    else:
        selector_columns = [st.container(), st.container()]
    if DOMAIN in ("Termékek", "Együtt"):
        with selector_columns[0]:
            chosen = goods_category_multiselect(
                "Termékkategóriák", "category_selected")
        if not chosen:
            st.stop()
        chosen_goods_labels = list(chosen)
        product_codes = product_codes_for_categories(PRODUCT_LEVEL, chosen)
    if DOMAIN in ("Szolgáltatások", "Együtt"):
        with selector_columns[1]:
            category_codes = services_category_multiselect(
                "Szolgáltatáskategóriák", "services_category_selected")
        if not category_codes:
            st.stop()

    render_selection_kpis(
        DOMAIN, LEGFRISSEBB, BONTAS, world,
        products=product_codes, categories=category_codes,
        titles=("Kivitel a kiválasztott kategóriákban",
                "Behozatal a kiválasztott kategóriákban",
                "Egyenleg a kiválasztott kategóriákban"))

    # Együtt: ONE pooled partner view (goods + services summed per
    # partner), no separate per-domain charts.
    frames = []
    if DOMAIN in ("Termékek", "Együtt"):
        goods = goods_frame(IDOSZAKOK, BONTAS, products=product_codes,
                            group_dimension="partner")
        goods["partner"] = goods["partner"].astype(str).map(
            display_partner_name)
        frames.append(goods[["idoszak", "flow", "partner",
                             "value_eur"]])
    if DOMAIN in ("Szolgáltatások", "Együtt"):
        services = services_frame(IDOSZAKOK, BONTAS,
                                  categories=category_codes,
                                  group_dimension="partner")
        services["partner"] = services["partner"].astype(str).map(
            display_partner_name)
        frames.append(services[["idoszak", "flow", "partner",
                                "value_eur"]])
    frame = pd.concat(frames, ignore_index=True)
    st.markdown('<div class="sor-tavolsag"></div>', unsafe_allow_html=True)
    _all_goods = set(product_category_names("Részletes (KN2)"))
    _all_services = set(service_category_names())
    _goods_complete = product_codes is not None and \
        set(product_codes) >= _all_goods
    _services_complete = category_codes is not None and \
        set(category_codes) >= _all_services
    _category_names = chosen_goods_labels + [
        service_category_names().get(code, code)
        for code in sorted(category_codes or ())]
    _categories_text = _selection_text(_category_names)
    _domain_prefix = {"Termékek": "Termék", "Szolgáltatások": "Szolgáltatás",
                      "Együtt": "Termék- és szolgáltatás"}[DOMAIN]
    breakdown_charts(
        frame, "partner",
        f"{_domain_prefix}kivitel országok szerint — "
        f"{_categories_text}",
        f"{_domain_prefix}behozatal országok szerint — "
        f"{_categories_text}",
        DOMAIN, IDOSZAKOK, BONTAS, world, group_label="Ország",
        world_remainder=(
            (DOMAIN != "Együtt"
             or (_goods_complete and _services_complete))
            and (_goods_complete or _services_complete)))

# ---------- Összehasonlítás ----------
elif OLDAL == "Összehasonlítás":
    st.markdown('<div class="szakasz-cim">Összehasonlítás</div>',
                unsafe_allow_html=True)
    st.markdown(
        '<div class="leiras">Két ország vagy két kategória hazai '
        'kivitelének és behozatalának összehasonlítása, egymás mellett. '
        'A két oldal diagramjainak színei és skálái egymástól '
        'függetlenek: mindegyik a saját értékeihez igazodik. '
        'A teljes külkereskedelem nézetben a termék- és '
        'szolgáltatáskategóriák egy '
        'listából választhatók.</div>',
        unsafe_allow_html=True)
    world = world_totals(DOMAIN, IDOSZAKOK, BONTAS)

    modes = ["Országokat", "Kategóriákat"]
    ensure_widget_state("comparison_mode", modes, modes[0])
    compare_mode = st.radio(
        "Mit szeretne összehasonlítani?", modes, horizontal=True,
        key="comparison_mode",
        on_change=save_widget_state, args=("comparison_mode",))

    if compare_mode == "Országokat":
        options = partner_options(DOMAIN, OLDAL, BONTAS)
        ensure_widget_state("comparison_partner_a", options, "Ausztria")
        ensure_widget_state("comparison_partner_b", options, "Németország")
        # Conversion/restriction can collapse A and B to the same
        # option; validate after conversion, defaulting B to a
        # different option instead of stopping with empty warnings.
        preferred = ["Németország", "Ausztria"] + options
        first, second = ensure_distinct_pair(
            st.session_state["comparison_partner_a"],
            st.session_state["comparison_partner_b"],
            [o for o in preferred if o in options])
        st.session_state["comparison_partner_a"] = first
        st.session_state["comparison_partner_b"] = second
        save_widget_state("comparison_partner_a")
        save_widget_state("comparison_partner_b")
        columns = st.columns(2)
        with columns[0]:
            compare_a = st.selectbox(
                "Első ország", options, key="comparison_partner_a",
                on_change=save_widget_state,
                args=("comparison_partner_a",),
                format_func=partner_option_label)
        with columns[1]:
            compare_b = st.selectbox(
                "Második ország", options, key="comparison_partner_b",
                on_change=save_widget_state,
                args=("comparison_partner_b",),
                format_func=partner_option_label)
    else:
        goods_options = product_categories(PRODUCT_LEVEL)
        service_options = service_categories()
        if DOMAIN == "Termékek":
            options = goods_options
            labels = ("Első termékkategória", "Második termékkategória")
        elif DOMAIN == "Szolgáltatások":
            options = service_options
            labels = ("Első szolgáltatáskategória",
                      "Második szolgáltatáskategória")
        else:
            options = pooled_category_options(goods_options,
                                              service_options)
            labels = ("Első kategória", "Második kategória")
        # Carry the stored selection across domain switches (plain
        # label <-> pooled "Termék: …" / "Szolgáltatás: …" label).
        origin_domain = st.session_state.get(
            "_comparison_category_domain", DOMAIN)
        for key, default in (("comparison_category_a", options[0]),
                             ("comparison_category_b", options[1])):
            stored = stored_widget_value(key)
            converted = convert_category_for_domain(
                stored, origin_domain, DOMAIN,
                goods_options, service_options)
            st.session_state[key] = converted if converted else default
            save_widget_state(key)
        columns = st.columns(2)
        with columns[0]:
            compare_a = st.selectbox(
                labels[0], options, key="comparison_category_a",
                on_change=save_widget_state,
                args=("comparison_category_a",))
        with columns[1]:
            compare_b = st.selectbox(
                labels[1], options, key="comparison_category_b",
                on_change=save_widget_state,
                args=("comparison_category_b",))
        st.session_state["_comparison_category_domain"] = DOMAIN
        first, second = ensure_distinct_pair(compare_a, compare_b, options)
        if (first, second) != (compare_a, compare_b):
            compare_a, compare_b = first, second
            st.session_state["comparison_category_a"] = first
            st.session_state["comparison_category_b"] = second
            save_widget_state("comparison_category_a")
            save_widget_state("comparison_category_b")
            st.rerun()

    if compare_a == compare_b:
        st.stop()  # message is in the warnings block at the top

    # sides: (label, frame, group column, kpi domain, kpi selection)
    sides = []
    if compare_mode == "Országokat":
        for label in (compare_a, compare_b):
            codes = resolve_partner_selection([label], DOMAIN, BONTAS,
                                              OLDAL)
            if DOMAIN == "Termékek":
                frame = goods_frame(IDOSZAKOK, BONTAS, partners=codes,
                                    group_dimension="termekkategoria")
                sides.append((label, frame, "termekkategoria", DOMAIN,
                              {"partners": codes}))
            elif DOMAIN == "Szolgáltatások":
                frame = services_labelled_frame(services_frame(
                    IDOSZAKOK, BONTAS, partners=codes,
                    group_dimension="category"))
                sides.append((label, frame, "category", DOMAIN,
                              {"partners": codes}))
            else:
                goods = goods_frame(IDOSZAKOK, BONTAS, partners=codes,
                                    group_dimension="termekkategoria")
                goods["csoport"] = goods["termekkategoria"].astype(
                    str).map(
                        lambda name: pooled_category_label(
                            "Termékek", name))
                services = services_labelled_frame(services_frame(
                    IDOSZAKOK, BONTAS, partners=codes,
                    group_dimension="category"))
                services["csoport"] = services["category"].astype(
                    str).map(
                        lambda name: pooled_category_label(
                            "Szolgáltatások", name))
                frame = pd.concat(
                    [goods[["idoszak", "flow", "csoport", "value_eur",
                            "provisional"]],
                     services[["idoszak", "flow", "csoport", "value_eur",
                               "provisional"]]],
                    ignore_index=True)
                sides.append((label, frame, "csoport", DOMAIN,
                              {"partners": codes}))
    else:
        for label in (compare_a, compare_b):
            origin, plain = parse_pooled_category(label)
            side_domain = origin or DOMAIN
            if side_domain == "Termékek":
                codes = product_codes_for_categories(PRODUCT_LEVEL,
                                                     [plain])
                frame = goods_frame(IDOSZAKOK, BONTAS, products=codes,
                                    group_dimension="partner")
                frame["partner"] = frame["partner"].astype(str).map(
                    display_partner_name)
                sides.append((label, frame, "partner", side_domain,
                              {"products": codes}))
            else:
                codes = service_codes_for_categories([plain])
                frame = services_frame(IDOSZAKOK, BONTAS,
                                       categories=codes,
                                       group_dimension="partner")
                frame["partner"] = frame["partner"].astype(str).map(
                    display_partner_name)
                sides.append((label, frame, "partner", side_domain,
                              {"categories": codes}))

    # Original layout: the two sides' KPIs in one row of six compact
    # cards, then Top-3 lists and composition charts side by side.
    st.markdown('<div class="szakasz-cim">Záró időszak mutatói</div>',
                unsafe_allow_html=True)
    world_previous = previous_world_totals(DOMAIN, LEGFRISSEBB, BONTAS)
    cards = []
    for label, frame, group_column, kpi_domain, selection in sides:
        current = totals_for_kpi(kpi_domain, LEGFRISSEBB, BONTAS,
                                 **selection)
        previous = previous_totals_for_kpi(kpi_domain, LEGFRISSEBB,
                                           BONTAS, **selection)
        cards.extend(kpi_card_values(
            kpi_summary(current, previous), LEGFRISSEBB, BONTAS,
            world.get(LEGFRISSEBB, {}), world_previous,
            titles=(f"Hazai kivitel ({partner_option_label(label)})",
                    f"Hazai behozatal ({partner_option_label(label)})",
                    f"Hazai egyenleg ({partner_option_label(label)})"),
            ))
    for side_index in range(2):
        columns = st.columns(3, gap="large")
        for index, (column, (title, value_text, delta_text, delta,
                             sub)) in enumerate(zip(
                                 columns,
                                 cards[side_index * 3:(side_index + 1) * 3])):
            with column:
                kpi_kartya(title, value_text, delta_text, delta, sub,
                           compact=True)
        st.markdown('<div class="sor-tavolsag"></div>',
                    unsafe_allow_html=True)

    st.markdown('<div class="szakasz-cim">Legnagyobb kategóriák</div>'
                if compare_mode == "Országokat" else
                '<div class="szakasz-cim">Legnagyobb partnerek</div>',
                unsafe_allow_html=True)
    for flow, direction in ((2, "export"), (1, "import")):
        columns = st.columns(2, gap="large")
        for column, (label, frame, group_column, _, _) in zip(
                columns, sides):
            totals = frame[(frame["idoszak"] == LEGFRISSEBB)
                           & (frame["flow"] == flow)].groupby(
                               group_column, observed=True)[
                                   "value_eur"].sum().reset_index()
            totals = totals.sort_values(
                ["value_eur", group_column], ascending=[False, True],
                kind="stable").head(3)
            latest = list(zip(totals[group_column],
                              totals["value_eur"]))
            if compare_mode == "Országokat":
                title = (f"3 legnagyobb kategória — {partner_option_label(label)}, hazai "
                         "kivitel" if flow == 2 else
                         f"3 legnagyobb kategória — {partner_option_label(label)}, hazai "
                         "behozatal")
            else:
                title = (f"3 legnagyobb célország — {partner_option_label(label)}, hazai "
                         "kivitel" if flow == 2 else
                         f"3 legnagyobb forrásország — {partner_option_label(label)}, hazai "
                         "behozatal")
            with column:
                top3_lista(
                    title, latest,
                    idoszak_cimke(LEGFRISSEBB, BONTAS),
                    percent_denominator_for(LEGFRISSEBB, flow, world))
        st.markdown('<div class="sor-tavolsag"></div>',
                    unsafe_allow_html=True)

    # Independent colours AND scales per side (Márton 2026-12-13):
    # each panel colours its own groups by its own ranking (full
    # viridis) and scales its axis to its own data.  No shared
    # colour map or axis range is forced between the two sides.
    def _comparison_agg(frame, flow, group_column):
        agg = frame.rename(columns={group_column: "csoport"})
        agg = agg[agg["flow"] == flow][
            ["idoszak", "flow", "csoport", "value_eur"]]
        return top_n_atcsoportositas(
            agg, N_KATEGORIA,
            remainder_label="Egyéb / meg nem nevezett")

    def comparison_panel(frame, flow, group_column, title, key,
                         footnote_domain=None, group_label="Csoport"):
        agg = _comparison_agg(frame, flow, group_column)
        percent = is_percent_mode()
        denominators = {
            period: (percent_denominator_for(period, flow, world) or 0)
            for period in IDOSZAKOK}
        phrase = value_type_phrase(
            ERTEKTIPUS, BASE_LABELS.get(footnote_domain or DOMAIN),
            footnote_domain or DOMAIN, flow=flow)
        x_title = f"Érték ({phrase})" if percent else "Érték"
        # No x_range / color_map: halmozott_diagram derives both
        # from this panel's own data only.
        fig = halmozott_diagram(
            agg, title, percent, denominators, x_title, BONTAS,
            domain=footnote_domain or DOMAIN,
            group_label=group_label)
        abra_megjelenit(fig, title, percent, key=key,
                        domain=footnote_domain or DOMAIN,
                        periods=IDOSZAKOK, bontas=BONTAS)

    for flow, heading in ((2, "Kivitel"), (1, "Behozatal")):
        st.markdown(f'<div class="szakasz-cim">{heading}</div>',
                    unsafe_allow_html=True)
        columns = st.columns(2, gap="large")
        for index, (column, (label, frame, group_column,
                             side_domain, _)) in \
                enumerate(zip(columns, sides)):
            _prefix = {"Termékek": "Termék",
                       "Szolgáltatások": "Szolgáltatás",
                       "Együtt": "Termék- és szolgáltatás"}[DOMAIN]
            if compare_mode == "Országokat":
                title = (f"{_prefix}kivitel összetétele — "
                         f"{partner_option_label(label)}"
                         if flow == 2 else
                         f"{_prefix}behozatal összetétele — "
                         f"{partner_option_label(label)}")
                group_label = "Kategória"
            else:
                title = (f"{_prefix}kivitel országok szerint — {label}"
                         if flow == 2 else
                         f"{_prefix}behozatal országok szerint — {label}")
                group_label = "Ország"
            with column:
                comparison_panel(
                    frame, flow, group_column, title,
                    f"comparison-{flow}-{'ab'[index]}",
                    footnote_domain=side_domain,
                    group_label=group_label)


# ---------- Lekérdezés ----------
elif OLDAL == "Lekérdezés":
    st.markdown(
        '<div class="szakasz-cim">Részletes hazai külkereskedelmi adatok '
        'lekérdezése</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="leiras">Válasszon országokat és kategóriákat. Az '
        'eredmény táblázatban jelenik meg — a teljes '
        'külkereskedelem nézetben a '
        'termékek és a szolgáltatások külön táblázatban, külön is '
        'letölthetők, és közös fájl is készíthető —, és '
        'Excel-fájlként is letölthető. '
        'Országcsoport (például „Világ összesen” vagy „Európai Unió”) '
        'kiválasztásakor a csoport országai külön sorokban szerepelnek; '
        'a szolgáltatásoknál a közzétett csoportösszesenek is '
        'megjelennek. A csoportösszesen és a tagországok sorai nem '
        'adhatók össze.</div>',
        unsafe_allow_html=True)
    world = world_totals(DOMAIN, IDOSZAKOK, BONTAS)

    # Együtt: 2x2 widget grid (partners | product categories /
    # service categories | flow).  Single domains: one row of three.
    if DOMAIN == "Együtt":
        row_top = st.columns(2, gap="large")
        row_bottom = st.columns(2, gap="large")
        partners_column, products_column = row_top
        services_column, flow_column = row_bottom
    else:
        columns = st.columns(3, gap="large")
        partners_column, products_column, flow_column = columns
        services_column = columns[1]
    with partners_column:
        query_partners = partner_multiselect(
            "Országok és országcsoportok", DOMAIN, "query_countries",
            ["Németország", "Ausztria"])
    product_codes = None
    category_codes = None
    query_goods_labels = []
    if DOMAIN in ("Termékek", "Együtt"):
        with products_column:
            names = product_category_names(PRODUCT_LEVEL)
            default_labels = list(dict.fromkeys(
                names[code] for code in ("87", "85")))
            chosen = goods_category_multiselect(
                "Termékkategóriák", "query_categories", default_labels)
            query_goods_labels = list(chosen)
            product_codes = product_codes_for_categories(
                PRODUCT_LEVEL, chosen) if chosen else set()
    if DOMAIN in ("Szolgáltatások", "Együtt"):
        with services_column:
            category_codes = services_category_multiselect(
                "Szolgáltatáskategóriák",
                "query_services_categories", default_all=False)
    with flow_column:
        query_flows = ["Kivitel", "Behozatal", "Egyenleg",
                       "Kivitel és behozatal"]
        ensure_widget_state("query_flow", query_flows, query_flows[0])
        query_flow = st.selectbox(
            "Megjelenített forgalom", query_flows, key="query_flow",
            on_change=save_widget_state, args=("query_flow",),
            help="Az egyenleg a kivitel és a behozatal különbsége, "
                 "és mindig euróban szerepel.")

    partner_spec = resolve_partner_selection(
        query_partners, DOMAIN, BONTAS, OLDAL)
    if not query_partners:
        st.stop()  # messages are in the warnings block at the top
    if DOMAIN in ("Termékek", "Együtt") and not product_codes:
        st.stop()
    if DOMAIN in ("Szolgáltatások", "Együtt") and not category_codes:
        st.stop()

    constant = ERTEKTIPUS == VALUE_CONSTANT
    goods_codes = partner_spec["goods_codes"]
    services_codes = set(partner_spec["services_codes"]) | {
        code for _coeff, code in partner_spec["services_terms"]}

    # Row-count guard BEFORE materialising anything (audit H2):
    # grouped counts in DuckDB, cap on displayed rows.
    def query_row_estimate():
        estimate = 0
        if DOMAIN in ("Termékek", "Együtt"):
            months = months_for_periods(IDOSZAKOK, BONTAS)
            estimate += da.goods_slice(
                duckdb_con(), dataset_info("goods_monthly"), months,
                partners=goods_codes, products=set(product_codes),
                grain=("partner", "product"), include_source=True,
                bucket_map=dict(bucket_items_for_months(months, BONTAS))
                if bucket_items_for_months(months, BONTAS) else None,
                count_only=True)
        if DOMAIN in ("Szolgáltatások", "Együtt"):
            if BONTAS == "Negyedéves":
                quarters = quarters_for_periods(IDOSZAKOK, BONTAS)
                estimate += da.services_quarterly_slice(
                    duckdb_con(), dataset_info("services_quarterly"),
                    quarters, "total", count_only=True)
                estimate += da.services_quarterly_slice(
                    duckdb_con(), dataset_info("services_quarterly"),
                    quarters, "category",
                    categories=set(category_codes), count_only=True)
                estimate += da.services_quarterly_slice(
                    duckdb_con(), dataset_info("services_quarterly"),
                    quarters, "partner", partners=services_codes,
                    count_only=True)
            else:
                estimate += da.services_annual_slice(
                    duckdb_con(), dataset_info("services_annual_cross"),
                    list(IDOSZAKOK), partners=services_codes,
                    categories=set(category_codes),
                    grain=("partner", "category"), count_only=True)
        return estimate

    estimated_rows = query_row_estimate()
    if estimated_rows > QUERY_ROW_CAP:
        st.markdown(
            '<div class="leiras">A lekérdezés túl sok sort adna '
            f'({estimated_rows:,} sor; a korlát {QUERY_ROW_CAP:,} sor). '
            'Szűkítse az időszakot, az országokat vagy a kategóriákat, '
            'vagy válasszon durvább időbeli bontást.</div>'.replace(
                f"{estimated_rows:,}", f"{estimated_rows:,}".replace(",", " ")
            ).replace(
                f"{QUERY_ROW_CAP:,}", f"{QUERY_ROW_CAP:,}".replace(",", " ")),
            unsafe_allow_html=True)
        st.stop()

    def value_column_name():
        if ERTEKTIPUS == VALUE_GDP:
            return "Érték (GDP %-ában; egyenleg: Mrd €)"
        if ERTEKTIPUS == VALUE_SHARE:
            return "Érték (a forgalom %-ában; egyenleg: Mrd €)"
        if ERTEKTIPUS == VALUE_CONSTANT:
            return "Érték (Mrd €, változatlan árakon)"
        return "Érték (Mrd €, folyó áron)"

    # Raw pooled rows share one shape across domains:
    # idoszak, Adatkör, Bontás, Ország, Kategóriakód, Kategória,
    # Áttekintő kategória, flow, value_eur, Forrás, provisional.
    def goods_query_rows():
        months = months_for_periods(IDOSZAKOK, BONTAS)
        frame = cached_goods_slice(
            stamp("goods_monthly"), tuple(months),
            tuple(sorted(goods_codes)), tuple(sorted(product_codes)),
            ("partner", "product"), True,
            bucket_items_for_months(months, BONTAS), False, None,
            deflate=constant)
        frame = _ensure_provisional(frame.rename(columns={"month": "idoszak"}))
        frame = aggregate_frame(
            frame, ["idoszak", "flow", "partner", "product", "source"])
        names = product_category_names(PRODUCT_LEVEL)
        overview_names = product_category_names("Áttekintő szint")
        rows = pd.DataFrame({
            "idoszak": frame["idoszak"],
            "Adatkör": "Termékek",
            "Bontás": "Ország és kategória szerint",
            "Ország": frame["partner"].astype(str).map(
                display_partner_name),
            "Kategóriakód": frame["product"].astype(str),
            "Kategória": frame["product"].astype(str).map(names),
            "Áttekintő kategória": frame["product"].astype(str).map(
                overview_names),
            "flow": frame["flow"],
            "value_eur": frame["value_eur"],
            "Forrás": frame["source"].map(source_display_name),
            "provisional": frame["provisional"],
        })
        all_products = set(product_category_names("Részletes (KN2)"))
        if set(product_codes) >= all_products:
            # Confidential remainder per partner so partner rows sum
            # to the published partner total (audit M2/M7).
            totals = cached_goods_slice(
                stamp("goods_monthly"), tuple(months),
                tuple(sorted(goods_codes)), ("TOTAL",),
                ("partner",), True,
                bucket_items_for_months(months, BONTAS), False, None,
                deflate=constant)
            totals = _ensure_provisional(
                totals.rename(columns={"month": "idoszak"}))
            cells = frame.groupby(
                ["idoszak", "flow", "partner"], observed=True)[
                    "value_eur"].sum().to_dict()
            remainder_rows = []
            for row in totals.itertuples(index=False):
                remainder = row.value_eur - cells.get(
                    (row.idoszak, int(row.flow), str(row.partner)), 0.0)
                if abs(remainder) > 1.0:
                    remainder_rows.append({
                        "idoszak": row.idoszak, "Adatkör": "Termékek",
                        "Bontás": "Ország és kategória szerint",
                        "Ország": display_partner_name(row.partner),
                        "Kategóriakód": "—",
                        "Kategória": "Meg nem nevezett (bizalmas) termék",
                        "Áttekintő kategória":
                            "Meg nem nevezett (bizalmas) termék",
                        "flow": int(row.flow), "value_eur": remainder,
                        "Forrás": source_display_name(row.source),
                        "provisional": bool(row.provisional)})
            if remainder_rows:
                rows = pd.concat(
                    [rows, pd.DataFrame(remainder_rows)],
                    ignore_index=True)
        return rows

    def services_annual_query_rows():
        frame = cached_services_annual(
            stamp("services_annual_cross"), tuple(IDOSZAKOK),
            tuple(sorted(services_codes)), tuple(sorted(category_codes)),
            ("partner", "category"), True, deflate=constant)
        frame = _ensure_provisional(frame.rename(columns={"year": "idoszak"}))
        frame = aggregate_frame(
            frame, ["idoszak", "flow", "partner", "category", "source"])
        names = service_category_names()
        return pd.DataFrame({
            "idoszak": frame["idoszak"],
            "Adatkör": "Szolgáltatások",
            "Bontás": "Ország és kategória szerint",
            "Ország": frame["partner"].astype(str).map(
                display_partner_name),
            "Kategóriakód": frame["category"].astype(str),
            "Kategória": frame["category"].astype(str).map(names),
            "Áttekintő kategória": "—",
            "flow": frame["flow"],
            "value_eur": frame["value_eur"],
            "Forrás": frame["source"].map(source_display_name),
            "provisional": frame["provisional"],
        })

    def services_quarterly_query_rows():
        quarters = quarters_for_periods(IDOSZAKOK, BONTAS)
        names = service_category_names()
        parts = []

        def add(frame, bontas_label, country, code, category, overview):
            if frame is None or frame.empty:
                return
            parts.append(pd.DataFrame({
                "idoszak": frame["idoszak"],
                "Adatkör": "Szolgáltatások",
                "Bontás": bontas_label,
                "Ország": country,
                "Kategóriakód": code,
                "Kategória": category,
                "Áttekintő kategória": overview,
                "flow": frame["flow"],
                "value_eur": frame["value_eur"],
                "Forrás": frame["source"].map(source_display_name)
                if "source" in frame.columns else "KSH",
                "provisional": frame["provisional"],
            }))

        totals = cached_services_quarterly(
            stamp("services_quarterly"), tuple(quarters), "total",
            None, None, True, None, deflate=constant).rename(
                columns={"quarter": "idoszak"})
        add(_ensure_provisional(totals), "Összesen", "Összesen", "—",
            "Összesen", "Összesen")

        categories = cached_services_quarterly(
            stamp("services_quarterly"), tuple(quarters), "category",
            None, tuple(sorted(category_codes)), True, None,
            deflate=constant).rename(columns={"quarter": "idoszak"})
        categories = _ensure_provisional(categories)
        if len(categories):
            add(categories, "Kategóriák szerint", "Összesen",
                categories["category"].astype(str),
                categories["category"].astype(str).map(names),
                "—")

        partners = cached_services_quarterly(
            stamp("services_quarterly"), tuple(quarters), "partner",
            tuple(sorted(services_codes)), None, True, None,
            deflate=constant).rename(columns={"quarter": "idoszak"})
        partners = _ensure_provisional(partners)
        if len(partners):
            add(partners, "Partnerek szerint",
                partners["partner"].astype(str).map(display_partner_name),
                "—", "Összesen", "Összesen")
        if not parts:
            return pd.DataFrame(columns=[
                "idoszak", "Adatkör", "Bontás", "Ország", "Kategóriakód",
                "Kategória", "Áttekintő kategória", "flow", "value_eur",
                "Forrás", "provisional"])
        return pd.concat(parts, ignore_index=True)

    def flow_rows(frame, dimension_columns):
        """Pivot flows into Kivitel/Behozatal/Egyenleg rows.

        Only observed cells become rows: a missing flow is absent,
        never a fabricated zero (audit M7).  Egyenleg appears where
        at least one flow was observed.
        """
        if frame.empty:
            return frame.assign(Forgalom=pd.Series(dtype=str))
        pivot = frame.pivot_table(
            index=dimension_columns, columns="flow", values="value_eur",
            aggfunc="sum").reset_index()
        for flow in (1, 2):
            if flow not in pivot.columns:
                pivot[flow] = float("nan")
        pivot["egyenleg"] = pivot[2].fillna(0) - pivot[1].fillna(0)
        provisional_map = frame.groupby(
            dimension_columns, observed=True)["provisional"].max().to_dict()
        rows = []
        flow_selection = {
            "Kivitel": [(2, "Kivitel")],
            "Behozatal": [(1, "Behozatal")],
            "Egyenleg": [("egyenleg", "Egyenleg")],
            "Kivitel és behozatal": [(2, "Kivitel"), (1, "Behozatal")],
        }[query_flow]
        for flow_key, flow_label in flow_selection:
            part = pivot[dimension_columns].copy()
            part["Forgalom"] = flow_label
            part["value_eur"] = pivot[flow_key].to_numpy()
            if flow_key == "egyenleg":
                part = part[pivot[1].notna() | pivot[2].notna()]
            else:
                part = part[part["value_eur"].notna()]
            part["provisional"] = [
                provisional_map.get(tuple(row), False)
                for row in part[dimension_columns].itertuples(
                    index=False, name=None)]
            rows.append(part)
        return pd.concat(rows, ignore_index=True)

    def transform_query_values(frame):
        """EUR -> Mrd EUR / GDP % / share %, per selected value type.

        Egyenleg rows always stay in Mrd EUR (folyó áron, or mai
        árakon when that értéktípus is selected): the % options
        never convert the balance.
        """
        result = frame.copy()
        if ERTEKTIPUS == VALUE_GDP:
            result["Érték"] = [
                value / 1_000_000_000 if forgalom == "Egyenleg"
                else (value / gdp_for_period(period, BONTAS) * 100
                      if gdp_for_period(period, BONTAS)
                      else float("nan"))
                for period, forgalom, value in zip(
                    result["idoszak"], result["Forgalom"],
                    result["value_eur"])]
        elif ERTEKTIPUS == VALUE_SHARE:
            def share(period, forgalom, value):
                if forgalom == "Egyenleg":
                    return value / 1_000_000_000
                denominator = world.get(period, {}).get(
                    2 if forgalom == "Kivitel" else 1)
                return value / denominator * 100 if denominator \
                    else float("nan")
            result["Érték"] = [
                share(period, forgalom, value)
                for period, forgalom, value in zip(
                    result["idoszak"], result["Forgalom"],
                    result["value_eur"])]
        else:
            result["Érték"] = result["value_eur"] / 1_000_000_000
        return result

    raw_parts = []
    if DOMAIN in ("Termékek", "Együtt"):
        raw_parts.append(goods_query_rows())
    if DOMAIN in ("Szolgáltatások", "Együtt"):
        raw_parts.append(services_quarterly_query_rows()
                         if BONTAS == "Negyedéves"
                         else services_annual_query_rows())
    raw = pd.concat([part for part in raw_parts if len(part)],
                    ignore_index=True) if any(
                        len(part) for part in raw_parts) else \
        pd.DataFrame(columns=[
            "idoszak", "Adatkör", "Bontás", "Ország", "Kategóriakód",
            "Kategória", "Áttekintő kategória", "flow", "value_eur",
            "Forrás", "provisional"])
    if raw.empty:
        st.markdown(
            '<div class="leiras">Nincs találat a kiválasztott '
            'beállításokra. Próbáljon másik időszakot, országot vagy '
            'kategóriát.</div>', unsafe_allow_html=True)
        st.stop()
    dimensions = ["idoszak", "Adatkör", "Bontás", "Ország",
                  "Kategóriakód", "Kategória", "Áttekintő kategória",
                  "Forrás"]
    rows = transform_query_values(flow_rows(raw, dimensions))
    if rows.empty:
        st.markdown(
            '<div class="leiras">Nincs találat a kiválasztott '
            'beállításokra.</div>', unsafe_allow_html=True)
        st.stop()
    flow_order = {"Kivitel": 0, "Behozatal": 1, "Egyenleg": 2}
    domain_order = {"Termékek": 0, "Szolgáltatások": 1}
    rows["_flow_order"] = rows["Forgalom"].map(flow_order)
    rows["_domain_order"] = rows["Adatkör"].map(domain_order)
    rows = rows.sort_values(
        ["idoszak", "_domain_order", "Bontás", "Ország", "Kategória",
         "_flow_order"], kind="stable").reset_index(drop=True)
    table = pd.DataFrame({
        "Időszak": rows["idoszak"].map(
            lambda p: idoszak_cimke(p, BONTAS)),
        "Adatkör": rows["Adatkör"],
        "Bontás": rows["Bontás"],
        "Ország": rows["Ország"],
        "Kategóriakód": rows["Kategóriakód"],
        "Kategória": rows["Kategória"],
        "Áttekintő kategória": rows["Áttekintő kategória"],
        "Forgalom": rows["Forgalom"],
        value_column_name(): rows["Érték"],
        "Mértékegység": [
            "Mrd €" if forgalom == "Egyenleg" or ERTEKTIPUS in (
                VALUE_CURRENT, VALUE_CONSTANT)
            else ("GDP %-ában" if ERTEKTIPUS == VALUE_GDP
                  else "a forgalom %-ában")
            for forgalom in rows["Forgalom"]],
        "Forrás": rows["Forrás"],
    })
    if ERTEKTIPUS == VALUE_CONSTANT:
        table["Előzetes"] = ["igen" if flag else "nem"
                             for flag in rows["provisional"]]

    def download_header(sheet_domain, row_count):
        """Detailed export header: selection parameters travel with
        the file (Márton 2026-12-13)."""
        if ERTEKTIPUS == VALUE_CONSTANT:
            value_text = (f"változatlan árakon, milliárd euróban "
                          f"({BASE_LABELS.get(DOMAIN, '')}; közös "
                          "alapnegyedév a termékekre és a "
                          "szolgáltatásokra)")
        elif ERTEKTIPUS == VALUE_CURRENT:
            value_text = "folyó áron, milliárd euróban"
        elif ERTEKTIPUS == VALUE_GDP:
            value_text = ("a GDP százalékában (GDP: KSH STADAT "
                          "21.2.1.3. tábla, MNB-árfolyammal euróra "
                          "számítva); az egyenleg milliárd euróban, "
                          "folyó áron")
        else:
            value_text = ("a teljes forgalom százalékában; az "
                          "egyenleg milliárd euróban, folyó áron")
        from datetime import datetime
        from zoneinfo import ZoneInfo
        generated = datetime.now(ZoneInfo("Europe/Budapest")).strftime(
            "%Y. %m. %d. %H:%M")
        lines = [
            f"Magyar külkereskedelem — lekérdezés "
            f"({domain_label(sheet_domain)})",
            f"Adatkör: {domain_label(DOMAIN)}"
            + (f" (ez a munkalap: {domain_label(sheet_domain)})"
               if DOMAIN == "Együtt" else ""),
            f"Időbeli bontás: {BONTAS}",
            f"Időszak: {idoszak_cimke(IDOSZAKOK[0], BONTAS)} – "
            f"{idoszak_cimke(IDOSZAKOK[-1], BONTAS)}",
            f"Értéktípus: {value_text}",
            "Országok és országcsoportok: "
            + ", ".join(query_partners),
        ]
        if sheet_domain in ("Termékek", "Együtt"):
            lines.append(
                f"Termékkategóriák ({GOODS_LEVEL.lower()}): "
                + ", ".join(query_goods_labels))
        if sheet_domain in ("Szolgáltatások", "Együtt"):
            service_names = service_category_names()
            lines.append(
                "Szolgáltatáskategóriák: " + ", ".join(
                    service_names.get(code, code)
                    for code in sorted(category_codes or ())))
        lines += [
            f"Megjelenített forgalom: {query_flow} "
            "(az egyenleg minden értéktípusban euróban szerepel)",
            f"Sorok száma: {row_count}",
            f"Letöltve: {generated} (Budapest)",
            "A „Forrás” oszlop soronként jelöli a pontos forrást "
            "(KSH Statinfo tábla és időszak).",
            "Országcsoport kiválasztásakor a csoport országai külön "
            "sorokban szerepelnek; a csoportösszesen és a tagországok "
            "sorai nem adhatók össze.",
        ]
        if sheet_domain in ("Szolgáltatások", "Együtt") and \
                BONTAS == "Negyedéves":
            lines.append(
                "Negyedéves szolgáltatásoknál az Összesen, a "
                "Kategóriák szerint és a Partnerek szerint bontás "
                "sorai nem adhatók össze: ugyanazt a forgalmat "
                "mutatják háromféleképpen.")
        if ERTEKTIPUS == VALUE_CONSTANT:
            lines.append(
                "Az „Előzetes: igen” sorok az utolsó elérhető "
                "árindexszel számoltak; az árindex megjelenésekor "
                "módosulnak.")
        return lines

    value_format = "%.2f" if ERTEKTIPUS in (VALUE_GDP, VALUE_SHARE) \
        else "%.3f"
    value_suffix = (
        "gdp_szazalek" if ERTEKTIPUS == VALUE_GDP
        else "forgalom_szazalek" if ERTEKTIPUS == VALUE_SHARE
        else "valtozatlan_arakon" if ERTEKTIPUS == VALUE_CONSTANT
        else "folyo_aron")

    def download_button(label, sheets, filename, help_text, key):
        if sum(len(df) for _h, df in sheets.values()) > \
                EXCEL_MAX_ROWS - 10:
            st.markdown(
                '<div class="leiras">A táblázat túl nagy '
                'Excel-letöltéshez '
                f'(az Excel korlátja {EXCEL_MAX_ROWS} sor). Szűkítse '
                'a lekérdezést.</div>', unsafe_allow_html=True)
            return
        st.download_button(
            label,
            data=lambda sheets=sheets: excel_fajl_adatok(sheets),
            file_name=filename,
            mime="application/vnd.openxmlformats-officedocument."
                 "sheetml.sheet",
            on_click="ignore", key=key, help=help_text)

    # Separate goods/services tables (Együtt) or the single domain
    # table; pooled Együtt view remains as a download option.
    domain_tables = {}
    if DOMAIN == "Együtt":
        for domain_name in ("Termékek", "Szolgáltatások"):
            part = table[table["Adatkör"] == domain_name] \
                .reset_index(drop=True)
            if len(part):
                domain_tables[domain_name] = part
    else:
        domain_tables[DOMAIN] = table

    st.markdown(
        f"Találatok száma: {_hu_number(len(table), 0)} sor"
        + (" (" + ", ".join(
            f"{name.lower()}: {_hu_number(len(part), 0)}"
            for name, part in domain_tables.items()) + ")"
           if DOMAIN == "Együtt" else ""))
    for domain_name, part in domain_tables.items():
        if DOMAIN == "Együtt":
            st.markdown(
                f'<div class="szakasz-cim">{domain_name}</div>',
                unsafe_allow_html=True)
        st.dataframe(
            part, width="stretch", height=520,
            column_config={value_column_name():
                           st.column_config.NumberColumn(
                               format=value_format)})
        download_button(
            f"{domain_name} letöltése Excel-fájlként"
            if DOMAIN == "Együtt" else "Letöltés Excel-fájlként",
            {domain_name: (download_header(domain_name, len(part)),
                           part)},
            f"magyar_kulkereskedelem_{domain_name.lower()}_"
            f"{IDOSZAKOK[0]}_{IDOSZAKOK[-1]}_{value_suffix}.xlsx",
            "A táblázat letöltése részletes fejléccel és soronkénti "
            "pontos forrással.",
            key=f"query_download_{domain_name}")
    if DOMAIN == "Együtt" and len(domain_tables) == 2:
        pooled_sheets = {
            domain_label("Együtt"): (download_header("Együtt",
                                                      len(table)),
                                     table)}
        for domain_name, part in domain_tables.items():
            pooled_sheets[domain_name] = (
                download_header(domain_name, len(part)), part)
        download_button(
            "Teljes külkereskedelem letöltése (közös + külön "
            "munkalapok)",
            pooled_sheets,
            f"magyar_kulkereskedelem_teljes_"
            f"{IDOSZAKOK[0]}_{IDOSZAKOK[-1]}_{value_suffix}.xlsx",
            "Egy fájl három munkalappal: közös (összevont) táblázat, "
            "valamint a termékek és a szolgáltatások külön "
            "munkalapon, mindegyik részletes fejléccel.",
            key="query_download_egyutt")


# ---------- Módszertan ----------
else:
    st.markdown('<div class="szakasz-cim">Módszertan</div>',
                unsafe_allow_html=True)
    st.markdown(
        '<div class="leiras">Itt olvasható, honnan származnak az '
        'adatok, és hogyan számítjuk a bemutatott értékeket.</div>',
        unsafe_allow_html=True)

    st.markdown('<div class="szakasz-cim">Források</div>',
                unsafe_allow_html=True)
    render_scrollable_table(pd.DataFrame(
        [{"Adatkör": title, "Forrás": source, "Megjegyzés": note}
         for title, source, note in source_descriptions()]))

    st.markdown('<div class="szakasz-cim">Elérhető időszakok</div>',
                unsafe_allow_html=True)
    dataset_labels = {
        "goods_monthly": "Termékek (havi)",
        "services_quarterly": "Szolgáltatások (negyedéves)",
        "services_annual_cross": "Szolgáltatások (éves bontás)",
        "price_goods_ke": "Termékárindexek",
        "price_services_sg": "Szolgáltatási árak",
        "gdp_quarterly": "GDP (negyedéves)",
        "mnb_eur_huf": "MNB EUR/HUF középárfolyam",
    }
    availability_rows = []
    for dataset_id, label in dataset_labels.items():
        raw = CATALOG["infos"][dataset_id]
        vintage = raw["vintage"]
        availability_rows.append({
            "Adatkör": label,
            "Elérhető időszak": (
                f"{_vintage_period_text(vintage.get('coverage_start'))} – "
                f"{_vintage_period_text(vintage.get('coverage_end'))}"
                if vintage else "—"),
            "Legutóbbi időszak": _vintage_period_text(
                vintage.get("latest_period")),
        })
    render_scrollable_table(pd.DataFrame(availability_rows))
    st.markdown(
        '<div class="leiras">Az adatkörök egymástól függetlenül '
        'bővülnek, ahogy az új adatok megjelennek: a termékadat nem '
        'vár a szolgáltatásokra, és a GDP-arány csak olyan időszakra '
        'számítható, amelyre GDP-adat is van. A teljes külkereskedelem mutatói a '
        'legutóbbi közös időszakot mutatják; a frissebb termékadat a '
        'Termékek nézetben érhető el. A legelső becslések nem '
        'kerülnek be az oldalra: a részletes adatokra várunk (a '
        'termékeknél ez jellemzően a tárgyhónap után körülbelül '
        f'{_lag_days_text("goods_monthly")} nappal, a '
        'szolgáltatásoknál körülbelül '
        f'{_lag_days_text("services_quarterly")} nappal, a GDP-nél '
        f'körülbelül {_lag_days_text("gdp_quarterly")} nappal a '
        'negyedév vége után történik).</div>',
        unsafe_allow_html=True)

    _goods_latest_diff = _percent_text(_overlap_total_rel_diff(
        "goods", f"{GOODS_SEGMENTS[-1][0]} vs {GOODS_SEGMENTS[-2][0]}")
        if len(GOODS_SEGMENTS) > 1 else None)
    _goods_first_diff = _overlap_total_rel_diff(
        "goods", f"{GOODS_SEGMENTS[1][0]} vs {GOODS_SEGMENTS[0][0]}"
        if len(GOODS_SEGMENTS) > 1 else "")
    _goods_seam_year = (GOODS_SEGMENTS[-1][1][:4]
                        if GOODS_SEGMENTS else "")
    _goods_overlap_year = (GOODS_SEGMENTS[1][1][:4]
                           if len(GOODS_SEGMENTS) > 1 else "")
    st.markdown('<div class="szakasz-cim">A termékadatok forrása</div>',
                unsafe_allow_html=True)
    st.markdown(
        '<div class="leiras">A termékforgalom minden időszakban '
        f'KSH-adat, {len(GOODS_SEGMENTS)} egymást követő táblából '
        f'összefűzve: {segment_range_text(GOODS_SEGMENTS)}. '
        'A táblák szerkezete (országok, termékkategóriák, '
        'euróérték) azonos; az átfedő időszakokban mindig a '
        'frissebb tábla adata szerepel. Az átfedéseket '
        f'ellenőriztük: {_goods_overlap_year}-ben a két tábla '
        + ('minden értéke egyezik; '
           if _goods_first_diff == 0 else
           f'összesített értéke mintegy '
           f'{_percent_text(_goods_first_diff)} százalékkal tér el; ')
        + f'a {_goods_seam_year}-től használt frissebb tábla '
        f'összesített értéke mintegy {_goods_latest_diff} '
        'százalékkal magasabb a korábbi tábláénál (a KSH utólagos '
        f'pontosítása miatt), ezért a {_goods_seam_year}-es '
        'módszertani változásnál kismértékű szinteltérés '
        'lehetséges. Partnerként behozatalnál a feladó, kivitelnél '
        'a rendeltetési ország szerepel.</div>',
        unsafe_allow_html=True)

    _svc_partner_diff = _percent_text(_overlap_total_rel_diff(
        "services",
        f"{SERVICES_PARTNER_SEGMENTS[-1][0]} vs "
        f"{SERVICES_PARTNER_SEGMENTS[-2][0]}")
        if len(SERVICES_PARTNER_SEGMENTS) > 1 else None)
    _svc_annual_diff = _percent_text(_overlap_total_rel_diff(
        "services",
        f"{SERVICES_ANNUAL_SEGMENTS[-1][0]} vs "
        f"{SERVICES_ANNUAL_SEGMENTS[-2][0]}")
        if len(SERVICES_ANNUAL_SEGMENTS) > 1 else None)
    _svc_seam_year = (SERVICES_PARTNER_SEGMENTS[-1][1][:4]
                      if SERVICES_PARTNER_SEGMENTS else "")
    st.markdown('<div class="szakasz-cim">A szolgáltatásbontások '
                'korlátai</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="leiras">Negyedévente a szolgáltatások '
        'kategóriabontása és országbontása csak külön-külön érhető '
        'el: nem tudjuk negyedéves bontásban megmondani, hogy egy adott országgal mely '
        'kategóriákban kereskedtünk. A kettő együttes bontása éves '
        f'adatokból, {SERVICES_YEARS[0]}-től készül, ezért a '
        'szolgáltatások és a teljes külkereskedelem nézet '
        'bontási oldalai '
        'évesek. A negyedéves áttekintés rangsorai a két bontást '
        'külön mutatják. A régebbi '
        'időszakok a KSH egy korábbi táblájából '
        'származnak, az átfedő időszakokban mindig a frissebb '
        'tábla adata szerepel. Az átfedéseket ellenőriztük: a '
        'frissebb tábla összesített értéke a negyedéves '
        f'partnerbontásban mintegy {_svc_partner_diff}, az éves '
        f'bontásban mintegy {_svc_annual_diff} százalékkal '
        f'magasabb a korábbi tábláénál, ezért a {_svc_seam_year}-es '
        'módszertani változásnál kismértékű szinteltérés '
        'lehetséges.</div>',
        unsafe_allow_html=True)
    st.markdown('<div class="szakasz-cim">Országcsoportok</div>',
                unsafe_allow_html=True)
    st.markdown(
        '<div class="leiras">Az ábrákon és a választókban szereplő '
        'országcsoportok összetétele minden időszakban azonos, '
        'hogy az értékek időben összehasonlíthatók legyenek. Az '
        '<b>Európai Unió</b> a jelenlegi tagországokat tartalmazza '
        'Magyarország nélkül (a partner mindig a másik ország): '
        'az Egyesült Királyság minden időszakban EU-n kívüli, '
        'Horvátország minden időszakban EU-n belüli országnak '
        'számít. Az <b>EU-n kívüli országok</b> csoportja minden '
        'többi partnert tartalmaz, így az EU-n belüli és kívüli '
        'érték összege a <b>Világ összesen</b> értékét '
        'adja. A szolgáltatásoknál az EU-n kívüli érték a világ '
        'összesen és az EU-tagországok különbsége, ezért az '
        'EU-országok szerint nem részletezett szolgáltatásforgalom '
        'és az EU-intézményekkel folytatott forgalom is ebben a '
        'csoportban szerepel. A világ összesen a különleges '
        'partnerkódokat is tartalmazza (például nyílt tenger, meg '
        'nem nevezett partner); ezek nem országok, ezért a '
        'rangsorokban nem szerepelnek, de az összesenek részei. '
        'A kontinensek összege önmagában nem adja ki a világ '
        'összesen értékét: a szolgáltatások közzétett összesenei '
        'országok szerint nem részletezett összegeket is '
        'tartalmaznak. Ezeket az <b>Egyéb és nem részletezett '
        'országok</b> csoport mutatja, így a kontinensek és ez a '
        'csoport együtt pontosan a világ összesen értékét adja. '
        'A szolgáltatások kontinensértékei a KSH közzétett '
        'kontinensösszeseneit követik, ahol ilyen van; ezek '
        'besorolása helyenként eltér az alábbi országlistáktól '
        '(például Törökország a szolgáltatásoknál Európához, a '
        'termékeknél Ázsiához tartozik). A termékek '
        'árindexénél a KSH EU-bontását használjuk, amelynek '
        'összetétele a régebbi években az akkori tagságot követi; '
        'ez csak a változatlan árakon számított értékeket érinti '
        'kismértékben. Ha több, egymást átfedő országcsoportot vagy '
        'országot választ ki, az érték az egyesítésüket mutatja: '
        'minden partner csak egyszer számít bele. Így az Európai '
        'Unió és az EU-n kívüli országok együtt a Világ összesen '
        'értékét adja, az Európai Unió és egy EU-tagország együtt '
        'pedig az Európai Unió értékét. Az egyes csoportokba '
        'tartozó országok:</div>',
        unsafe_allow_html=True)

    def _aggregate_members_text(name):
        codes = AGGREGATES[name]
        names = sorted(
            COUNTRY_NAMES.get(code) or SPECIAL_PARTNER_NAMES.get(code)
            or code for code in codes)
        return ", ".join(names)

    _geo_rows = []
    for _name in AGGREGATES:
        if _name == "Különleges partnerkódok":
            continue
        if _name == "Világ összesen":
            _members = ("Minden partnerország, valamint a "
                        "különleges partnerkódok (nyílt tenger, "
                        "készletek, meg nem nevezett partner).")
        elif _name == "Egyéb és nem részletezett országok":
            _members = ("A világ összesennek az a része, amely "
                        "egyetlen kontinenshez sem sorolható: "
                        "országok szerint nem részletezett "
                        "összegek, nemzetközi szervezetek és "
                        "különleges partnerkódok. A kontinensekkel "
                        "együtt a világ összesen értékét adja.")
        elif _name == "EU-n kívüli országok":
            _members = ("Minden partner, amely nem szerepel az "
                        "Európai Unió csoportjában, beleértve az "
                        "Egyesült Királyságot és a különleges "
                        "partnerkódok EU-n kívüli részét.")
        else:
            _members = _aggregate_members_text(_name)
        _geo_rows.append({"Országcsoport": _name,
                          "Tagok": _members})
    render_scrollable_table(pd.DataFrame(_geo_rows), max_height=500)

    st.markdown('<div class="szakasz-cim">Értéktípusok</div>',
                unsafe_allow_html=True)
    base_text = (BASE_LABELS.get("Együtt")
                 or "árindexadat még nem érhető el")
    st.markdown(
        '<div class="leiras"><b>Folyó áron:</b> euróban, ahogy a '
        'forrás közli. <b>Változatlan árakon:</b> minden időszak értéke '
        'egyetlen, a termékekre és a szolgáltatásokra közös '
        'alapnegyedév árszintjén kifejezve (az alapnegyedév '
        f'jelölése jelenleg: {html.escape(base_text)}), így az árak változása nem '
        'torzítja az időszakok összehasonlítását, és a teljes '
        'külkereskedelem '
        'értékek is azonos árszinten adódnak össze. Az alapnegyedév '
        'a legutóbbi olyan negyedév, amelyre mindkét árindex '
        'rendelkezésre áll; csak akkor lép tovább, ha mindkettő '
        'megérkezett, ezért a termékek és a szolgáltatások alapja '
        'soha nem tér el egymástól. A felirat mindig a tényleges '
        'alapot mutatja. A termékeknél termékcsoportonként, a '
        'szolgáltatásoknál ágazatonként eltérő árindexet használunk; '
        'a szolgáltatásoknál ez közelítés, mert az árindex nem '
        'kifejezetten külkereskedelmi árakat mér, és egyes '
        'kategóriákra (például '
        f'{html.escape(_no_proxy_service_examples())}) nincs '
        'megfelelő index — ott az '
        'összesített szolgáltatási indexet használjuk. Az árindexek '
        'forintárakat mérnek, ezért az átszámításnál az árfolyam '
        'változásának hatását is kiszűrjük: az euróértéket az '
        'időszaki átlagárfolyamon forintra számítjuk, az árváltozást '
        'levonjuk, majd az alapidőszaki árfolyamon számítjuk vissza '
        'euróra. Ha a legfrissebb forgalmi időszakra még nincs '
        'árindex, az előző időszak '
        'indexével számolunk, és az értéket „előzetes” jelöléssel '
        'látjuk el; az árindex megjelenésekor az érték módosul. '
        '<b>A GDP százalékában:</b> csak negyedéves és éves bontásban '
        'választható, és csak akkor, ha a kiválasztott időszak minden '
        'részére van GDP-adat. A GDP forintértékét az MNB napi '
        'középárfolyamának időszaki átlaga számítja át euróra; '
        'forintérték az alkalmazásban sehol nem jelenik meg. '
        '<b>A forgalom százalékában:</b> a kivitel a teljes kivitel, '
        'a behozatal a teljes behozatal arányában. '
        '<b>Az egyenleg</b> minden nézetben a kivitel és a behozatal '
        'különbsége, és mindig euróban szerepel: folyó áron, illetve '
        'változatlan árakon, ha az az értéktípus van kiválasztva. A '
        'százalékos nézetek az egyenleget nem alakítják át.</div>',
        unsafe_allow_html=True)

    st.markdown('<div class="szakasz-cim">Kategóriák</div>',
                unsafe_allow_html=True)
    st.markdown(
        '<div class="leiras">A termékkategóriák két szinten '
        'jeleníthetők meg: áttekintő szinten kevés, tág '
        'kategóriával, részletes szinten sok, szűk kategóriával. '
        'A szint a bal oldali beállításokban választható, és csak '
        'a termékekre vonatkozik. A szolgáltatások mindig a '
        f'{len(service_categories())} részletes kategóriában '
        'jelennek meg, a teljes külkereskedelem nézetben is. '
        'A példák szemléltető jellegűek.</div>',
        unsafe_allow_html=True)

    st.markdown('<div class="szakasz-cim">Termékkategóriák</div>',
                unsafe_allow_html=True)
    middle_names = product_category_names("Áttekintő szint")
    detailed_names = product_category_names("Részletes (KN2)")
    taxonomy_table = pd.DataFrame([
        {"Kód": code,
         "Részletes kategória": detailed_names[code],
         "Jellemző példák": KN2_PRODUCT_EXAMPLES.get(code, "—"),
         "Áttekintő kategória": middle_names.get(code, "—")}
        for code in sorted(detailed_names, key=int)
    ])
    st.markdown(
        f'<div class="leiras">{len(product_categories("Áttekintő szint"))} '
        f'áttekintő és {len(detailed_names)} részletes '
        'termékkategória.</div>',
        unsafe_allow_html=True)
    render_scrollable_table(taxonomy_table, max_height=500)

    st.markdown('<div class="szakasz-cim">Szolgáltatáskategóriák</div>',
                unsafe_allow_html=True)
    service_detailed = service_category_names()
    service_table = pd.DataFrame([
        {"Kód": code,
         "Kategória": service_detailed[code],
         "Jellemző példák": SERVICE_CATEGORY_EXAMPLES.get(
             service_detailed[code], "—")}
        for code in service_detailed
    ])
    st.markdown(
        f'<div class="leiras">{len(service_detailed)} '
        'szolgáltatáskategória. A kategóriák összege kiadja a '
        'teljes szolgáltatásforgalmat.</div>',
        unsafe_allow_html=True)
    render_scrollable_table(service_table, max_height=500)

    st.markdown('<div class="szakasz-cim">Utólagos módosítások</div>',
                unsafe_allow_html=True)
    st.markdown(
        '<div class="leiras">A KSH a közelmúlt időszakainak adatait '
        'utólag pontosíthatja, ezért a korábban közelmúltbeli értékek '
        'kismértékben változhatnak az adatfrissítések nyomán.</div>',
        unsafe_allow_html=True)
