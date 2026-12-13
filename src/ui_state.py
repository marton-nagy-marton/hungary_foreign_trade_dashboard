"""Pure widget-state reconciliation helpers for the dashboard.

Everything here is free of Streamlit so the state transitions the UI
depends on (categorisation-level changes, aggregation changes, GDP
availability, domain switches) can be unit-tested directly.  ``app.py``
only reads/writes ``st.session_state`` and calls these helpers.

Periods use the canonical forms from ``src.analysis``: monthly
``"2026-10"``, quarterly ``"2026-Q3"``, annual ``"2026"``.
"""

from src.analysis import VALUE_CURRENT, VALUE_GDP
from src.product_taxonomy import remap_product_categories
from src.service_taxonomy import normalize_service_selection

# The level selector drives the goods taxonomy only (its detailed
# level is "Részletes (KN2)" internally); services always use their
# 13 detailed categories, so there is no service level to select.
GOODS_LEVELS = ("Áttekintő szint", "Részletes szint")
_GOODS_LEVEL_ALIASES = {
    "Részletes (KN2)": "Részletes szint",
    "Részletes (HS2)": "Részletes szint",
}


def normalize_goods_level(level):
    """Map any stored level name to the goods level selector's labels."""
    return _GOODS_LEVEL_ALIASES.get(level, level)


def goods_level_for(goods_level):
    """Internal goods-taxonomy level name for a selector level."""
    goods_level = normalize_goods_level(goods_level)
    return "Részletes (KN2)" if goods_level == "Részletes szint" \
        else "Áttekintő szint"


def remap_goods_selection(selected, old_goods_level, new_goods_level):
    """Remap a goods category selection (list or single label)."""
    single = isinstance(selected, str)
    mapped = remap_product_categories(
        selected, goods_level_for(old_goods_level),
        goods_level_for(new_goods_level))
    if single:
        return mapped[0] if mapped else selected
    return mapped


def remap_service_selection(selected, old_goods_level=None,
                            new_goods_level=None):
    """Remap a service category selection onto the detailed categories.

    Services have no level of their own, so a level change leaves a
    detailed selection untouched; the only remapping ever needed is
    expanding a stored legacy overview-level label (from before the
    service overview level was removed) to the detailed categories
    it covered.  The level arguments are accepted for call-site
    symmetry with remap_goods_selection and ignored.
    """
    return normalize_service_selection(selected)


# ---------------------------------------------------------------------------
# Pooled (Együtt) category labels: "Termék: …" / "Szolgáltatás: …" so the
# two domains' categories can share one selector without collisions.
# ---------------------------------------------------------------------------

GOODS_PREFIX = "Termék: "
SERVICES_PREFIX = "Szolgáltatás: "


def pooled_category_options(goods_categories, service_categories):
    return ([GOODS_PREFIX + name for name in goods_categories]
            + [SERVICES_PREFIX + name for name in service_categories])


def parse_pooled_category(label):
    """('Termékek'|'Szolgáltatások'|None, plain label)."""
    if isinstance(label, str) and label.startswith(GOODS_PREFIX):
        return "Termékek", label[len(GOODS_PREFIX):]
    if isinstance(label, str) and label.startswith(SERVICES_PREFIX):
        return "Szolgáltatások", label[len(SERVICES_PREFIX):]
    return None, label


def pooled_category_label(domain, label):
    if domain == "Termékek":
        return GOODS_PREFIX + label
    if domain == "Szolgáltatások":
        return SERVICES_PREFIX + label
    return label


def convert_category_for_domain(label, from_domain, to_domain,
                                goods_categories, service_categories):
    """Carry a comparison-category selection across a domain switch.

    Single-domain labels gain the pooled prefix in Együtt view; pooled
    labels lose it when returning to their own domain.  A label that
    does not exist in the target domain returns None (caller defaults).
    A stored legacy service overview label is first remapped onto the
    detailed categories (a single pick takes its first constituent).
    """
    if label is None:
        return None
    origin, plain = parse_pooled_category(label)
    effective_origin = origin or from_domain
    if effective_origin == "Szolgáltatások":
        plain = normalize_service_selection(plain)
    if to_domain == "Együtt":
        if from_domain in ("Termékek", "Szolgáltatások"):
            options = goods_categories if from_domain == "Termékek" \
                else service_categories
            if plain in options:
                return pooled_category_label(from_domain, plain)
            return None
        pooled = pooled_category_label(effective_origin, plain) \
            if effective_origin in ("Termékek", "Szolgáltatások") else label
        return pooled if pooled in pooled_category_options(
            goods_categories, service_categories) else None
    # Target is a single domain.
    options = goods_categories if to_domain == "Termékek" \
        else service_categories
    if origin is not None and origin != to_domain:
        return None
    return plain if plain in options else None


def remap_pooled_selection(selected, old_goods_level, new_goods_level):
    """Remap a pooled label (or list) across a goods-level change."""
    single = isinstance(selected, str)
    labels = [selected] if single else list(selected or [])
    mapped = []
    for label in labels:
        origin, plain = parse_pooled_category(label)
        if origin == "Termékek":
            new = remap_goods_selection(
                plain, old_goods_level, new_goods_level)
            mapped.append(pooled_category_label(origin, new))
        elif origin == "Szolgáltatások":
            new = remap_service_selection(
                plain, old_goods_level, new_goods_level)
            mapped.append(pooled_category_label(origin, new))
        else:
            mapped.append(label)
    return mapped[0] if single and mapped else mapped


# ---------------------------------------------------------------------------
# GDP availability vs. the selected period range.
# ---------------------------------------------------------------------------

def gdp_missing_periods(periods, frequency, gdp_quarterly, gdp_annual):
    """Selected periods with no GDP figure (monthly: all of them)."""
    if frequency == "Negyedéves":
        available = set(gdp_quarterly or ())
    elif frequency == "Éves":
        available = set(gdp_annual or ())
    else:
        return list(periods)
    return [period for period in periods if period not in available]


def value_type_options(base_options, periods, frequency,
                       gdp_quarterly, gdp_annual):
    """Drop GDP % when any selected period lacks GDP data."""
    if gdp_missing_periods(periods, frequency, gdp_quarterly, gdp_annual):
        return [option for option in base_options if option != VALUE_GDP]
    return list(base_options)


def reconcile_value_type(selected, options):
    """(value, switched): fall back to current prices if not selectable."""
    if selected in options:
        return selected, False
    fallback = VALUE_CURRENT if VALUE_CURRENT in options else options[0]
    return fallback, selected is not None


# ---------------------------------------------------------------------------
# Period-range reconciliation across aggregation / domain / page changes.
#
# Conversion rules when the time aggregation (frequency) changes
# (Márton, 2026-12-13):
#
# * Going finer (Éves -> Negyedéves, Éves -> Havi,
#   Negyedéves -> Havi): the start expands to the first sub-period
#   of the selected start period (annual start -> Q1 / January of
#   that year; quarterly start -> the quarter's first month), and
#   the end becomes the latest available period at the finer
#   frequency (the last option offered for the current domain/page).
# * Going coarser (Havi -> Negyedéves, Havi -> Éves,
#   Negyedéves -> Éves): both start and end become the containing
#   period (the quarter/year containing the selected month, the
#   year containing the selected quarter), then clamp to the
#   available options (e.g. services/Együtt annual ends at the last
#   annual-cross year even when the quarterly end was in a later
#   year).
# * Same frequency (domain/page change only): the range is clamped
#   to the newly offered options.
# ---------------------------------------------------------------------------

_FREQUENCY_RANK = {"Éves": 0, "Negyedéves": 1, "Havi": 2}


def _first_subperiod(period, from_frequency, to_frequency):
    """First finer sub-period of ``period`` (range-start expansion)."""
    year = period[:4]
    if from_frequency == "Éves":
        return f"{year}-Q1" if to_frequency == "Negyedéves" \
            else f"{year}-01"
    # Negyedéves -> Havi: the quarter's first month.
    return f"{year}-{(int(period[-1]) - 1) * 3 + 1:02d}"


def _last_subperiod(period, from_frequency, to_frequency):
    """Last finer sub-period of ``period`` (fallback without options)."""
    year = period[:4]
    if from_frequency == "Éves":
        return f"{year}-Q4" if to_frequency == "Negyedéves" \
            else f"{year}-12"
    return f"{year}-{int(period[-1]) * 3:02d}"


def _containing_period(period, from_frequency, to_frequency):
    """Coarser period containing ``period``."""
    year = period[:4]
    if to_frequency == "Éves":
        return year
    # Havi -> Negyedéves.
    return f"{year}-Q{(int(period[5:7]) - 1) // 3 + 1}"


def convert_period(period, from_frequency, to_frequency, *,
                   is_end=False, options=None):
    """Convert one range endpoint across an aggregation change.

    Start endpoints going finer expand to the first sub-period of
    the selected period; end endpoints going finer become the
    latest available period (``options[-1]``; without options, the
    last sub-period of the selected end period).  Going coarser,
    both endpoints become the containing period.  See the rules
    above.
    """
    if period is None or from_frequency == to_frequency:
        return period
    if _FREQUENCY_RANK[to_frequency] > _FREQUENCY_RANK[from_frequency]:
        if is_end:
            return options[-1] if options else _last_subperiod(
                period, from_frequency, to_frequency)
        return _first_subperiod(period, from_frequency, to_frequency)
    return _containing_period(period, from_frequency, to_frequency)


def clamp_period(period, options, prefer="floor"):
    """Available option at or before ``period``, bounded by the options.

    Canonical period strings sort chronologically within a frequency,
    so plain string comparison is chronological.  ``prefer="after"``
    instead takes the first option at or after the period (used for a
    range start that fell before the available window).
    """
    if not options:
        return None
    if period in options:
        return period
    if period is None:
        return options[-1]
    if period < options[0]:
        return options[0]
    if period > options[-1]:
        return options[-1]
    before = [option for option in options if option < period]
    after = [option for option in options if option > period]
    if prefer == "after" and after:
        return after[0]
    return before[-1] if before else options[0]


def reconcile_period_range(start, end, options, from_frequency=None,
                           to_frequency=None):
    """Adjust a (start, end) range to a new frequency / option set.

    Aggregation changes follow the conversion rules above (finer:
    start expands to the first sub-period, end becomes the latest
    available period; coarser: containing period at both ends).
    Returns (start, end) with start <= end, both in ``options``;
    (None, None) when there are no options.
    """
    if not options:
        return None, None
    if from_frequency and to_frequency and from_frequency != to_frequency:
        start = convert_period(start, from_frequency, to_frequency,
                               options=options)
        end = convert_period(end, from_frequency, to_frequency,
                             is_end=True, options=options)
    start = clamp_period(start, options, prefer="after") \
        if start is not None and start < options[0] else \
        clamp_period(start, options)
    end = clamp_period(end, options)
    if start is None:
        start = options[0]
    if end is None:
        end = options[-1]
    if start > end:
        # Keep the (newer) start the user just picked and pull the
        # end up to it, rather than silently moving the start back.
        end = start
    return start, end


def reconcile_selection(selected, options, default):
    """Filter a stored multi-selection to the current options."""
    if not isinstance(selected, (list, tuple)):
        return list(default)
    kept = [item for item in selected if item in options]
    if selected and not kept:
        return list(default)
    return kept


def reconcile_single(selected, options, default):
    """Keep a stored single selection if still offered, else default."""
    return selected if selected in options else default


def ensure_distinct_pair(first, second, options):
    """(first, second) guaranteed distinct when options allow it.

    Used after a domain/level conversion that can collapse the two
    comparison picks onto the same item (audit: comparison A=B):
    the second pick moves to the first option that differs from
    the first (preferring a later option), never silently stops
    the page with an empty warnings block.
    """
    options = list(options)
    if first not in options:
        first = options[0] if options else first
    if second != first and second in options:
        return first, second
    for candidate in options:
        if candidate != first:
            return first, candidate
    return first, second


def selection_reset_to_default(stored, options, default):
    """True when a stored multi-selection had to reset to default.

    That is a silent widening/narrowing the user should be told
    about (audit minor): stored items exist but none is offered
    any more, so reconcile_selection falls back to the default.
    """
    if not isinstance(stored, (list, tuple)) or not stored:
        return False
    return not any(item in options for item in stored)
