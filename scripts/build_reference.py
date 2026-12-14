# -*- coding: utf-8 -*-
"""Build data/reference/*.csv from the kshstatinfo bundled inventory.

Run locally (not in the update workflow): member names/codes come from
the package inventory; classifications (partner kind, SITC mapping,
EBOPS->SG mapping, EBOPS partition) are curated here and versioned in
git as CSVs. Re-run after a kshstatinfo inventory refresh and review
the diff -- new members appearing here are taxonomy drift to classify,
not to rubber-stamp.

Usage: PYTHONPATH=<kshstatinfo>/src python scripts/build_reference.py
"""

from __future__ import annotations

import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kshstatinfo import query_member_inventory  # noqa: E402

from src import datasets  # noqa: E402
from src.product_taxonomy import _SECOND_LEVEL_GROUPS  # noqa: E402

OUT = datasets.reference_dir()

# --- curated classifications ------------------------------------------------

GOODS_SPECIAL = {"QP", "QQ", "QR", "QS", "QU", "QV", "QW", "QX", "QY",
                 "QZ", "XX"}
GOODS_OBSOLETE = {"AN", "YU", "ZR"}

SERVICES_AGGREGATES = {
    "A1", "A2", "A7", "E1", "B6", "B7", "B8", "B9", "S1", "S3", "S6",
    "F1", "D1", "D2", "D3", "D5", "E7", "E8", "F2", "F3", "F6",
    "X1", "X2", "X7", "XQ", "EU27",
}
# Residual "(nem részletezett)" buckets: part of the published total,
# not overlapping aggregates. Detail-partner sums need them (without
# them services partner detail falls 5-10% short of the total); they
# overlap listed detail slightly in some periods (frame sum within
# ~2% of the total), which the dashboard documents.
SERVICES_RESIDUAL = {
    "X3", "X4", "X5", "X6", "X8", "Z1", "Z2", "F2",
    "60", "63", "65", "66", "68", "69", "70", "99",
}
# Institution codes in KDA42 (EU institutions, UN, IFIs, other orgs):
# two-character codes starting with a digit, plus 4x/7x letter mixes.
def _services_kind(code):
    if code == "TOTAL":
        return "total"
    if code in SERVICES_AGGREGATES:
        return "aggregate"
    if code in SERVICES_RESIDUAL:
        return "residual"
    if code in {"ON", "XP"}:
        return "special"
    if code[0].isdigit():
        return "institution"
    return "country"

# KN2 chapter -> SITC subgroup (KE price index). See module docstring of
# src/deflators.py; rationale per chapter range in the CSV note column.
SITC_BY_CHAPTER = {}
for _chapters, _sitc in [
    ("01 02 03 04", "10"), ("05", "22"), ("06", "22"),
    ("07 08 09 10 11", "10"), ("12 13 14", "22"), ("15", "24"),
    ("16 17 18 19 20 21", "10"), ("22", "11"), ("23", "10"),
    ("24", "11"), ("25 26", "22"), ("27", "33"),
    ("28 29 30 31 32 33 34 35 36 37 38", "45"),
    ("39 40 41", "46"), ("42 43", "48"), ("44 45 46", "46"),
    ("47", "22"), ("48", "46"), ("49", "48"),
    ("50 51 52", "46"), ("53", "22"),
    ("54 55 56 57 58 59 60", "46"), ("61 62", "48"), ("63", "46"),
    ("64 65 66 67", "48"), ("68 69 70", "46"), ("71", "48"),
    ("72 73 74 75 76 78 79 80 81 82 83", "46"),
    ("84 85 86 87 88 89", "57"),
    ("90 91 92 93 94 95 96 97", "48"), ("99", "TOTAL"),
]:
    for _chapter in _chapters.split():
        SITC_BY_CHAPTER[_chapter] = _sitc

SITC_NOTES = {
    "05": "állati eredetű nyersanyag (SITC 29), nem élelmiszer",
    "06": "élő növény, virág (SITC 292 nyersanyag)",
    "12": "olajos magvak (SITC 22); takarmányrésze élelmiszer lenne",
    "47": "papírrost (SITC 25, nyersanyag)",
    "53": "növényi textilszál (SITC 26); fonal/szövet része feldolgozott lenne",
    "71": "ékszer/nemesfém (SITC 897); aranyrészre nincs külön index",
    "90": "műszerek (SITC 87, különféle feldolgozott termék)",
    "99": "speciális kódok: nincs SITC-megfelelő, összesen index",
}

# EBOPS code -> (SG activity, fallback activity, scope, quality, note)
# quality: good / reasonable / partial / no_proxy_total_fallback
SG_BY_EBOPS = {
    "TOTAL": ("TOTAL", "TOTAL", "B-B", "total", ""),
    "001": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "javítás/karbantartás: nincs SG-megfelelő"),
    "004": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "bérmunka: feldolgozóipari (C) index nincs az SG-ben"),
    "205": ("H", "TOTAL", "B-B", "reasonable", "szállítás összesen -> H"),
    "206": ("H", "TOTAL", "B-B", "partial", "tengeri: nincs 50-es index"),
    "207": ("H", "TOTAL", "B-B", "partial", ""),
    "208": ("H", "TOTAL", "B-B", "partial", ""),
    "209": ("H", "TOTAL", "B-B", "partial", ""),
    "210": ("H", "TOTAL", "B-B", "partial", "légi: nincs 51-es index"),
    "211": ("H", "TOTAL", "B-B", "partial", ""),
    "212": ("H", "TOTAL", "B-B", "partial", ""),
    "213": ("H", "TOTAL", "B-B", "partial", ""),
    "218": ("H", "TOTAL", "B-B", "partial", "űrszállítás"),
    "219": ("H", "TOTAL", "B-B", "partial", "vasúti"),
    "220": ("H", "TOTAL", "B-B", "partial", ""),
    "221": ("H", "TOTAL", "B-B", "partial", ""),
    "222": ("H", "TOTAL", "B-B", "partial", ""),
    "223": ("49", "H", "B-B", "reasonable", "közúti -> 49 (EBS); előtte H"),
    "224": ("49", "H", "B-B", "reasonable", ""),
    "225": ("49", "H", "B-B", "reasonable", ""),
    "226": ("52", "H", "B-B", "reasonable", "közúti kiegészítő -> 52"),
    "227": ("H", "TOTAL", "B-B", "partial", "belvízi"),
    "228": ("H", "TOTAL", "B-B", "partial", ""),
    "229": ("H", "TOTAL", "B-B", "partial", ""),
    "230": ("H", "TOTAL", "B-B", "partial", ""),
    "231": ("49", "H", "B-B", "partial", "csővezeték -> 49"),
    "233": ("49", "H", "B-B", "partial", ""),
    "234": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "villamosenergia-átvitel: nincs SG-megfelelő"),
    "232": ("52", "H", "B-B", "reasonable", "egyéb kiegészítő -> 52"),
    "246": ("53", "H", "B-B", "good", "postai/futár -> 53"),
    "958": ("53", "H", "B-B", "good", ""),
    "959": ("53", "H", "B-B", "good", ""),
    "236": ("I", "TOTAL", "B-ALL", "reasonable",
            "turizmus -> I (55+56), csak EBS 2016-tól, B-ALL"),
    "007": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "illegális szolgáltatások (memo)"),
    "008": ("I", "TOTAL", "B-ALL", "reasonable", "turizmus alapadatok (memo)"),
    "291": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "kormányzati: nincs SG-megfelelő"),
    "292": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "293": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "294": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "981": ("TOTAL", "TOTAL", "B-B", "partial",
            "üzleti szolgáltatások aggregátum -> összesen index"),
    "247": ("61", "J", "B-B", "good", "távközlés -> 61"),
    "249": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "építés: F ágazat nincs az SG-ben"),
    "250": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "251": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "253": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "biztosítás: K ágazat nincs az SG-ben"),
    "244": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "248": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "252": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "258": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "455": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "publikációs mutató (memo)"),
    "456": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "457": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "261": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "pénzügyi: K ágazat nincs az SG-ben"),
    "260": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "887": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", "FISIM"),
    "262": ("62", "J", "B-B", "good",
            "számítástechnikai és információs -> 62 (63 is közel áll)"),
    "005": ("62", "J", "B-B", "partial", "szoftver-tulajdonjog adásvétele"),
    "263": ("62", "J", "B-B", "good", ""),
    "264": ("63", "J", "B-B", "good", "információs -> 63"),
    "889": ("63", "J", "B-B", "reasonable", "hírügynökség -> 63"),
    "890": ("63", "J", "B-B", "reasonable", "adatbázis/on-line kiadás -> 63"),
    "268": ("M", "TOTAL", "B-B", "reasonable",
            "egyéb üzleti -> M (N is része lenne)"),
    "271": ("82", "N", "B-B", "partial", "kereskedelemhez kapcsolódó"),
    "272": ("77", "N", "B-B", "good", "operatív lízing -> 77 (EBS)"),
    "286": ("M", "TOTAL", "B-B", "reasonable", ""),
    "274": ("69", "M", "B-B", "reasonable", "jogi/számviteli/tanácsadás/PR"),
    "275": ("69", "M", "B-B", "good", "jogi -> 69"),
    "276": ("69", "M", "B-B", "good", "számviteli/adó -> 69"),
    "277": ("702", "M", "B-B", "good", "üzletviteli tanácsadás/PR -> 702"),
    "278": ("73", "M", "B-B", "good", "hirdetés/piackutatás -> 73"),
    "281": ("81", "N", "B-B", "partial", "mezőgazdasági/bányászati/egyéb"),
    "282": ("81", "N", "B-B", "reasonable", "hulladékkezelés -> 81 (EBS)"),
    "283": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "mezőgazdasági/bányászati szolgáltatás"),
    "284": ("74", "M", "B-B", "reasonable", "egyéb szakmai/műszaki -> 74"),
    "875": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "K+F: 72-es index nincs az SG-ben"),
    "876": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "877": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "878": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "880": ("71", "M", "B-B", "good", "építészeti/mérnöki/műszaki -> 71"),
    "881": ("71", "M", "B-B", "good", ""),
    "882": ("71", "M", "B-B", "good", ""),
    "883": ("74", "M", "B-B", "reasonable", "tudományos/egyéb műszaki -> 74"),
    "287": ("59", "J", "B-B", "partial",
            "személyes/kulturális/szórakoztatási -> 59 (58/60 is)"),
    "006": ("59", "J", "B-B", "partial", "audiovizuális tulajdonjog"),
    "288": ("59", "J", "B-B", "reasonable", "audiovizuális -> 59"),
    "289": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "egyéb személyes (oktatás/egészségügy)"),
    "895": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", "oktatás"),
    "896": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "egészségügy"),
    "897": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback", ""),
    "898": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "szabadidő/kulturális örökség"),
    "893": ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
            "szellemi tulajdon díjai: nincs SG-megfelelő"),
}

# EBOPS partition: mutually exclusive categories summing to TOTAL
# (verified against fetched data; see validation in vintage records).
EBOPS_PARTITION = {"001", "004", "205", "236", "247", "249", "253",
                   "261", "262", "268", "287", "291", "893"}


def _write(name, fieldnames, rows):
    path = os.path.join(OUT, name)
    os.makedirs(OUT, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{name}: {len(rows)} rows")
    return path


def _members(cube, dim_prefix):
    frame = query_member_inventory(cube)
    return frame[frame.dimension_name.str.startswith(dim_prefix)]


def build_partners_goods():
    frame = _members("KA0130", "Feladó")
    rows = []
    for member in frame.itertuples(index=False):
        code = member.member_code
        if code == "K27A004_TOTAL":
            harmonised, kind = "TOTAL", "total"
        else:
            harmonised = code.removeprefix("K27_")
            if harmonised == "EU":
                kind = "aggregate"
            elif harmonised == "HU":
                kind = "domestic"
            elif harmonised in GOODS_SPECIAL:
                kind = "special"
            elif harmonised in GOODS_OBSOLETE:
                kind = "obsolete"
            else:
                kind = "country"
        rows.append({"partner_code": harmonised, "ksh_code": code,
                     "name_hu": member.member_name, "kind": kind})
    _write("partners_goods.csv",
           ["partner_code", "ksh_code", "name_hu", "kind"], rows)


def build_partners_services():
    seen = {}
    for cube in ("KDA22", "KDA42", "KDA02_W", "KDA32_W"):
        frame = _members(cube, "Külker")
        for member in frame.itertuples(index=False):
            raw = member.member_code.removeprefix("K271_")
            harmonised = "TOTAL" if raw in ("W1", "Z9") else raw
            entry = seen.setdefault(harmonised, {
                "partner_code": harmonised, "ksh_code": member.member_code,
                "name_hu": member.member_name,
                "kind": _services_kind(harmonised),
                "in_quarterly": 0, "in_annual_cross": 0})
            entry["in_quarterly" if cube in ("KDA22", "KDA42")
                  else "in_annual_cross"] = 1
            if harmonised == "TOTAL" and cube in ("KDA42", "KDA32_W"):
                # Prefer the EU-27_2020 tables' total label/code.
                entry["ksh_code"] = member.member_code
                entry["name_hu"] = member.member_name
    # Derived EU-27 fixed-composition aggregate (country sum,
    # fetchers.add_eu27_rows); not a KSH member code.
    seen["EU27"] = {"partner_code": "EU27", "ksh_code": "derived",
                    "name_hu": "EU-27 (jelenlegi összetétel)",
                    "kind": "aggregate", "in_quarterly": 1,
                    "in_annual_cross": 1}
    # Derived continent/residual aggregates (fetchers.
    # add_continent_rows): published continent row where the source
    # table has one, country-list sum otherwise; CT_RES is the
    # exact remainder so continents + residual = world total.
    for code, name in (("CT_EUR", "Európa"), ("CT_ASI", "Ázsia"),
                       ("CT_AFR", "Afrika"),
                       ("CT_NAM", "Észak-Amerika"),
                       ("CT_SAM", "Dél-Amerika"),
                       ("CT_OCE", "Óceánia"),
                       ("CT_RES", "Egyéb és nem részletezett országok")):
        seen[code] = {"partner_code": code, "ksh_code": "derived",
                      "name_hu": name, "kind": "aggregate",
                      "in_quarterly": 1, "in_annual_cross": 1}
    rows = [seen[code] for code in sorted(seen)]
    _write("partners_services.csv",
           ["partner_code", "ksh_code", "name_hu", "kind",
            "in_quarterly", "in_annual_cross"], rows)


def build_products():
    frame = query_member_inventory("KA0130")
    chapters = frame[(frame.dimension_name.str.startswith("Termék"))
                     & (frame.depth == "1")]
    overview = {}
    for group, codes in _SECOND_LEVEL_GROUPS.items():
        for code in codes:
            if code != "00":  # COMEXT confidential: no KSH counterpart
                overview[code] = group
    rows, mapping_rows = [], []
    for member in chapters.itertuples(index=False):
        code = member.member_code.removeprefix("K921_")
        name = member.member_name
        if name.startswith(code + " "):
            name = name[len(code) + 1:]
        rows.append({"product_code": code, "ksh_code": member.member_code,
                     "name_hu": name,
                     "overview_group": overview.get(code, ""),
                     "sitc": SITC_BY_CHAPTER.get(code, "TOTAL")})
        mapping_rows.append({
            "kn2": code, "sitc": SITC_BY_CHAPTER.get(code, "TOTAL"),
            "overview_group": overview.get(code, ""),
            "note": SITC_NOTES.get(code, "")})
    rows.append({"product_code": "TOTAL", "ksh_code": "K921A01_TOTAL",
                 "name_hu": "Mindösszesen", "overview_group": "",
                 "sitc": "TOTAL"})
    _write("products_kn2.csv",
           ["product_code", "ksh_code", "name_hu", "overview_group", "sitc"],
           rows)
    _write("deflator_goods_sitc_mapping.csv",
           ["kn2", "sitc", "overview_group", "note"], mapping_rows)
    group_rows = [{"overview_group": group,
                   "chapters": " ".join(c for c in codes if c != "00")}
                  for group, codes in _SECOND_LEVEL_GROUPS.items()]
    _write("overview_groups.csv", ["overview_group", "chapters"], group_rows)


def build_ebops():
    quarterly = _members("KDA12", "Szolgáltatás")
    annual_codes = {m.member_code for m in
                    _members("KDA32_W", "Szolgáltatás").itertuples(index=False)}
    rows, mapping_rows = [], []
    for member in quarterly.itertuples(index=False):
        raw = member.member_code.removeprefix("K98_")
        code = "TOTAL" if raw == "200" else raw
        name = member.member_name
        if code == "TOTAL":
            name = "Szolgáltatások összesen"
        rows.append({
            "code": code, "ksh_code": member.member_code, "name": name,
            "partition": 1 if code in EBOPS_PARTITION else 0,
            "in_quarterly": 1,
            "in_annual_cross": 1 if member.member_code in annual_codes else 0})
        sg, fallback, scope, quality, note = SG_BY_EBOPS.get(
            code, ("TOTAL", "TOTAL", "B-B", "no_proxy_total_fallback",
                   "unclassified in builder -- review"))
        mapping_rows.append({"ebops": code, "sg": sg, "sg_fallback": fallback,
                             "scope": scope, "quality": quality,
                             "note": note})
    _write("ebops_categories.csv",
           ["code", "ksh_code", "name", "partition", "in_quarterly",
            "in_annual_cross"], rows)
    _write("deflator_services_sg_mapping.csv",
           ["ebops", "sg", "sg_fallback", "scope", "quality", "note"],
           mapping_rows)


def build_price_groups():
    frame = _members("KE1013", "SITC")
    rows = []
    for member in frame.itertuples(index=False):
        raw = member.member_code.removeprefix("K439_")
        code = "TOTAL" if raw == "9=" else raw.rstrip("=")
        name = member.member_name
        if code == "TOTAL":
            name = "Mindösszesen"
        parent_raw = str(member.parent_code or "").removeprefix("K439_")
        parent = ("TOTAL" if parent_raw == "9="
                  else parent_raw.rstrip("=")) if parent_raw else ""
        rows.append({"group_code": code, "ksh_code": member.member_code,
                     "name_hu": name, "parent_code": parent})
    _write("ke_price_groups.csv",
           ["group_code", "ksh_code", "name_hu", "parent_code"], rows)


def harmonise_sg_activity(member_code):
    """Y581_* member code -> stored activity code (see fetchers)."""
    if member_code.endswith("_TOTAL"):
        return "TOTAL"
    raw = member_code.removeprefix("Y581_")
    if len(raw) == 5 and raw == raw[0] * 5:
        return raw[0]  # section H/I/J/L/M/N
    # Division/class codes hide after the section prefix, e.g.
    # HHAA49==, JAAA58==, MAAA702=, MAAKJU== (69+702, old cubes only).
    if "KJU" in raw:
        return "69+702"
    match = re.match(r"^[A-Z]+(\d[0-9]*)=*$", raw)
    return match.group(1) if match else raw.rstrip("=")


def build_sg_activities():
    seen = {}
    for cube, era in (("SG1A01", "old"), ("SG1A03", "ebs")):
        frame = _members(cube, "Szolgáltatási")
        for member in frame.itertuples(index=False):
            code = harmonise_sg_activity(member.member_code)
            entry = seen.setdefault(code, {
                "activity_code": code, "name_hu": member.member_name,
                "in_old": 0, "in_ebs": 0})
            entry["in_old" if era == "old" else "in_ebs"] = 1
    # Derived EU-27 fixed-composition aggregate (country sum,
    # fetchers.add_eu27_rows); not a KSH member code.
    seen["EU27"] = {"partner_code": "EU27", "ksh_code": "derived",
                    "name_hu": "EU-27 (jelenlegi összetétel)",
                    "kind": "aggregate", "in_quarterly": 1,
                    "in_annual_cross": 1}
    # Derived continent/residual aggregates (fetchers.
    # add_continent_rows): published continent row where the source
    # table has one, country-list sum otherwise; CT_RES is the
    # exact remainder so continents + residual = world total.
    for code, name in (("CT_EUR", "Európa"), ("CT_ASI", "Ázsia"),
                       ("CT_AFR", "Afrika"),
                       ("CT_NAM", "Észak-Amerika"),
                       ("CT_SAM", "Dél-Amerika"),
                       ("CT_OCE", "Óceánia"),
                       ("CT_RES", "Egyéb és nem részletezett országok")):
        seen[code] = {"partner_code": code, "ksh_code": "derived",
                      "name_hu": name, "kind": "aggregate",
                      "in_quarterly": 1, "in_annual_cross": 1}
    rows = [seen[code] for code in sorted(seen)]
    _write("sg_activities.csv",
           ["activity_code", "name_hu", "in_old", "in_ebs"], rows)


def main():
    build_partners_goods()
    build_partners_services()
    build_products()
    build_ebops()
    build_price_groups()
    build_sg_activities()


if __name__ == "__main__":
    main()
