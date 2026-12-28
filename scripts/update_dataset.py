# -*- coding: utf-8 -*-
"""Per-dataset update entry point (CLI contract: workflow header).

Probe (stdlib only, bare python3, no installs):
    python3 scripts/update_dataset.py --dataset <id> --probe
  Reads only data/vintage/<id>.json, makes one tiny Statinfo query
  (one MNB SOAP call for mnb_eur_huf; one STADAT HTML GET for
  gdp_quarterly) for the candidate next period, prints one
  JSON object on the last stdout line:
  {"dataset","action":"skip|update","reason","latest_period",
   "expected_period","changed"}; exit 0 = answer, non-zero = probe
  error (the gate then schedules an update leg anyway).
  Note: one logical Statinfo query is a 5-request .ssq flow
  (cube page -> viewer -> upload -> print); there is no cheaper
  latest-period endpoint. Self-imposed timeout 55 s.

Update (after uv sync; kshstatinfo from PyPI):
    uv run --no-sync python scripts/update_dataset.py \
        --dataset <id> --update --mode incremental|revision|full \
        --summary-file <path>
  Validates before writing; writes only the dataset's own parquet +
  vintage record, atomically; on failure exits non-zero and leaves
  existing files untouched. Summary JSON:
  {"dataset","changed","latest_period","rows","mode","reason",
   "warnings":[...]}.

allow_unknown=True policy: every kshstatinfo call in the update path
passes allow_unknown=True -- the dashboard updates faster than the
package's bundled taxonomy, so new cube/member codes must not
hard-fail updates. Unknown members are kept, logged to stderr, and
surfaced in the vintage record (unknown_members) + summary warnings.
"""

from __future__ import annotations

import argparse
import calendar
import csv
import html.parser
import http.cookiejar
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import uuid
from datetime import date, datetime, timedelta

DATASET_IDS = ["goods_monthly", "services_quarterly",
               "services_annual_cross", "price_goods_ke",
               "price_services_sg", "gdp_quarterly", "mnb_eur_huf"]
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATINFO_BASE = "https://statinfo.ksh.hu/Statinfo"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; KSHStatinfoScraper-py/0.1)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "hu-HU,hu;q=0.9,en;q=0.5",
}

# dataset -> (cube, row levels, column levels template with {period})
PROBE_SPECS = {
    "goods_monthly": ("KA0130", [["K27A004_TOTAL"], ["K921A01_TOTAL"]],
                      [["{period}"], ["K70_2"], ["KAAC115"]]),
    "services_quarterly": ("KDA12", [["K98_200"]],
                           [["{period}"], ["K70_2"], ["KDBA313"]]),
    "services_annual_cross": ("KDA32_W", [["K271_W1"], ["K98_200"]],
                              [["{period}"], ["K70_2"], ["KDBA313"]]),
    "price_goods_ke": ("KE1013", [["K439_9="], ["K133_0000"]],
                       [["{period}"], ["KAAD332"]]),
    "price_services_sg": ("SG1A03", [["Y581SC_TOTAL"]],
                          [["{period}"], ["SGAA112"]]),
}
DATASET_FREQ = {"goods_monthly": "M", "services_quarterly": "Q",
                "services_annual_cross": "Y", "price_goods_ke": "M",
                "price_services_sg": "Q", "gdp_quarterly": "Q",
                "mnb_eur_huf": "D"}


def log(message):
    print(f"[update] {message}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# Period helpers (stdlib duplicates of src/datasets.py for the probe path)
# ---------------------------------------------------------------------------

def next_period(freq, period):
    if freq == "M":
        year, month = map(int, period.split("-"))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        return f"{year:04d}-{month:02d}"
    if freq == "Q":
        year, quarter = int(period[:4]), int(period[5])
        year, quarter = (year + 1, 1) if quarter == 4 else (year, quarter + 1)
        return f"{year:04d}Q{quarter}"
    if freq == "Y":
        return f"{int(period) + 1:04d}"
    raise ValueError(freq)


def period_member(freq, period):
    """Display period -> Statinfo member code."""
    if freq == "Q":
        return f"{period[:4]}-N{period[5]}"
    return period  # YYYY-MM and YYYY are already member codes


def coverage_start_str(freq, first):
    """Stored period-column minimum -> coverage-start display string.

    `first` is an int period code for M/Q/Y but a datetime.date for
    the daily MNB dataset, so branches must be evaluated lazily --
    a dict-literal dispatch evaluates int(first) for every freq and
    crashes on dates (mnb_eur_huf update failure, 2026-12-14).
    """
    if freq == "M":
        return f"{int(first) // 100:04d}-{int(first) % 100:02d}"
    if freq == "Q":
        return f"{int(first) // 10:04d}Q{int(first) % 10}"
    if freq == "Y":
        return f"{int(first):04d}"
    if freq == "D":
        return str(first)[:10]
    raise ValueError(freq)


def read_vintage(dataset_id):
    path = os.path.join(REPO_ROOT, "data", "vintage", f"{dataset_id}.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


# ---------------------------------------------------------------------------
# Stdlib Statinfo .ssq probe
# ---------------------------------------------------------------------------

class ProbeError(RuntimeError):
    pass


class _FormParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.forms = []
        self._form = None
        self._select = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self._form = {"action": attrs.get("action", ""),
                          "method": attrs.get("method", "get").lower(),
                          "inputs": [], "selects": []}
            self.forms.append(self._form)
        elif self._form is not None and tag == "input":
            self._form["inputs"].append(attrs)
        elif self._form is not None and tag == "select":
            self._select = {"name": attrs.get("name"), "options": []}
            self._form["selects"].append(self._select)
        elif self._select is not None and tag == "option":
            self._select["options"].append(attrs)

    def handle_endtag(self, tag):
        if tag == "form":
            self._form = None
        elif tag == "select":
            self._select = None


def _parse_forms(body):
    parser = _FormParser()
    parser.feed(body.decode("utf-8", errors="replace"))
    return parser.forms


def _form_data(form, submit_name):
    data = {}
    for inp in form["inputs"]:
        name = inp.get("name")
        if not name:
            continue
        kind = (inp.get("type") or "text").lower()
        if kind in ("submit", "button", "image", "file"):
            if name == submit_name:
                data[name] = inp.get("value", "")
            continue
        if kind in ("checkbox", "radio") and "checked" not in inp:
            continue
        data[name] = inp.get("value", "")
    for select in form["selects"]:
        if select["name"] and select["options"]:
            chosen = next((o for o in select["options"]
                           if "selected" in o), select["options"][0])
            data[select["name"]] = chosen.get("value", "")
    return data


def _axis_mdx(levels):
    bracketed = [[f"[{code}]" for code in level] for level in levels]
    if len(bracketed) == 1:
        return "{" + ", ".join(bracketed[0]) + "}"
    if len(bracketed) == 2:
        return (f"CrossJoin({{{', '.join(bracketed[0])}}}, "
                f"{{{', '.join(bracketed[1])}}})")
    prefix = ", ".join(f"CrossJoin({{{', '.join(level)}}}"
                       for level in bracketed[:-2])
    return (f"{prefix}, CrossJoin({{{', '.join(bracketed[-2])}}}, "
            f"{{{', '.join(bracketed[-1])}}})" + ")" * (len(bracketed) - 2))


def _build_ssq(cube, rows, columns):
    return ("## Statinfo Saved Query ##\n"
            f"Cube: {cube}\n"
            f"MDX: SELECT {_axis_mdx(columns)} ON COLUMNS, "
            f"{_axis_mdx(rows)} ON ROWS \n"
            f"Date: {datetime.now().strftime('%Y.%m.%d. %H:%M')}\n"
            "Language: hu\nCustomItemOrder: 0;;0\n\n")


class _StdlibSession:
    def __init__(self, deadline):
        self.deadline = deadline
        jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar))
        self.opener.addheaders = list(HEADERS.items())

    def request(self, method, url, data=None, headers=None):
        timeout = self.deadline - time.time()
        if timeout <= 0:
            raise ProbeError("probe timeout budget exhausted")
        request = urllib.request.Request(url, data=data, method=method,
                                         headers=headers or {})
        try:
            with self.opener.open(request, timeout=min(timeout, 25)) as resp:
                return resp.geturl(), resp.read()
        except Exception as exc:
            raise ProbeError(
                f"{method} {url} failed: {type(exc).__name__}: {exc}"
            ) from exc


def _page_context(page_url, body):
    """One-line description of an unexpected page, for probe errors.

    A bare "form not found" cannot distinguish a Statinfo outage or
    maintenance page from a genuine structure change (2026-12-28:
    all five Monday probes failed that way and the logs carried no
    page context at all).  Final URL + size + title/text snippet
    makes the next failure diagnosable from the issue alone.
    """
    text = body.decode("utf-8", errors="replace")
    title = re.search(r"<title[^>]*>(.*?)</title>", text,
                      flags=re.I | re.S)
    stripped = re.sub(r"<[^>]+>", " ", text)
    stripped = " ".join(stripped.split())[:160]
    label = " ".join(title.group(1).split()) if title else stripped
    return f"url={page_url} bytes={len(body)} page={label!r}"


def _submit_form(session, page_url, body, submit_name):
    for form in _parse_forms(body):
        if any(inp.get("name") == submit_name for inp in form["inputs"]):
            action = urllib.parse.urljoin(page_url, form["action"] or page_url)
            data = urllib.parse.urlencode(
                _form_data(form, submit_name)).encode()
            return session.request("POST", action, data=data, headers={
                "Content-Type": "application/x-www-form-urlencoded"})
    raise ProbeError(f"form with submit {submit_name} not found "
                     f"({_page_context(page_url, body)})")


def _multipart(fields, file_field, filename, payload):
    boundary = f"----probe{uuid.uuid4().hex}"
    parts = []
    for name, value in fields.items():
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                     f'name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                 f'name="{file_field}"; filename="{filename}"\r\n'
                 "Content-Type: application/octet-stream\r\n\r\n".encode()
                 + payload + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def statinfo_probe_value(cube, rows, columns, deadline,
                         expected_period=None, freq=None):
    """Tiny .ssq query; returns float value, or None if period absent.

    A not-yet-published member makes Statinfo answer with the
    "cube structure changed" error page -- that specific message is
    the not-yet signal. Other errors raise ProbeError.
    """
    session = _StdlibSession(deadline)
    url, body = session.request(
        "GET", f"{STATINFO_BASE}/QueryServlet?ha={cube}")
    text = body.decode("utf-8", errors="replace")
    if "nincs engedélyezve" in text or "adatbázishoz" in text:
        raise ProbeError(f"{cube} detail page is an error page "
                         f"({_page_context(url, body)})")
    _submit_form(session, url, body, "tab.show.button")
    url, body = session.request(
        "POST", f"{STATINFO_BASE}/haViewer.jsp",
        data=urllib.parse.urlencode(
            {"toolbar01.loadButton.x": "30",
             "toolbar01.loadButton.y": "30"}).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    upload = None
    for form in _parse_forms(body):
        file_inputs = [inp for inp in form["inputs"]
                       if inp.get("type") == "file"
                       and inp.get("name") == "loadQueryName"]
        submits = [inp for inp in form["inputs"]
                   if inp.get("name") == "loadbutton"]
        if file_inputs and submits:
            upload = form
            break
    if upload is None:
        raise ProbeError("upload form not found (session state lost?)")
    action = urllib.parse.urljoin(url, upload["action"] or url)
    payload, content_type = _multipart(
        _form_data(upload, "loadbutton"), "loadQueryName", "query.ssq",
        _build_ssq(cube, rows, columns).encode("utf-8"))
    url, body = session.request("POST", action, data=payload,
                                headers={"Content-Type": content_type})
    text = body.decode("utf-8", errors="replace")
    if "szerkezete megváltozott" in text:
        return None  # candidate member does not exist yet
    if "nincs engedélyezve" in text:
        raise ProbeError(f"{cube} denied")
    error = re.search(r'class="[^"]*errorMessage[^"]*"[^>]*>(.*?)<', text,
                      flags=re.S)
    if error:
        raise ProbeError(f"Statinfo error: {error.group(1).strip()[:200]}")
    url, body = session.request(
        "GET", f"{STATINFO_BASE}/Print?cube=01&type=0")
    return _parse_print_value(body, expected_period, freq)


_MONTH_NAMES_HU = ["január", "február", "március", "április", "május",
                   "június", "július", "augusztus", "szeptember",
                   "október", "november", "december"]
_ROMAN = ["I", "II", "III", "IV"]


def _period_label_tokens(freq, period):
    """Label spellings Statinfo Print may use for the period."""
    if not period:
        return []
    if freq == "M":
        year, month = period.split("-")
        return [period, f"{year}.{month}", f"{year}. {int(month)}.",
                f"{year}. {_MONTH_NAMES_HU[int(month) - 1]}",
                _MONTH_NAMES_HU[int(month) - 1]]
    if freq == "Q":
        year, quarter = period[:4], int(period[5])
        return [period, f"{year}-N{quarter}",
                f"{year}. {_ROMAN[quarter - 1]}.",
                f"{_ROMAN[quarter - 1]}. negyedév"]
    return [str(period)]


def _parse_print_value(body, expected_period=None, freq=None):
    """The single data cell of the Print CSV export, or None.

    The probe query selects exactly one period x TOTAL cell, but
    the export also carries header/label rows whose text can contain
    numbers (years, codes) -- taking the first numeric cell in the
    file gave false positives/negatives (audit M9).  Instead:
    collect numeric cells with their row labels; if several, keep
    only those on a row labelled with the expected period or a
    total label; if still ambiguous, raise ProbeError rather than
    guessing.
    """
    for encoding in ("utf-8-sig", "iso-8859-2"):
        try:
            text = body.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = body.decode("utf-8", errors="replace")
    delimiter = ";" if text.count(";") >= text.count(",") else ","
    numeric = []  # (value, row_label_text)
    for row in csv.reader(io.StringIO(text), delimiter=delimiter):
        label = " ".join(cell.strip() for cell in row)
        for cell in row:
            cleaned = cell.strip().replace("\xa0", "").replace(" ", "")
            if re.fullmatch(r"-?\d+([.,]\d+)?", cleaned or ""):
                try:
                    numeric.append(
                        (float(cleaned.replace(",", ".")), label))
                except ValueError:
                    continue
    if not numeric:
        return None
    if len(numeric) == 1:
        return numeric[0][0]
    tokens = _period_label_tokens(freq, expected_period)
    labelled = [(value, label) for value, label in numeric
                if any(token and token in label for token in tokens)
                or "Összesen" in label or "TOTAL" in label]
    # The period token itself (e.g. year 2026) is numeric and sits
    # on the same row; drop values equal to a bare year token.
    labelled = [(value, label) for value, label in labelled
                if not (value == int(value)
                        and 2010 <= value <= 2100
                        and str(int(value)) in tokens)]
    if len(labelled) == 1:
        return labelled[0][0]
    if labelled:
        values = {value for value, _label in labelled}
        if len(values) == 1:
            return labelled[0][0]
    raise ProbeError(
        f"probe Print export ambiguous: {len(numeric)} numeric cells, "
        f"{len(labelled)} on period/total rows; refusing to guess")


def probe(dataset_id):
    vintage = read_vintage(dataset_id)
    latest = (vintage or {}).get("latest_period")
    if not latest:
        return {"dataset": dataset_id, "action": "update",
                "reason": "bootstrap: no vintage record",
                "latest_period": None, "expected_period": None,
                "changed": True}
    freq = DATASET_FREQ[dataset_id]
    if freq == "D":
        return _probe_mnb(dataset_id, latest)
    if dataset_id == "gdp_quarterly":
        return _probe_gdp(dataset_id, latest, vintage)
    expected = (vintage.get("expected_next_period")
                or next_period(freq, latest))
    cube, rows, columns = PROBE_SPECS[dataset_id]
    member = period_member(freq, expected)
    columns = [[member if code == "{period}" else code for code in level]
               for level in columns]
    # Retries: the detail page occasionally returns error.jsp /
    # renders without the tab form (transient session/proxy state;
    # observed for KA0130 while other cubes probed fine).
    # One shared ~50s deadline across retries: previously each
    # attempt got a fresh 55s budget, so worst case (3x55+2x5)
    # far exceeded the workflow gate timeout (audit M9).
    deadline = time.time() + 50
    value = None
    for attempt in range(3):
        try:
            value = statinfo_probe_value(cube, rows, columns, deadline,
                                         expected, freq)
            break
        except ProbeError:
            if attempt == 2 or time.time() >= deadline:
                raise
            time.sleep(min(5, max(0.0, deadline - time.time())))
    if value is not None and value <= 0:
        # A published TOTAL cell of zero/negative means the period
        # shell exists but data has not landed.
        value = None
    if value is None:
        return {"dataset": dataset_id, "action": "skip",
                "reason": f"{expected} not yet in Statinfo ({cube})",
                "latest_period": latest, "expected_period": expected,
                "changed": False}
    return {"dataset": dataset_id, "action": "update",
            "reason": f"{expected} available in {cube} (probe value "
                      f"{value:g})",
            "latest_period": latest, "expected_period": expected,
            "changed": True}


STADAT_GDP_HTML_URL = "https://www.ksh.hu/stadat_files/gdp/hu/gdp0087.html"
_ROMAN_QUARTERS = {"I.": 1, "II.": 2, "III.": 3, "IV.": 4}


class _TableRowParser(html.parser.HTMLParser):
    """Collect table rows as lists of cell texts (stdlib probe)."""

    def __init__(self):
        super().__init__()
        self.rows = []
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            self._row.append("".join(self._cell).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None


def stadat_gdp_latest(body):
    """Latest (period, gdp_million_huf) in STADAT 21.2.1.3 HTML.

    Rows are [year-or-blank, roman quarter, ...values..., GDP total];
    cumulative rows (I–III) and empty future quarters are skipped.
    Raises ProbeError on structure change.
    """
    text = body.decode("iso-8859-2", errors="replace")
    if "21.2.1.3" not in text or "GDP összesen" not in text:
        raise ProbeError("STADAT GDP page structure changed "
                         "(title/GDP header missing)")
    parser = _TableRowParser()
    parser.feed(text)
    year = None
    latest = None
    for row in parser.rows:
        if len(row) < 3:
            continue
        match = re.fullmatch(r"(\d{4})\.?", row[0])
        if match:
            year = int(match.group(1))
        if row[1] not in _ROMAN_QUARTERS or year is None:
            continue
        cleaned = row[-1].replace("\xa0", "").replace(" ", "")
        if not re.fullmatch(r"-?\d+", cleaned or ""):
            continue  # future quarter, not yet published
        period = f"{year:04d}Q{_ROMAN_QUARTERS[row[1]]}"
        if latest is None or period > latest[0]:
            latest = (period, float(cleaned))
    if latest is None:
        raise ProbeError("STADAT GDP page parsed to zero quarters")
    return latest


def _probe_gdp(dataset_id, latest, vintage):
    """STADAT 21.2.1.3 probe: one HTML GET, latest quarter present?"""
    expected = ((vintage or {}).get("expected_next_period")
                or next_period("Q", latest))
    body = None
    for attempt in range(3):
        try:
            request = urllib.request.Request(
                STADAT_GDP_HTML_URL, headers={
                    "User-Agent": "Mozilla/5.0 (compatible; "
                                  "hun_trade_dashboard/1.0)",
                    "Accept-Language": "hu-HU,hu;q=0.9"})
            with urllib.request.urlopen(request, timeout=25) as resp:
                body = resp.read()
            break
        except Exception as exc:
            if attempt == 2:
                raise ProbeError(
                    f"STADAT GDP probe failed: {type(exc).__name__}: "
                    f"{exc}") from exc
            time.sleep(5)
    found_period, value = stadat_gdp_latest(body)
    if found_period >= expected:
        return {"dataset": dataset_id, "action": "update",
                "reason": f"{found_period} available in STADAT "
                          f"21.2.1.3 (GDP {value:g} millió Ft)",
                "latest_period": latest, "expected_period": expected,
                "changed": True}
    return {"dataset": dataset_id, "action": "skip",
            "reason": f"{expected} not yet in STADAT 21.2.1.3 "
                      f"(latest {found_period})",
            "latest_period": latest, "expected_period": expected,
            "changed": False}


def _probe_mnb(dataset_id, latest):
    sys.path.insert(0, REPO_ROOT)
    from src import mnb as mnb_client  # stdlib-only module

    end = date.today()
    rows = mnb_client.fetch_exchange_rates(end - timedelta(days=21), end,
                                           timeout=25)
    newest = rows[-1][0].isoformat()
    # expected_period must be a real date: the workflow's
    # missed-release alert keys off it, and an empty value meant
    # MNB could never alert (audit M9).  Next calendar day is the
    # earliest a new fixing can exist; the workflow applies its
    # own staleness threshold on top.
    expected = (date.fromisoformat(latest)
                + timedelta(days=1)).isoformat()
    if newest > latest:
        return {"dataset": dataset_id, "action": "update",
                "reason": f"new MNB fixing {newest}",
                "latest_period": latest, "expected_period": expected,
                "changed": True}
    return {"dataset": dataset_id, "action": "skip",
            "reason": f"latest MNB fixing still {newest}",
            "latest_period": latest, "expected_period": expected,
            "changed": False}


# ---------------------------------------------------------------------------
# Update path (heavy imports lazy)
# ---------------------------------------------------------------------------

def _frame_fingerprint(frame):
    import hashlib

    import pandas as pd

    hashed = pd.util.hash_pandas_object(frame, index=False)
    digest = hashlib.sha256(hashed.values.tobytes())
    # Dtypes are part of the stored contract; a dtype-only change
    # (e.g. Float64 -> float64) must still rewrite the parquet.
    digest.update(str(list(frame.dtypes)).encode())
    digest.update(str(list(frame.columns)).encode())
    return digest.hexdigest()


def update(dataset_id, mode, *, checkpoint_dir=None, workers=1,
           refresh_inventory=None):
    sys.path.insert(0, REPO_ROOT)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import pandas as pd

    import _fetch as fetch
    import fetchers
    from src import datasets

    cfg = datasets.DATASETS[dataset_id]
    vintage = read_vintage(dataset_id) or {}
    parquet_path = datasets.dataset_path(dataset_id)
    existing = (pd.read_parquet(parquet_path)
                if os.path.isfile(parquet_path) else None)
    checkpoint = (fetch.CheckpointStore(checkpoint_dir, dataset_id)
                  if checkpoint_dir else None)
    warnings = []
    today = date.today()

    # Full mode refreshes member inventory so new members are queried,
    # not just tolerated. Failure falls back to the bundled inventory
    # (flagged), because allow_unknown keeps the update itself viable.
    data_dir = None
    if refresh_inventory is None:
        refresh_inventory = mode == "full" and dataset_id in (
            "goods_monthly", "services_quarterly",
            "services_annual_cross")
    if refresh_inventory:
        import tempfile

        # Goods history tables are static: refresh only KA0130.
        cubes = (["KA0130"] if dataset_id == "goods_monthly"
                 else cfg["source_cubes"])
        try:
            data_dir = fetch.refresh_inventory(
                cubes, tempfile.mkdtemp(prefix="ksh-inventory-"))
        except Exception as exc:
            warnings.append(f"inventory refresh failed, using bundled "
                            f"taxonomy: {exc}")
            log(warnings[-1])

    def discover(cube, rows, template, latest_known, freq):
        """Latest available period >= latest_known (display format)."""
        candidates = []
        period = latest_known
        for _ in range(2):
            period = next_period(freq, period)
            candidates.append(period)
        for candidate in reversed(candidates):
            member = period_member(freq, candidate)
            found = fetchers.discover_latest(
                cube, rows, lambda m, t=template: t(m), [member])
            if found:
                return candidate
        return latest_known

    info = {"validation": {}, "unknown_members": []}
    provisional = []
    latest_period = vintage.get("latest_period")
    coverage_start = vintage.get("coverage_start")

    if dataset_id == "goods_monthly":
        known_latest = latest_period or "2026-10"
        latest_period = discover(
            "KA0130", [["K27A004_TOTAL"], ["K921A01_TOTAL"]],
            lambda m: [[m, "2026-10"], ["K70_2"], ["KAAC115"]],
            known_latest, "M")
        latest_month = datasets.parse_month_str(latest_period)
        if mode == "full":
            months = list(datasets.iter_months(202201, latest_month))
        elif mode == "revision" and today.month == 8:
            months = list(datasets.iter_months(
                (today.year - 1) * 100 + 1, (today.year - 1) * 100 + 12))
            months += list(datasets.iter_months(
                datasets.add_months(latest_month, -5), latest_month))
        elif mode == "revision" and today.month == 10:
            months = list(datasets.iter_months(today.year * 100 + 1,
                                               today.year * 100 + 6))
            months += list(datasets.iter_months(
                datasets.add_months(latest_month, -5), latest_month))
        elif mode == "revision":
            months = list(datasets.iter_months(
                datasets.add_months(latest_month, -11), latest_month))
        else:
            months = list(datasets.iter_months(
                datasets.add_months(latest_month, -5), latest_month))
        months = sorted(set(months))
        fresh, info = fetchers.fetch_goods(
            months, checkpoint=checkpoint, workers=workers,
            data_dir=data_dir)
        if existing is None:
            # Bootstrap: chain the historical KN tables KA0110
            # (2010-2014) + KA0120 (2015-2021) under KA0130. The
            # historical tables are static, so later full/revision/
            # incremental runs re-pull only KA0130 months and keep
            # the chained history from the existing frame (a monthly
            # full re-chain would cost ~200 extra chunks for data
            # that cannot change).
            history, history_info = fetchers.fetch_goods_history(
                checkpoint=checkpoint, workers=workers,
                data_dir=data_dir)
            info["validation"]["kn_chain"] = history_info["validation"]
            info["unknown_members"] = fetchers._dedupe_unknowns(
                info["unknown_members"]
                + history_info["unknown_members"])
            frame = fetchers.merge_overwrite(history, fresh, dataset_id)
        else:
            frame = fetchers.merge_overwrite(existing, fresh, dataset_id)
        coverage_start = "2010-01"
        expected = list(datasets.iter_months(201001, latest_month))
        facts = datasets.validate_frame(dataset_id, frame,
                                        expected_periods=expected)
    elif dataset_id == "services_quarterly":
        known_latest = latest_period or "2026Q3"
        latest_period = discover(
            "KDA12", [["K98_200"]],
            lambda m: [[m, "2026-N3"], ["K70_2"], ["KDBA313"]],
            known_latest, "Q")
        latest_q = datasets.parse_quarter_str(latest_period)
        span = {"full": None, "revision": 8, "incremental": 4}[mode]
        start_q = datasets.DATA_FLOOR_QUARTER if span is None else datasets.add_quarters(
            latest_q, -(span - 1))
        quarters = list(datasets.iter_quarters(start_q, latest_q))
        fresh, info = fetchers.fetch_services_quarterly(
            quarters, checkpoint=checkpoint, workers=workers,
            data_dir=data_dir)
        frame = fetchers.merge_overwrite(existing, fresh, dataset_id)
        coverage_start = datasets.DATA_FLOOR_COVERAGE["Q"]
        facts = datasets.validate_frame(dataset_id, frame)
        cat_quarters = sorted(frame.loc[frame.source == "KSH:KDA12",
                                        "quarter"].unique())
        missing = [q for q in datasets.iter_quarters(datasets.DATA_FLOOR_QUARTER, latest_q)
                   if q not in set(cat_quarters)]
        if missing:
            raise datasets.ValidationError(
                f"services category quarters missing: {missing}")
    elif dataset_id == "services_annual_cross":
        known_latest = latest_period or "2025"
        latest_period = discover(
            "KDA32_W", [["K271_W1"], ["K98_200"]],
            lambda m: [[m, "2025"], ["K70_2"], ["KDBA313"]],
            known_latest, "Y")
        years = list(range(2017, int(latest_period) + 1))  # KDA02_W 2017-18 + KDA32_W 2019-
        fresh, info = fetchers.fetch_services_annual(
            years, checkpoint=checkpoint, workers=workers,
            data_dir=data_dir)
        frame = fetchers.merge_overwrite(existing, fresh, dataset_id)
        coverage_start = "2017"
        facts = datasets.validate_frame(dataset_id, frame,
                                        expected_periods=years)
    elif dataset_id == "price_goods_ke":
        known_latest = latest_period or "2026-10"
        latest_period = discover(
            "KE1013", [["K439_9="], ["K133_0000"]],
            lambda m: [[m, "2026-10"], ["KAAD332"]],
            known_latest, "M")
        frame, info = fetchers.fetch_price_goods(
            checkpoint=checkpoint, workers=workers, data_dir=data_dir,
            latest_month=datasets.parse_month_str(latest_period))
        coverage_start = "2010-01"
        expected = list(datasets.iter_months(
            201001, datasets.parse_month_str(latest_period)))
        facts = datasets.validate_frame(dataset_id, frame,
                                        expected_periods=expected)
    elif dataset_id == "price_services_sg":
        known_latest = latest_period or "2026Q2"
        latest_period = discover(
            "SG1A03", [["Y581SC_TOTAL"]],
            lambda m: [[m, "2026-N2"], ["SGAA112"]],
            known_latest, "Q")
        frame, info = fetchers.fetch_price_services(
            checkpoint=checkpoint, workers=workers, data_dir=data_dir,
            latest_quarter=datasets.parse_quarter_str(latest_period))
        coverage_start = datasets.DATA_FLOOR_COVERAGE["Q"]
        expected = list(datasets.iter_quarters(
            datasets.DATA_FLOOR_QUARTER,
            datasets.parse_quarter_str(latest_period)))
        facts = datasets.validate_frame(dataset_id, frame,
                                        expected_periods=expected)
    elif dataset_id == "gdp_quarterly":
        # STADAT 21.2.1.3: one small table, full history from the
        # 2010 floor every update (revisions ride along); the
        # table itself determines the latest quarter.
        frame, info = fetchers.fetch_gdp()
        latest_period = datasets.quarter_str(int(frame.quarter.max()))
        quarters = list(datasets.iter_quarters(
            datasets.DATA_FLOOR_QUARTER,
            datasets.parse_quarter_str(latest_period)))
        coverage_start = datasets.DATA_FLOOR_COVERAGE["Q"]
        facts = datasets.validate_frame(dataset_id, frame,
                                        expected_periods=quarters)
    elif dataset_id == "mnb_eur_huf":
        if mode == "full" or existing is None:
            frame, info = fetchers.fetch_mnb(datasets.DATA_FLOOR_DATE, today)
        else:
            span_days = 400 if mode == "revision" else 60
            fresh, info = fetchers.fetch_mnb(
                today - timedelta(days=span_days), today)
            frame = fetchers.merge_overwrite(existing, fresh, dataset_id)
        latest_period = str(frame.date.max())
        coverage_start = str(frame.date.min())
        facts = datasets.validate_frame(dataset_id, frame)
        if (today - date.fromisoformat(latest_period)).days > 7:
            warnings.append(
                f"latest MNB fixing {latest_period} is over a week old")
    else:  # pragma: no cover - argparse restricts choices
        raise ValueError(dataset_id)

    # 2010 data floor (datasets.DATA_FLOOR_*): merges with a
    # pre-floor parquet or full re-pulls reaching further back are
    # trimmed here, once, for every dataset; validation facts are
    # then recomputed on the stored frame.
    frame = datasets.apply_floor(dataset_id, frame)
    facts = {**facts, **datasets.validate_frame(dataset_id, frame)}
    _period_col = cfg["period_column"]
    _first = frame[_period_col].min()
    coverage_start = coverage_start_str(cfg["freq"], _first)
    validation = {**info.get("validation", {}), **facts}
    unknowns = info.get("unknown_members", [])
    if unknowns:
        warnings.append(
            f"{len(unknowns)} unknown member(s) kept and flagged: "
            + ", ".join(f"{u['dimension']} {u['code']}" for u in unknowns))
    _reconciliation_gate(dataset_id, validation)

    # Write only on validated success; skip the parquet rewrite when
    # the frame is identical.
    data_changed = (existing is None
                    or _frame_fingerprint(existing)
                    != _frame_fingerprint(frame))
    if data_changed:
        content_hash = datasets.write_parquet_atomic(frame, parquet_path)
    else:
        content_hash = datasets.content_hash_of_file(parquet_path)
        log(f"{dataset_id}: data unchanged; vintage only")
    # Missed-release lifecycle: if the previously expected period
    # still has not landed past its window, persist the state in
    # the vintage record; the workflow gate then retries this
    # dataset on every run (no window/cadence skipping) and keeps
    # one deduped GitHub issue open. Once obtained, state clears
    # here and the workflow closes the issue. A dataset whose
    # update merely succeeds without the new period (e.g. revision
    # re-pull) therefore stays in missed state -- by design.
    missed = datasets.missed_release_state(vintage, latest_period)
    if missed:
        warnings.append(
            f"missed release: {missed['expected_period']} still not "
            f"published (window ended {missed['window_end']}); "
            f"will keep retrying every run")
    old_missed = (vintage or {}).get("missed_release")
    missed_changed = (
        bool(old_missed) != bool(missed)
        or (missed or {}).get("expected_period")
        != (old_missed or {}).get("expected_period"))
    latest_changed = latest_period != (vintage or {}).get("latest_period")
    # Commit-worthy change only: a monthly full re-pull that finds
    # identical data must not commit 7 vintage-only changes
    # (audit M9).  The vintage file is still written locally; the
    # workflow commits only when summary changed=true.
    summary_changed = bool(data_changed or missed_changed
                           or latest_changed)
    record = datasets.build_vintage(
        dataset_id, coverage_start=coverage_start,
        coverage_end=latest_period, latest_period=latest_period,
        row_count=int(len(frame)), content_hash=content_hash,
        provisional_periods=provisional, unknown_members=unknowns,
        validation=_jsonable(validation),
        status="provisional" if provisional else "ok",
        missed_release=missed)
    datasets.atomic_write_json(datasets.vintage_path(dataset_id), record)
    reason = (f"{mode} update to {latest_period}"
              + ("" if data_changed else " (data unchanged)"))
    return {"dataset": dataset_id, "changed": summary_changed,
            "latest_period": latest_period, "rows": int(len(frame)),
            "mode": mode, "reason": reason, "warnings": warnings,
            "missed_release": missed,
            "missed_resolved": bool(
                (vintage or {}).get("missed_release") and not missed)}


def _reconciliation_gate(dataset_id, validation):
    """Hard-fail on missing/None or breached reconciliation facts.

    Delegates to datasets.reconciliation_gate: previously only one
    key per dataset was checked and a None value (published TOTAL
    rows absent from the fetch) silently passed (audit M10).
    """
    sys.path.insert(0, REPO_ROOT)
    from src import datasets

    datasets.reconciliation_gate(dataset_id, validation)


def _jsonable(value):
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, float) and value != value:
        return None
    if hasattr(value, "item"):
        return value.item()
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, choices=DATASET_IDS)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--probe", action="store_true")
    group.add_argument("--update", action="store_true")
    parser.add_argument("--mode", default="incremental",
                        choices=["incremental", "revision", "full"])
    parser.add_argument("--summary-file")
    parser.add_argument("--checkpoint-dir",
                        help="local backfill checkpoints (not used by "
                             "the Actions workflow)")
    parser.add_argument("--workers", type=int, default=1,
                        help="parallel chunk fetches (backfill only; "
                             "Actions legs stay sequential/polite)")
    parser.add_argument("--refresh-inventory", action="store_true",
                        default=None)
    parser.add_argument("--no-refresh-inventory", dest="refresh_inventory",
                        action="store_false")
    args = parser.parse_args(argv)

    if args.probe:
        try:
            result = probe(args.dataset)
        except Exception as exc:
            log(f"probe error: {type(exc).__name__}: {exc}")
            vintage = read_vintage(args.dataset) or {}
            print(json.dumps({
                "dataset": args.dataset, "action": "update",
                "reason": f"probe-error: {exc}",
                "latest_period": vintage.get("latest_period"),
                "expected_period": vintage.get("expected_next_period"),
                "changed": True}))
            return 3
        print(json.dumps(result, ensure_ascii=False))
        return 0

    try:
        summary = update(args.dataset, args.mode,
                         checkpoint_dir=args.checkpoint_dir,
                         workers=args.workers,
                         refresh_inventory=args.refresh_inventory)
    except Exception as exc:
        log(f"update failed: {type(exc).__name__}: {exc}")
        if args.summary_file:
            with open(args.summary_file, "w", encoding="utf-8") as fh:
                json.dump({"dataset": args.dataset, "changed": False,
                           "latest_period": None, "rows": 0,
                           "mode": args.mode,
                           "reason": f"failed: {exc}",
                           "warnings": []}, fh, ensure_ascii=False)
        return 1
    for warning in summary.get("warnings", []):
        log(f"WARNING: {warning}")
    if args.summary_file:
        with open(args.summary_file, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
