"""Data preparation helpers for the executive overview page."""

from src.reference import AGGREGATES

_EU_PARTNERS = set(AGGREGATES["Európai Unió"])
_NON_EU_PARTNERS = set(AGGREGATES["EU-n kívüli országok"])
_EU_ZONE_BY_PARTNER = {
    **{partner: "EU-n belüli" for partner in _EU_PARTNERS},
    **{partner: "EU-n kívüli" for partner in _NON_EU_PARTNERS},
}


def prepare_overview_data(df, periodizer, row_mask=None):
    """Keep detailed rows and apply the current EU aggregates to each partner."""
    detailed_rows = df["product"] != "TOTAL"
    if row_mask is not None:
        detailed_rows &= row_mask
    columns = [
        column
        for column in ("month", "partner", "product", "flow", "value_eur")
        if column in df.columns
    ]
    details = df.loc[detailed_rows, columns].copy()
    details["idoszak"] = details["month"].map(periodizer)
    details["eu_zone"] = details["partner"].map(_EU_ZONE_BY_PARTNER)
    if details["eu_zone"].isna().any():
        unknown = sorted(details.loc[details["eu_zone"].isna(), "partner"].unique())
        raise ValueError(f"Partner codes are missing from the EU aggregates: {', '.join(unknown)}")
    return details


def top_n_distribution(values, n=5, other_label="Egyéb", additional_other=0.0):
    """Top-N categories + signed remainder (negatives stay visible).

    Ranking is by value descending with a deterministic label
    tie-break; negative categories are never dropped -- they fall
    into the signed remainder unless they rank in the top N.
    """
    ordered = values.sort_values(ascending=False, kind="stable")
    # Deterministic tie order: value desc, then label asc.
    ordered = ordered.reset_index()
    ordered.columns = ["label", "value"]
    ordered = ordered.sort_values(
        ["value", "label"], ascending=[False, True], kind="stable")
    top = ordered.head(n)
    items = [(str(row.label), float(row.value))
             for row in top.itertuples(index=False)]
    remainder = float(ordered.iloc[n:]["value"].sum()) \
        + float(additional_other)
    if remainder != 0:
        items.append((other_label, remainder))
    return items


# ---------------------------------------------------------------------------
# KSH-migracio: attekintes segedek aggregalt szeletekre (nem teljes keretre).
# ---------------------------------------------------------------------------

from src.reference import PARTNER_ALIASES_GOODS  # noqa: E402


def eu_zone(partner, domain="goods"):
    """EU membership zone for a partner code in either domain's coding."""
    code = PARTNER_ALIASES_GOODS.get(partner, partner)
    return _EU_ZONE_BY_PARTNER.get(code)


def flow_totals(frame, periods):
    """{period: {1: imports, 2: exports, 'balance': exports-imports}}."""
    result = {period: {1: 0.0, 2: 0.0, "balance": 0.0} for period in periods}
    if frame is None or frame.empty:
        return result
    grouped = frame.groupby(["idoszak", "flow"], observed=True)["value_eur"].sum()
    for (period, flow), value in grouped.items():
        if period in result and int(flow) in (1, 2):
            result[period][int(flow)] = float(value)
    for period in result:
        result[period]["balance"] = result[period][2] - result[period][1]
    return result


def ranked_items(frame, period, flow, dimension, limit, name_map=None,
                 denominator=None, remainder_label="Egyéb"):
    """Top-N + remainder items [(label, value, share_pct)].

    Shares use ``denominator`` -- the world total for the flow --
    when given, never the sum of the displayed detail frame (audit
    M8: the label says "a teljes forgalomból", so the denominator
    must be the full flow).  The remainder is then
    denominator - top-N, i.e. it also carries partners/categories
    missing from the detail frame (unlisted countries, residuals,
    confidential goods) as one explicit signed slice.  Negative
    values are kept (in the remainder, or ranked if large);
    ordering is value-descending with a label tie-break so Top-N
    membership is deterministic.
    """
    if frame is None or frame.empty:
        return []
    selected = frame[(frame["idoszak"] == period) & (frame["flow"] == flow)]
    if selected.empty:
        return []
    totals = selected.groupby(dimension, observed=True)["value_eur"].sum()
    frame_total = float(totals.sum())
    if denominator is None:
        denominator = frame_total
    ordered = totals.reset_index()
    ordered.columns = ["label", "value"]
    ordered["display"] = ordered["label"].astype(str).map(
        lambda code: (name_map or {}).get(code, code))
    ordered = ordered.sort_values(
        ["value", "display"], ascending=[False, True], kind="stable")
    items = []
    for row in ordered.head(limit).itertuples(index=False):
        items.append((row.display, float(row.value),
                      float(row.value) / denominator * 100
                      if denominator else 0.0))
    remainder = float(denominator) - sum(value for _l, value, _s in items)
    # Only show a remainder that is real money, not float dust; a
    # negative remainder (detail above world) stays visible/signed.
    if abs(remainder) > max(1.0, abs(float(denominator)) * 1e-9):
        items.append((remainder_label, remainder,
                      remainder / denominator * 100 if denominator else 0.0))
    return items


def ranked_bar_colors(items, base_color, other_label="Egyéb",
                      other_color="#9E9E9E"):
    """Bar colours for ranked items, by identity -- never by substring.

    Only the top-N remainder slice, whose label is exactly
    ``other_label``, is grey.  Real categories whose name merely
    contains "Egyéb" (services "Egyéb üzleti szolgáltatások", goods
    KN2 99 "Egyéb termékek") are ordinary categories and keep the
    base/domain colour; an explicit colour in item[3] (the pooled
    Együtt domain colour) always wins.
    """
    colors = []
    for item in items:
        if len(item) > 3 and item[3]:
            colors.append(item[3])
        elif str(item[0]) in ((other_label,) if isinstance(
                other_label, str) else tuple(other_label)):
            colors.append(other_color)
        else:
            colors.append(base_color)
    return colors


def kpi_summary(current_totals, previous_totals):
    """KPI values + YoY deltas from flow_totals-style dicts for one period.

    ``previous_totals=None`` means no comparable previous period
    exists (first period, or the annual cross has no previous
    year): every delta is then None and renders as "—", never as
    the current value itself via a zero sentinel (audit C5).
    """
    def delta(value, previous):
        if previous is None or not previous:
            return None
        return (value - previous) / abs(previous) * 100

    if previous_totals is None:
        return {
            "kivitel": current_totals[2],
            "behozatal": current_totals[1],
            "egyenleg": current_totals["balance"],
            "kivitel_elozo": None,
            "behozatal_elozo": None,
            "egyenleg_elozo": None,
            "kivitel_delta": None,
            "behozatal_delta": None,
            "egyenleg_valtozas": None,
        }
    return {
        "kivitel": current_totals[2],
        "behozatal": current_totals[1],
        "egyenleg": current_totals["balance"],
        "kivitel_elozo": previous_totals[2],
        "behozatal_elozo": previous_totals[1],
        "egyenleg_elozo": previous_totals["balance"],
        "kivitel_delta": delta(current_totals[2], previous_totals[2]),
        "behozatal_delta": delta(current_totals[1], previous_totals[1]),
        "egyenleg_valtozas": current_totals["balance"] - previous_totals["balance"],
    }
