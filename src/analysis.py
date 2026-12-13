"""Helpers for preparing dashboard analysis inputs."""

import pandas as pd

from src.reference import AGGREGATES, SPECIAL_PARTNER_CODES

_SPECIAL_PARTNER_CODE_SET = set(SPECIAL_PARTNER_CODES)


def exclude_special_partners(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy that excludes special partner codes from dashboard analysis."""
    return df.loc[~df["partner"].isin(_SPECIAL_PARTNER_CODE_SET)].copy()


def selectable_aggregate_names() -> list[str]:
    """Return aggregates that include at least one regular partner code."""
    return [
        name
        for name, partner_codes in AGGREGATES.items()
        if not set(partner_codes).issubset(_SPECIAL_PARTNER_CODE_SET)
    ]


def same_months_previous_year(months):
    """Return the matching calendar months from one year earlier."""
    return [
        f"{int(month[:4]) - 1:04d}-{month[5:7]}"
        for month in months
    ]


def previous_year_flow_totals(
    df: pd.DataFrame,
    months,
    row_mask: pd.Series | None = None,
) -> dict[int, float]:
    """Sum flows for the matching months one year earlier, regardless of UI range."""
    previous_months = same_months_previous_year(months)
    selected = df["month"].isin(previous_months)
    if row_mask is not None:
        selected &= row_mask
    totals = (
        df.loc[selected, ["flow", "value_eur"]]
        .groupby("flow")["value_eur"]
        .sum()
    )
    return {flow: float(totals.get(flow, 0.0)) for flow in (1, 2)}


def period_group_totals(df, period, flow, group_column):
    """Sum detailed records by group for one selected time period and flow."""
    selected = df.loc[
        (df["idoszak"] == period)
        & (df["flow"] == flow)
        & (df["product"] != "TOTAL")
    ]
    return selected.groupby(group_column)["value_eur"].sum().sort_values(
        ascending=False,
        kind="stable",
    )


def period_distribution(df, period, flow, group_column, limit,
                        denominator=None):
    """Top groups + signed remainder, shares of ``denominator``.

    The denominator is the full flow total when the caller knows it
    (audit M8); negatives are kept in the signed remainder instead
    of being dropped, and ties break by label for determinism.
    """
    totals = period_group_totals(df, period, flow, group_column)
    if denominator is None:
        denominator = float(totals.sum())
    ordered = totals.reset_index()
    ordered.columns = ["label", "value"]
    ordered = ordered.sort_values(
        ["value", "label"], ascending=[False, True], kind="stable")
    items = [(str(row.label), float(row.value))
             for row in ordered.head(limit).itertuples(index=False)]
    remainder = float(denominator) - sum(value for _l, value in items)
    if abs(remainder) > max(1.0, abs(float(denominator)) * 1e-9):
        items.append(("Egyéb", remainder))
    return [
        (label, value, value / denominator * 100 if denominator else 0.0)
        for label, value in items
    ]


def rank_color_map(groups, palette, other_label="Egyéb", other_color="#9E9E9E"):
    """Assign the same palette sequence by displayed rank and keep the remainder grey."""
    colors = {}
    rank = 0
    others = (other_label,) if isinstance(other_label, str) \
        else tuple(other_label)
    for group in groups:
        if group in others:
            colors[group] = other_color
        else:
            colors[group] = palette[rank % len(palette)]
            rank += 1
    return colors


# ---------------------------------------------------------------------------
# KSH-migracio: idoszak-logika, ertektipusok, frissesseg-szabalyok.
# Kanonikus idoszakformatumok: havi "2026-10", negyedeves "2026-Q3",
# eves "2026". Minden szabaly itt, tisztan tesztelhetoen el; az app csak
# megjelenit.
# ---------------------------------------------------------------------------

DOMAINS = ("Termékek", "Szolgáltatások", "Együtt")
FREQUENCIES = ("Havi", "Negyedéves", "Éves")
VALUE_CURRENT = "Folyó áron (EUR)"
VALUE_CONSTANT = "Változatlan árakon"
VALUE_GDP = "GDP %-ában"
VALUE_SHARE = "A forgalom %-ában"
VALUE_TYPES = (VALUE_CURRENT, VALUE_CONSTANT, VALUE_GDP, VALUE_SHARE)

MONTH_NAMES_HU = [
    "január", "február", "március", "április", "május", "június",
    "július", "augusztus", "szeptember", "október", "november", "december",
]
# Fallback chain seams, used only when the chain-validation metadata
# files are unavailable.  The dashboard normally derives every seam
# (and every other data-dependent year/period in its texts) from
# data/reference/*_chain_validation.json + data/vintage/*.json, so a
# future re-chain or new data vintage updates the texts by itself.
SEAM_MONTHS = ("2015-01", "2022-01")
SEAM_MONTH = "2022-01"  # compat: latest seam

METHODOLOGY_CHANGES = (
    ("Termékek", "2015-01", "Havi",
     "2015-től a termékadatok újabb KSH-táblából származnak"),
    ("Termékek", "2022-01", "Havi",
     "2022-től a termékadatok újabb KSH-táblából származnak"),
    ("Szolgáltatások", "2019-Q1", "Negyedéves",
     "2019-től a szolgáltatások partnerbontása és éves bontása "
     "újabb KSH-táblából származik"),
)


def build_methodology_changes(goods_segments, services_partner_segments,
                              services_annual_segments):
    """Methodology-change entries derived from chain segment metadata.

    Segments are [(table_code, start_period, end_period_or_None), ...]
    in chain order; every segment after the first is a change at its
    start period.  Services partner (quarterly) and annual-cross
    changes in the same year merge into one note.
    """
    changes = []
    for _code, start, _end in list(goods_segments)[1:]:
        changes.append((
            "Termékek", start, "Havi",
            f"{start[:4]}-től a termékadatok újabb KSH-táblából "
            "származnak"))
    services = {}
    for _code, start, _end in list(services_partner_segments)[1:]:
        services.setdefault(start[:4], []).append("partnerbontása")
    for _code, start, _end in list(services_annual_segments)[1:]:
        services.setdefault(str(start)[:4], []).append("éves bontása")
    for year in sorted(services):
        parts = services[year]
        what = " és ".join(parts) if len(parts) == 1 else \
            ", ".join(parts[:-1]) + " és " + parts[-1]
        changes.append((
            "Szolgáltatások", f"{year}-Q1", "Negyedéves",
            f"{year}-től a szolgáltatások {what} újabb "
            "KSH-táblából származik"))
    return tuple(changes)


def segment_range_text(segments, latest_text=None):
    """'2010–2014, 2015–2021 és 2022-től' from chain segments.

    The final (open) segment is 'YYYY-től' unless ``latest_text``
    (the actual coverage end) is given, e.g. '2022–2026'.
    """
    parts = []
    segments = list(segments)
    for index, (_code, start, end) in enumerate(segments):
        start_year = str(start)[:4]
        if index == len(segments) - 1 and end in (None, "latest"):
            parts.append(f"{start_year}–{latest_text}" if latest_text
                         else f"{start_year}-től")
        else:
            parts.append(f"{start_year}–{str(end)[:4]}")
    if len(parts) <= 1:
        return parts[0] if parts else ""
    return ", ".join(parts[:-1]) + " és " + parts[-1]


def segment_source_label(code, segments, description):
    """'KSH Statinfo KA0130 (KN-tábla, 2022-től)' from segments."""
    segments = list(segments)
    for index, (segment_code, start, end) in enumerate(segments):
        if segment_code != code:
            continue
        if index == len(segments) - 1 and end is None:
            period_text = f"{str(start)[:4]}-től"
        elif end is not None:
            period_text = f"{str(start)[:4]}–{str(end)[:4]}"
        else:
            period_text = f"{str(start)[:4]}-től"
        return f"KSH Statinfo {code} ({description}, {period_text})"
    return None


def value_type_phrase(value_type, base_label=None, domain=None,
                      flow=None):
    """Plain-Hungarian értéktípus phrase for chart titles/axes.

    Share mode names its domain-scoped denominator; constant prices
    name the base period; egyenleg is handled by callers (EUR-only).
    """
    if value_type == VALUE_CONSTANT:
        return (f"változatlan árakon ({base_label})" if base_label
                else "változatlan árakon")
    if value_type == VALUE_GDP:
        return "a GDP százalékában"
    if value_type == VALUE_SHARE:
        scope = {"Termékek": "teljes termék",
                 "Szolgáltatások": "teljes szolgáltatás",
                 "Együtt": "teljes (termék- és szolgáltatás-)"}.get(
                     domain, "teljes ")
        direction = "kivitel" if flow == 2 else \
            "behozatal" if flow == 1 else "forgalom"
        return f"a {scope}{direction} százalékában"
    return "folyó áron"


def balance_price_phrase(value_type, base_label=None):
    """Price basis of the egyenleg (EUR-only): constant-price mode
    deflates it to the base period, every other mode is folyó áron."""
    if value_type == VALUE_CONSTANT:
        return (f"változatlan árakon ({base_label})" if base_label
                else "változatlan árakon")
    return "folyó áron"


def period_range_text(periods, frequency):
    """'2025. III. negyedév – 2026. III. negyedév' (or one period)."""
    if not periods:
        return ""
    first = period_label_long_hu(periods[0], frequency)
    if len(periods) == 1 or periods[0] == periods[-1]:
        return first
    return f"{first} – {period_label_long_hu(periods[-1], frequency)}"



def methodology_change_notes(domain, periods, frequency, changes=None):
    """Footnote texts for methodology changes inside the range.

    A change is relevant only when the displayed range starts before
    it and ends at or after it.  Együtt shows both domains' changes.
    """
    if not periods:
        return []
    domains = ("Termékek", "Szolgáltatások") if domain == "Együtt" \
        else (domain,)
    notes = []
    for change_domain, effective, native_frequency, text in \
            (METHODOLOGY_CHANGES if changes is None else changes):
        if change_domain not in domains:
            continue
        if native_frequency == "Havi":
            effective_period = month_to_period(effective, frequency)
        else:
            effective_period = quarter_to_period(effective, frequency)
        if periods[0] < effective_period <= periods[-1]:
            notes.append(
                f"Módszertani változás: {text}. A változás helyén "
                "kismértékű szinteltérés lehetséges; a részletek a "
                "Módszertan oldalon olvashatók.")
    return notes


def month_to_period(month, frequency):
    """'2026-10' -> canonical period at the given frequency."""
    year, mon = month[:4], int(month[5:7])
    if frequency == "Havi":
        return month
    if frequency == "Negyedéves":
        return f"{year}-Q{(mon - 1) // 3 + 1}"
    return year


def quarter_to_period(quarter, frequency):
    """'2026-Q3' -> canonical period (quarterly or annual)."""
    if frequency == "Éves":
        return quarter[:4]
    return quarter


def period_year(period):
    return int(period[:4])


def previous_year_period(period, frequency):
    year = period_year(period) - 1
    if frequency == "Éves":
        return f"{year:04d}"
    return f"{year:04d}{period[4:]}"


# ---------------------------------------------------------------------------
# Like-for-like YoY comparisons for an incomplete final period.
#
# A period at the view frequency may only be partly observed in the
# native data (goods are monthly, services quarterly): e.g. the annual
# period "2026" with goods months Jan-Oct, or "2026-Q4" with October
# only.  The current value then covers just the observed sub-periods,
# so the previous-year comparison must cover exactly the same
# sub-periods one year earlier -- never the full previous year/quarter.
# ---------------------------------------------------------------------------

def _native_to_period(native_period, native_frequency, frequency):
    if native_frequency == "Havi":
        return month_to_period(native_period, frequency)
    return quarter_to_period(native_period, frequency)


def expected_subperiod_count(frequency, native_frequency):
    """Native sub-periods in a complete period at the view frequency."""
    if native_frequency == "Havi":
        return {"Havi": 1, "Negyedéves": 3, "Éves": 12}[frequency]
    # Services are native quarterly; there is no monthly services view.
    return {"Negyedéves": 1, "Éves": 4}[frequency]


def observed_subperiods(period, frequency, native_periods,
                        native_frequency):
    """Native sub-periods of ``period`` that are actually observed.

    ``native_periods`` is the sorted list of available native periods
    (goods months "2026-10", services quarters "2026-Q3").
    """
    return [
        native for native in native_periods
        if _native_to_period(native, native_frequency, frequency) == period
    ]


def previous_year_subperiods(subperiods, native_frequency):
    """The same native sub-periods one year earlier."""
    return [
        previous_year_period(native, native_frequency)
        for native in subperiods
    ]


def like_for_like_previous(period, frequency, native_periods,
                           native_frequency):
    """Previous-year comparison window for ``period``.

    Returns a dict with the observed native sub-periods of the current
    period, the matching previous-year sub-periods (restricted to
    those present in ``native_periods``), whether the current period
    is complete, and the previous period label.  When the current
    period is incomplete the previous window is exactly the observed
    sub-periods shifted back one year; when it is complete the window
    is the full previous period.
    """
    observed = observed_subperiods(
        period, frequency, native_periods, native_frequency)
    available = set(native_periods)
    previous_subperiods = [
        native for native in previous_year_subperiods(
            observed, native_frequency)
        if native in available
    ]
    return {
        "period": period,
        "previous_period": previous_year_period(period, frequency),
        "observed_subperiods": observed,
        "previous_subperiods": previous_subperiods,
        "complete": len(observed) >= expected_subperiod_count(
            frequency, native_frequency),
    }


def seam_category_positions(periods, frequency):
    """[(seam_month, x position)] for KN table seams in range."""
    positions = []
    for seam_month in SEAM_MONTHS:
        seam = month_to_period(seam_month, frequency)
        if seam in periods and periods and periods[0] < seam:
            positions.append((seam_month, periods.index(seam) - 0.5))
    return positions


def seam_category_position(periods, frequency):
    """Category-axis x position of the 2022 KN seam, or None.

    Overview time-series charts use a Plotly category axis whose
    coordinates are the integer category indices.  The seam line must
    therefore be placed by index (the boundary just before the first
    KSH period), not by period label: in the annual view the label
    "2022" is a numeric string, which Plotly coerces to the category
    coordinate 2022 and blows the axis range up to ~2035, squashing
    the chart into a sliver at the left edge.
    """
    seam = month_to_period(SEAM_MONTH, frequency)
    if seam not in periods or not periods or periods[0] >= seam:
        return None
    return periods.index(seam) - 0.5


def period_label_hu(period, frequency):
    """Short Hungarian period label, e.g. '2026. okt.', '2026 Q3', '2026'."""
    if frequency == "Havi":
        short = ["jan.", "feb.", "már.", "ápr.", "máj.", "jún.",
                 "júl.", "aug.", "szept.", "okt.", "nov.", "dec."]
        return f"{period[:4]}. {short[int(period[5:7]) - 1]}"
    if frequency == "Negyedéves":
        return f"{period[:4]} Q{period[-1]}"
    return period


def period_label_long_hu(period, frequency):
    """Long Hungarian label, e.g. '2026. október', '2026. III. negyedév'."""
    if frequency == "Havi":
        return f"{period[:4]}. {MONTH_NAMES_HU[int(period[5:7]) - 1]}"
    if frequency == "Negyedéves":
        roman = ["I.", "II.", "III.", "IV."][int(period[-1]) - 1]
        return f"{period[:4]}. {roman} negyedév"
    return f"{period}."


def constant_price_label(base_period, frequency):
    """Constant-price base label for the common base quarter.

    One short label for goods and services, e.g. '2026 Q2'; the
    monthly/annual forms remain for the fallback when one deflator
    dataset is missing.
    """
    if base_period is None:
        return "változatlan árakon"
    if frequency == "Havi":
        return str(base_period)
    if frequency == "Negyedéves":
        return f"{base_period[:4]} Q{base_period[-1]}"
    return str(base_period)


def allowed_frequencies(domain, page):
    """Control matrix: services/combined breakdowns are annual only."""
    if domain == "Termékek":
        return FREQUENCIES
    if page in ("Földrajzi bontás", "Termék-/kategóriabontás", "Összehasonlítás"):
        return ("Éves",)
    return ("Negyedéves", "Éves")


def allowed_value_types(frequency, *, has_deflator=True, has_gdp=True):
    """GDP % is quarterly/yearly only; constant needs a deflator dataset."""
    options = [VALUE_CURRENT]
    if has_deflator:
        options.append(VALUE_CONSTANT)
    if has_gdp and frequency in ("Negyedéves", "Éves"):
        options.append(VALUE_GDP)
    options.append(VALUE_SHARE)
    return options


def complete_periods(periods_with_counts, frequency):
    """Keep only periods backed by a full set of sub-periods.

    periods_with_counts: iterable of (period, n_subperiods_present).
    Monthly periods are complete by construction; quarterly needs the
    quarter present (services) or 3 months (goods rollup, count=months);
    annual needs 4 quarters or 12 months. Callers pass the right counts;
    a count of None means 'native frequency, treat as complete'.
    """
    expected = {"Havi": 1, "Negyedéves": 3, "Éves": 12}[frequency]
    return [
        period for period, count in periods_with_counts
        if count is None or count >= expected
    ]


def latest_common_period(periods_a, periods_b):
    """Latest period present in both series (combined headline rule)."""
    common = set(periods_a) & set(periods_b)
    return max(common) if common else None


def crosses_seam(period, frequency):
    """True when a YoY comparison straddles a KN table seam."""
    previous = previous_year_period(period, frequency)
    return any(previous < month_to_period(seam, frequency) <= period
               for seam in SEAM_MONTHS)


def deflate_value(value_eur, index_t, index_base, fx_t=None, fx_base=None):
    """FX-adjusted constant price at base-period prices.

    V_const = V * (E_t/E_base) / (P_t/P_base), where P is the HUF-based
    price index level and E the MNB period-average EUR/HUF rate. With no
    FX series the plain index ratio is used. Base = common base
    quarter, so at the base period V_const == V (services exactly;
    goods at the base-quarter average level/FX).
    """
    if value_eur is None or index_t in (None, 0) or index_base in (None, 0):
        return float("nan")
    result = value_eur / (index_t / index_base)
    if fx_t and fx_base:
        result *= fx_t / fx_base
    return result


def provisional_periods(trade_periods, index_periods):
    """Trade periods beyond the latest index period (carry-last rule)."""
    if not index_periods:
        return list(trade_periods)
    latest_index = max(index_periods)
    return [p for p in trade_periods if p > latest_index]


def provisional_warning_hu(domain, period, frequency, carried_period,
                           carried_frequency=None):
    """Plain-Hungarian note for a carried-last price index.

    ``period`` is a bucket at the VIEW frequency (e.g. annual
    "2026") while ``carried_period`` is the native index period
    (e.g. monthly "2026-10"); the two must be formatted with their
    own frequencies.  Passing the bucket with the native frequency
    crashed (ValueError/IndexError) whenever the index lagged the
    trade data in a coarser view (audit C4).
    """
    period_text = period_label_long_hu(period, frequency)
    carried_text = period_label_long_hu(
        carried_period, carried_frequency or frequency)
    if domain == "Szolgáltatások":
        return (
            f"A szolgáltatások változatlan árakon számított értéke "
            f"({period_text}) előzetes: az ehhez az időszakhoz tartozó "
            f"árindex még nem jelent meg, ezért az előző időszak "
            f"({carried_text}) árindexével számoltunk. Az érték az "
            "árindex megjelenésekor módosulni fog."
        )
    return (
        f"A termékek változatlan árakon számított értéke ({period_text}) "
        "előzetes: az ehhez az időszakhoz tartozó árindex még nem "
        f"érhető el, ezért az előző időszak ({carried_text}) "
        "árindexével számoltunk. Az érték az árindex megjelenésekor "
        "módosulni fog."
    )


def combined_banner_hu(common_period, goods_latest, frequency, expected_text=None):
    """Plain-Hungarian common-period note for the combined view."""
    common_text = period_label_long_hu(common_period, frequency)
    goods_text = period_label_long_hu(goods_latest, frequency)
    return (
        f"A teljes külkereskedelem mutatói a legutóbbi közös időszakot "
        f"({common_text}) mutatják. A termékforgalom {goods_text} "
        "időszaki adata már elérhető, a szolgáltatásoké még nem; a "
        "frissebb termékadat a Termékek nézetben érhető el."
    )


def gdp_banner_hu(gdp_latest, trade_latest, frequency, expected_text=None):
    """Plain-Hungarian GDP-availability note."""
    gdp_text = period_label_long_hu(gdp_latest, frequency)
    trade_text = period_label_long_hu(trade_latest, frequency)
    return (
        f"GDP-adat {gdp_text} időszakig áll rendelkezésre; a "
        f"{trade_text} időszakra GDP-arány még nem számítható."
    )


def _availability_period_text(period):
    """Canonical period -> Hungarian short label for the sidebar."""
    text = str(period)
    if "-Q" in text:  # 2026-Q3 (check before the monthly shape)
        return period_label_hu(text, "Negyedéves")
    if len(text) == 7 and text[4] == "-":  # 2026-10
        return period_label_hu(text, "Havi")
    if len(text) == 6 and text[4] == "Q":  # 2026Q3 (vintage form)
        return period_label_hu(f"{text[:4]}-Q{text[5]}", "Negyedéves")
    return text  # annual "2026"


def availability_lines(ranges):
    """Sidebar availability block lines from dataset range metadata.

    Ranges are (start, end) canonical periods; the end may be a
    (period, provisional_flag) tuple.  Complete and incomplete
    (still-open) final periods are distinguished, annual GDP and
    the annual overview (from quarterly marginals) vs annual
    breakdown (cross, 2019+) ranges are separate lines, and every
    period is formatted in Hungarian (audit M3 + sidebar minors).
    """
    spec = [
        ("goods_monthly", "Termékek — havi"),
        ("goods_quarterly", "Termékek — negyedéves (teljes)"),
        ("goods_annual", "Termékek — éves (teljes)"),
        ("services_quarterly_category",
         "Szolgáltatások — negyedéves összesen és kategóriák"),
        ("services_quarterly_partner",
         "Szolgáltatások — negyedéves partnerek"),
        ("services_annual_overview",
         "Szolgáltatások — éves összesen és kategóriák"),
        ("services_annual",
         "Szolgáltatások — éves bontás (ország és kategória szerint)"),
        ("combined_quarterly", "Teljes külkereskedelem — negyedéves összesen"),
        ("combined_annual_overview", "Teljes külkereskedelem — éves összesen"),
        ("combined_annual", "Teljes külkereskedelem — éves bontás"),
        ("gdp_quarterly", "GDP %-ában — negyedéves"),
        ("gdp_annual", "GDP %-ában — éves (teljes)"),
        ("constant_goods", "Változatlan árakon — termékek"),
        ("constant_services", "Változatlan árakon — szolgáltatások"),
    ]
    lines = []
    for key, label in spec:
        value = ranges.get(key)
        if not value:
            continue
        start, end = value
        suffix = ""
        if isinstance(end, tuple):  # (period, provisional_flag)
            end, provisional = end
            if provisional:
                suffix = " (előzetes)"
        lines.append((label, f"{_availability_period_text(start)} – "
                             f"{_availability_period_text(end)}{suffix}"))
    return lines


def availability_table_rows(ranges):
    """Structured sidebar availability rows: one dict per line.

    Splits each availability_lines label into adatkör / bontás so the
    sidebar can show a compact table instead of a long footnote.
    """
    rows = []
    for label, value in availability_lines(ranges):
        if " — " in label:
            adatkör, bontás = label.split(" — ", 1)
        else:
            adatkör, bontás = label, ""
        rows.append({"Adatkör": adatkör, "Bontás": bontás,
                     "Elérhető időszak": value})
    return rows
