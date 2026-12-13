# -*- coding: utf-8 -*-
"""MNB official daily middle rate (EUR/HUF) client + period averages.

MNB's machine interface is SOAP-only (plan §3.5): POST to
http://www.mnb.hu/arfolyamok.asmx (plain HTTP; HTTPS 404s), no auth.
``GetExchangeRates(startDate, endDate, "EUR")`` returns escaped XML with
decimal commas, fixing days only, descending order. Implemented with
the standard library only, so the update script's probe path and the
GDP fetcher share it without heavy imports.

Averaging convention: a period rate is the simple mean of daily fixings
dated inside the period (fixing days only). Quarter/year averages are
computed from the daily series directly, never from monthly averages.
"""

from __future__ import annotations

import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta

ENDPOINT = "http://www.mnb.hu/arfolyamok.asmx"
SOAP_ACTION = '"http://www.mnb.hu/webservices/GetExchangeRates"'
_NS = {"mnb": "http://www.mnb.hu/webservices/"}

_ENVELOPE = """<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
 xmlns:xsd="http://www.w3.org/2001/XMLSchema"
 xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
<soap:Body><GetExchangeRates xmlns="http://www.mnb.hu/webservices/">
<startDate>{start}</startDate><endDate>{end}</endDate>
<currencyNames>EUR</currencyNames>
</GetExchangeRates></soap:Body></soap:Envelope>"""


class MNBError(RuntimeError):
    """MNB SOAP call failed or returned unusable data."""


def parse_exchange_rates_xml(payload):
    """Parse a GetExchangeRates SOAP response -> [(date, eur_huf), ...].

    Ascending by date. Raises MNBError on a SOAP fault, malformed XML,
    or an empty result (an empty result is never a success: it means
    the date range was wrong).
    """
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise MNBError(f"MNB response is not XML: {exc}") from exc
    fault = root.find(".//{http://schemas.xmlsoap.org/soap/envelope/}Fault")
    if fault is not None:
        text = "".join(fault.itertext()).strip()
        raise MNBError(f"MNB SOAP fault: {text[:300]}")
    result = root.find(".//mnb:GetExchangeRatesResult", _NS)
    if result is None or not (result.text or "").strip():
        raise MNBError("MNB response has no GetExchangeRatesResult")
    try:
        inner = ET.fromstring(result.text)
    except ET.ParseError as exc:
        raise MNBError(f"MNB inner XML malformed: {exc}") from exc
    rows = []
    for day in inner.findall("Day"):
        rate_el = day.find("Rate[@curr='EUR']")
        if rate_el is None or not (rate_el.text or "").strip():
            continue
        unit = float(rate_el.get("unit", "1"))
        value = float(rate_el.text.strip().replace(",", ".")) / unit
        rows.append((date.fromisoformat(day.get("date")), value))
    if not rows:
        raise MNBError("MNB returned no EUR fixings for the range")
    rows.sort()
    for day, value in rows:
        if not (100.0 < value < 1000.0):
            raise MNBError(f"Implausible EUR/HUF fixing {value} on {day}")
    return rows


def fetch_exchange_rates(start, end, *, timeout=30, opener=None):
    """Daily EUR/HUF fixings between start and end (inclusive dates)."""
    if end < start:
        raise MNBError(f"end {end} before start {start}")
    body = _ENVELOPE.format(start=start.isoformat(),
                            end=end.isoformat()).encode("utf-8")
    request = urllib.request.Request(
        ENDPOINT, data=body, method="POST",
        headers={"Content-Type": "text/xml; charset=utf-8",
                 "SOAPAction": SOAP_ACTION,
                 "User-Agent": "hun-trade-dashboard/1.0 (MNB rate fetch)"})
    open_fn = opener.open if opener is not None else urllib.request.urlopen
    try:
        with open_fn(request, timeout=timeout) as response:
            payload = response.read()
    except Exception as exc:  # transport: caller classifies/retries
        raise MNBError(f"MNB request failed: {type(exc).__name__}: {exc}") from exc
    return parse_exchange_rates_xml(payload)


def fetch_exchange_rates_chunked(start, end, *, timeout=30, sleep=0.0,
                                 retries=2):
    """Yearly chunks with retry/backoff (backfill + full re-pull)."""
    import time

    rows = []
    chunk_start = start
    while chunk_start <= end:
        chunk_end = min(date(chunk_start.year, 12, 31), end)
        last_exc = None
        for attempt in range(retries + 1):
            try:
                rows.extend(fetch_exchange_rates(
                    chunk_start, chunk_end, timeout=timeout))
                last_exc = None
                break
            except MNBError as exc:
                last_exc = exc
                if attempt < retries:
                    time.sleep(5 * (attempt + 1))
        if last_exc is not None:
            raise last_exc
        chunk_start = chunk_end + timedelta(days=1)
        if sleep and chunk_start <= end:
            time.sleep(sleep)
    # De-duplicate defensively (chunk boundaries cannot overlap, but a
    # re-pull merge upstream relies on uniqueness).
    by_day = dict(rows)
    return sorted(by_day.items())


def period_averages(rows):
    """{(freq, period_str): mean rate} from [(date, rate), ...].

    Keys: ("M", "2026-10"), ("Q", "2026Q3"), ("Y", "2026"). Computed
    from daily fixings directly for every frequency.
    """
    buckets = {}
    for day, value in rows:
        keys = (("M", f"{day.year:04d}-{day.month:02d}"),
                ("Q", f"{day.year:04d}Q{(day.month - 1) // 3 + 1}"),
                ("Y", f"{day.year:04d}"))
        for key in keys:
            buckets.setdefault(key, []).append(value)
    return {key: sum(values) / len(values)
            for key, values in buckets.items()}


def business_day_gaps(rows):
    """Weekdays with no fixing, excluding plausible HU holidays.

    Returns the list of missing weekdays; callers assert it stays
    small (Hungarian public holidays explain ~10/year). A long run of
    missing weekdays indicates a truncated fetch, not holidays.
    """
    if not rows:
        return []
    have = {day for day, _ in rows}
    gaps = []
    day = min(have)
    last = max(have)
    while day <= last:
        if day.weekday() < 5 and day not in have:
            gaps.append(day)
        day += timedelta(days=1)
    return gaps


def longest_gap_run(rows):
    """Longest run of consecutive calendar days without a fixing."""
    if len(rows) < 2:
        return 0
    days = sorted(day for day, _ in rows)
    return max((b - a).days for a, b in zip(days, days[1:]))
