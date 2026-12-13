# -*- coding: utf-8 -*-
"""Chunked, checkpointed Statinfo fetching for the dashboard datasets.

Policy (Márton, 2026-12-12): ALWAYS pass ``allow_unknown=True`` to
kshstatinfo calls in update/scrape scripts. The dashboard updates
faster than the package's bundled taxonomy, so a new cube/member code
must not hard-fail an update. Unknown members encountered in fetched
data are kept (labelled from the site name), logged to stderr, and
surfaced in the vintage record + update summary -- taxonomy drift is
visible, never silent.

Chunking: every query stays under the 40,000-cell Statinfo limit.
Each axis level contains at least one inventory-known member (period
levels always pair a candidate new period with known ones), because
kshstatinfo's long format needs a known member to pin a level's
dimension even with allow_unknown=True.

Checkpointing: with a checkpoint directory, each completed chunk is
stored as parquet + JSON spec hash and skipped on re-run (resumable
backfills). The GitHub Actions update legs run without a persistent
checkpoint directory (they must write only their own dataset files);
resumability there comes from the workflow re-running the leg.

Failure classification: transport (requests exceptions / timeouts),
site (Statinfo error pages, database errors, denial pages) and bug
(validation errors in our own specs -- never retried). Transport/site
failures retry the whole chunk with backoff; incomplete data is never
marked complete.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import datasets  # noqa: E402

CELL_LIMIT = 40_000


def log(message):
    print(f"[fetch] {message}", file=sys.stderr, flush=True)


@dataclass
class Chunk:
    chunk_id: str
    cube: str
    rows: list
    columns: list
    meta: dict = field(default_factory=dict)

    @property
    def cells(self):
        cells = 1
        for level in self.rows + self.columns:
            cells *= max(len(level), 1)
        return cells

    @property
    def spec_hash(self):
        # meta is part of the spec: e.g. category_override changes
        # how the returned frame is interpreted, so a checkpoint
        # fetched under different meta must not be reused.
        payload = json.dumps(
            [self.cube, self.rows, self.columns, self.meta],
            sort_keys=True, default=str).encode()
        return hashlib.sha256(payload).hexdigest()[:16]


class FetchError(RuntimeError):
    def __init__(self, message, kind):
        super().__init__(message)
        self.kind = kind  # transport | site | bug


def classify_error(exc):
    name = type(exc).__name__
    text = str(exc)
    if name in ("ValidationError", "UnknownCubeError", "ArrowTypeError",
                "ArrowInvalid",
                "UnknownMemberError", "AmbiguousMemberError",
                "AmbiguousCubeError"):
        return "bug"
    if "nincs engedélyezve" in text or "adatbázis" in text.lower() \
            or "Statinfo error" in text or "No data returned" in text:
        return "site"
    if name in ("ConnectionError", "Timeout", "ConnectTimeout",
                "ReadTimeout", "ChunkedEncodingError", "SSLError",
                "ProxyError", "RetryError"):
        return "transport"
    return "site"


class CheckpointStore:
    """Per-chunk parquet checkpoints under <dir>/<dataset>/."""

    def __init__(self, directory, dataset_id):
        self.directory = (os.path.join(directory, dataset_id)
                          if directory else None)
        if self.directory:
            os.makedirs(self.directory, exist_ok=True)

    def _paths(self, chunk):
        base = os.path.join(self.directory, chunk.chunk_id)
        return base + ".parquet", base + ".json"

    def load(self, chunk):
        if not self.directory:
            return None
        parquet_path, meta_path = self._paths(chunk)
        if not (os.path.isfile(parquet_path) and os.path.isfile(meta_path)):
            return None
        try:
            with open(meta_path, encoding="utf-8") as fh:
                meta = json.load(fh)
            if meta.get("spec_hash") != chunk.spec_hash:
                log(f"checkpoint {chunk.chunk_id} spec changed; refetching")
                return None
            # Expiry: a checkpoint older than 7 days may predate a
            # KSH revision of the same cells; refetch instead of
            # silently reusing stale values.
            fetched_at = meta.get("fetched_at")
            if fetched_at:
                from datetime import datetime, timedelta
                try:
                    age = (datetime.now(datasets.BUDAPEST)
                           - datetime.fromisoformat(fetched_at))
                except ValueError:
                    age = timedelta(days=999)
                if age > timedelta(days=7):
                    log(f"checkpoint {chunk.chunk_id} expired "
                        f"({age.days}d old); refetching")
                    return None
            frame = pd.read_parquet(parquet_path)
        except Exception as exc:  # corrupt checkpoint: refetch, loudly
            log(f"checkpoint {chunk.chunk_id} unreadable ({exc}); refetching")
            return None
        log(f"checkpoint hit {chunk.chunk_id} ({len(frame)} rows)")
        return frame

    def save(self, chunk, frame):
        if not self.directory:
            return
        parquet_path, meta_path = self._paths(chunk)
        tmp = f"{parquet_path}.tmp-{os.getpid()}"
        # Raw long frames can mix floats and decimal-comma strings in
        # the value column; store object columns as strings.
        stored = frame.copy()
        for column in stored.columns:
            if stored[column].dtype == object:
                stored[column] = stored[column].astype("string")
        stored.to_parquet(tmp, engine="pyarrow", compression="zstd",
                          index=False)
        os.replace(tmp, parquet_path)
        datasets.atomic_write_json(meta_path, {
            "chunk_id": chunk.chunk_id, "cube": chunk.cube,
            "spec_hash": chunk.spec_hash, "rows": int(len(frame)),
            "fetched_at": datasets.now_budapest_iso()})


def _fetch_chunk_once(chunk, data_dir=None):
    from kshstatinfo import get_data

    if chunk.cells > CELL_LIMIT:
        raise FetchError(
            f"chunk {chunk.chunk_id} has {chunk.cells} cells "
            f"> {CELL_LIMIT}", kind="bug")
    # allow_unknown=True ALWAYS (see module docstring): new members
    # must not hard-fail dashboard updates.
    # Wide format + positional melt: kshstatinfo's long reshaping is
    # row-by-row Python and dominates CPU on 34k-cell chunks (measured
    # 85-200s vs ~29s wide for the same KA0130 chunk). The wide table
    # follows CrossJoin order on both axes (same positional contract
    # kshstatinfo's to_long relies on for columns); row order was
    # verified against long-format checkpoints. Dimension name
    # columns carry the member code (transforms use codes; unknown
    # members are flagged by code).
    wide = get_data(chunk.cube, rows=chunk.rows, columns=chunk.columns,
                    format="wide", allow_unknown=True, retries=2,
                    data_dir=data_dir, timeout=180)
    return _wide_to_long(wide, chunk)


def _wide_to_long(wide, chunk):
    import itertools

    import numpy as np
    import pandas as pd

    row_levels = wide.attrs["rows"]
    col_levels = wide.attrs["columns"]
    row_dims = [d[0] if d else f"row{i}" for i, d in
                enumerate(wide.attrs["row_dimensions"])]
    col_dims = [d[0] if d else f"col{i}" for i, d in
                enumerate(wide.attrs["column_dimensions"])]
    n_rows = int(np.prod([len(level) for level in row_levels])) \
        if row_levels else 1
    n_cols = int(np.prod([len(level) for level in col_levels])) \
        if col_levels else 1
    # Wide frame: leading dimension-name columns, then value columns.
    value_block = wide.iloc[:, len(row_levels):]
    if len(wide) != n_rows or value_block.shape[1] != n_cols:
        raise FetchError(
            f"{chunk.chunk_id}: wide shape {wide.shape} does not match "
            f"CrossJoin {n_rows}x{n_cols} (all-NaN row/column dropped?); "
            "refusing positional melt", kind="site")
    # Empty cells arrive as NBSP/blank strings; decimal commas are
    # already normalised by kshstatinfo's export parser.
    numeric = value_block.apply(
        lambda col: pd.to_numeric(
            col.astype(str).str.replace("\xa0", "", regex=False)
            .str.replace(" ", "", regex=False).replace("", np.nan),
            errors="coerce"))
    values = numeric.to_numpy(dtype="float64", na_value=np.nan)
    row_combos = list(itertools.product(*row_levels)) if row_levels \
        else [()]
    col_combos = list(itertools.product(*col_levels)) if col_levels \
        else [()]
    data = {}
    for i, dim in enumerate(row_dims):
        codes = np.repeat([combo[i] for combo in row_combos], n_cols)
        data[dim] = codes
        data[f"{dim}_code"] = codes
    for i, dim in enumerate(col_dims):
        codes = np.tile([combo[i] for combo in col_combos], n_rows)
        data[dim] = codes
        data[f"{dim}_code"] = codes
    data["value"] = values.ravel()
    return pd.DataFrame(data)


_trimmed_cache = {}


def trimmed_inventory(cubes, data_dir=None):
    """Scratch inventory with members.csv filtered to ``cubes``.

    get_data reloads the full bundled member inventory (721k rows)
    on every call; with many chunks that dominates CPU. A trimmed
    copy (same files, member rows only for the cubes being fetched)
    keeps validation/long-format behaviour identical for those cubes.
    """
    key = (tuple(sorted(cubes)), str(data_dir))
    if key in _trimmed_cache:
        return _trimmed_cache[key]
    import shutil
    import tempfile

    from kshstatinfo import inventory_locations

    scratch = tempfile.mkdtemp(prefix="ksh-trimmed-")
    for filename in ("cubes.csv", "themes.json", "dimensions.json",
                     "countries.csv", "teaor.csv",
                     "reference_tables_meta.json",
                     "inventory_manifest.json"):
        source = (os.path.join(data_dir, filename) if data_dir
                  else inventory_locations(filename)["read_from"])
        if source and os.path.isfile(source):
            shutil.copyfile(source, os.path.join(scratch, filename))
    members_source = (os.path.join(data_dir, "members.csv") if data_dir
                      else inventory_locations("members.csv")["read_from"])
    wanted = set(cubes)
    with open(members_source, encoding="utf-8", newline="") as src, \
            open(os.path.join(scratch, "members.csv"), "w",
                 encoding="utf-8", newline="") as dst:
        reader = csv.reader(src)
        writer = csv.writer(dst)
        header = next(reader)
        writer.writerow(header)
        cube_col = header.index("cube_code")
        for row in reader:
            if row[cube_col] in wanted:
                writer.writerow(row)
    _trimmed_cache[key] = scratch
    return scratch


def fetch_chunks(chunks, *, checkpoint=None, workers=1, sleep=1.0,
                 outer_retries=3, data_dir=None):
    """Fetch all chunks (checkpoint-aware); returns {chunk_id: frame}.

    Raises FetchError if any chunk ultimately fails -- callers must not
    write partial datasets.
    """
    results = {}
    pending = []
    for chunk in chunks:
        cached = checkpoint.load(chunk) if checkpoint else None
        if cached is not None:
            results[chunk.chunk_id] = cached
        else:
            pending.append(chunk)
    if not pending:
        return results
    data_dir = trimmed_inventory({c.cube for c in pending}, data_dir)
    log(f"fetching {len(pending)} chunks "
        f"({len(results)} from checkpoint), workers={workers}")

    def run(chunk):
        last_exc = None
        for attempt in range(outer_retries + 1):
            started = time.time()
            try:
                frame = _fetch_chunk_once(chunk, data_dir=data_dir)
                log(f"{chunk.chunk_id} ok: {len(frame)} rows, "
                    f"{chunk.cells} cells, {time.time() - started:.0f}s")
                if checkpoint:
                    checkpoint.save(chunk, frame)
                return chunk.chunk_id, frame
            except Exception as exc:
                kind = classify_error(exc)
                last_exc = FetchError(
                    f"{chunk.chunk_id} ({chunk.cube}) failed "
                    f"[{kind}]: {type(exc).__name__}: {exc}", kind=kind)
                log(str(last_exc))
                if kind == "bug" or attempt >= outer_retries:
                    raise last_exc
                backoff = 20 * (attempt + 1)
                log(f"retrying {chunk.chunk_id} in {backoff}s")
                time.sleep(backoff)
        raise last_exc

    failures = []
    if workers <= 1:
        for chunk in pending:
            try:
                chunk_id, frame = run(chunk)
                results[chunk_id] = frame
            except FetchError as exc:
                failures.append(exc)
                break  # sequential: stop, checkpoint keeps progress
            if sleep:
                time.sleep(sleep)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(run, chunk): chunk for chunk in pending}
            for future in as_completed(futures):
                try:
                    chunk_id, frame = future.result()
                    results[chunk_id] = frame
                except FetchError as exc:
                    failures.append(exc)
    if failures:
        raise failures[0]
    return results


# ---------------------------------------------------------------------------
# Long-format helpers: identify code columns by member-code pattern, so
# dimension-name changes (e.g. "Időszak (2026. október)") do not break
# parsing. Name columns sit next to their *_code column.
# ---------------------------------------------------------------------------

def code_columns(frame):
    return [c for c in frame.columns if c.endswith("_code")]


def find_code_column(frame, predicate, label):
    for column in code_columns(frame):
        values = frame[column].dropna().astype(str)
        if len(values) and values.map(predicate).mean() > 0.9:
            return column
    # Isolated ambiguous-name member (e.g. KE K439_57 alone): the code
    # column is entirely NaN because the name is not unique in the
    # dimension; the caller labels rows from the chunk spec.
    for column in code_columns(frame):
        if frame[column].isna().all():
            return column
    raise FetchError(f"no {label} code column in {list(frame.columns)}",
                     kind="bug")


def name_column_for(code_column):
    return code_column[: -len("_code")]


def unknown_members(frame, code_column, known_codes, dimension):
    """Members in fetched data absent from the reference taxonomy."""
    if frame.empty:
        return []
    name_column = name_column_for(code_column)
    seen = {}
    for code, name in zip(frame[code_column], frame[name_column]):
        code, name = str(code), str(name)
        if code in ("nan", "<NA>", "None", ""):
            continue  # ambiguous-name rows are labelled by chunk spec
        if code not in known_codes and code not in seen:
            seen[code] = {"dimension": dimension, "code": code,
                          "name": name}
    unknowns = [seen[code] for code in sorted(seen)]
    for unknown in unknowns:
        log(f"UNKNOWN member {dimension} {unknown['code']} "
            f"({unknown['name']}) -- kept, flagging for taxonomy review")
    return unknowns


def read_reference_csv(name):
    import csv

    path = os.path.join(datasets.reference_dir(), name)
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def inventory_members(cube, data_dir=None):
    from kshstatinfo import query_member_inventory

    # allow_unknown=True per policy (unknown cube -> empty + warning,
    # surfaced by the caller as missing members, not a hard crash here).
    return query_member_inventory(cube, data_dir=data_dir,
                                  allow_unknown=True)


def refresh_inventory(cubes, scratch_dir):
    """Re-enumerate cube members into a scratch inventory (full mode).

    Returns the scratch data_dir to pass to get_data/query calls, so
    newly added members are both queried and recognised. Search view
    keeps this to ~2 requests per dimension.
    """
    from kshstatinfo import inventory_locations, update_member_inventory

    os.makedirs(scratch_dir, exist_ok=True)
    # Seed the scratch inventory with the bundled files; refreshing a
    # cube then replaces only its member rows. Without this, get_data
    # against the scratch dir sees an empty cube inventory.
    import shutil

    for filename in ("cubes.csv", "members.csv", "themes.json",
                     "dimensions.json", "countries.csv", "teaor.csv",
                     "reference_tables_meta.json",
                     "inventory_manifest.json"):
        source = inventory_locations(filename)["read_from"]
        target = os.path.join(scratch_dir, filename)
        if source and os.path.isfile(source) and not os.path.isfile(target):
            shutil.copyfile(source, target)
    for cube in cubes:
        log(f"refreshing member inventory for {cube} (search view)")
        summary = update_member_inventory(
            cube, data_dir=scratch_dir, search_view=True, workers=4,
            sleep=0.5, retries=2, allow_unknown=True)
        log(f"inventory {cube}: {summary.get('status')} "
            f"members={summary.get('members')}")
        if summary.get("status") not in ("ok", "skipped"):
            raise FetchError(
                f"inventory refresh failed for {cube}: {summary}",
                kind="site")
    return scratch_dir


def period_member_month(month_int):
    return datasets.month_str(month_int)


def period_member_quarter(quarter_int):
    year, quarter = divmod(quarter_int, 10)
    return f"{year}-N{quarter}"


def parse_period_member(code):
    """Statinfo period member -> ('M'|'Q'|'Y', int) or None."""
    text = str(code)
    match = re.fullmatch(r"(\d{4})-(\d{2})", text)
    if match:
        return "M", int(match.group(1)) * 100 + int(match.group(2))
    match = re.fullmatch(r"(\d{4})-N([1-4])", text)
    if match:
        return "Q", int(match.group(1)) * 10 + int(match.group(2))
    match = re.fullmatch(r"(\d{4})", text)
    if match:
        return "Y", int(match.group(1))
    return None
