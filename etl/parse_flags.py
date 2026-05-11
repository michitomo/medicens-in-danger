"""Parse the flag lists: 不採算品再算定 (R6 PDF + R7 Excel), 基礎的医薬品 R7,
安定確保医薬品 (PDF).

Each parser yields tuples of join keys; we don't try to attach YJ here
because the source documents don't carry it. Join happens in build.py.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Iterable

from openpyxl import load_workbook

from normalize import nfkc, normalize_generic

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"


# ─────────────────────────────────────────────────────────────────────
# 不採算品再算定 R7 (Excel)
# Sheet 'R6別添２'  cols: No | 内注外区分 | 品名 | 成分 | 規格単位 | 会社名
# ─────────────────────────────────────────────────────────────────────
def parse_futasaisan_r7() -> list[dict]:
    path = RAW / "futasaisan_r7.xlsx"
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.active
        out: list[dict] = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i < 2:
                continue  # title + header
            dosage_form = nfkc(row[1])
            brand = nfkc(row[2])
            generic = nfkc(row[3])
            strength = nfkc(row[4])
            company = nfkc(row[5])
            if not brand or not dosage_form:
                continue
            out.append({
                "flag": "futasaisan_r7",
                "dosage_form": dosage_form,
                "brand_name": brand,
                "generic_name": generic,
                "strength": strength,
                "company": company,
            })
        return out
    finally:
        wb.close()


# ─────────────────────────────────────────────────────────────────────
# 基礎的医薬品 R7 (Excel)
# Sheet 'R6別添１'  cols: No | 区分 | 内注外区分 | 品名 | 成分 | 規格単位 | 会社名
# ─────────────────────────────────────────────────────────────────────
def parse_kisoteki_r7() -> list[dict]:
    path = RAW / "kisoteki_r7.xlsx"
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.active
        out: list[dict] = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i < 2:
                continue
            sub_kubun = nfkc(row[1])  # '不採算' / '長期' 等
            dosage_form = nfkc(row[2])
            brand = nfkc(row[3])
            generic = nfkc(row[4])
            strength = nfkc(row[5])
            company = nfkc(row[6])
            if not brand or not dosage_form:
                continue
            out.append({
                "flag": "kisoteki_r7",
                "kisoteki_subkubun": sub_kubun,
                "dosage_form": dosage_form,
                "brand_name": brand,
                "generic_name": generic,
                "strength": strength,
                "company": company,
            })
        return out
    finally:
        wb.close()


# ─────────────────────────────────────────────────────────────────────
# 不採算品再算定 R6 (PDF)
# pdftotext -layout output: each row roughly columnar but spacing varies.
# We look for lines beginning with a row number followed by 内用薬/注射薬/外用薬,
# then split by 2+ spaces.
# ─────────────────────────────────────────────────────────────────────
_PDF_ROW_RE = re.compile(
    r"^\s*(?:\d+|\s*)\s+(内用薬|注射薬|外用薬|歯科用薬剤)\s{1,}(.+?)\s{2,}(.+?)\s{2,}(.+?)\s{2,}(.+?)\s*$"
)


def parse_futasaisan_r6() -> list[dict]:
    pdf = RAW / "futasaisan_r6.pdf"
    txt = RAW / "futasaisan_r6.txt"
    if not txt.exists() or txt.stat().st_mtime < pdf.stat().st_mtime:
        subprocess.run(
            ["pdftotext", "-layout", str(pdf), str(txt)],
            check=True,
        )
    out: list[dict] = []
    for line in txt.read_text(encoding="utf-8").splitlines():
        if "別添" in line or "不採算品" in line:
            continue
        m = _PDF_ROW_RE.match(line)
        if not m:
            continue
        dosage_form, brand, generic, strength, company = (s.strip() for s in m.groups())
        out.append({
            "flag": "futasaisan_r6",
            "dosage_form": nfkc(dosage_form),
            "brand_name": nfkc(brand),
            "generic_name": nfkc(generic),
            "strength": nfkc(strength),
            "company": nfkc(company),
        })
    return out


# ─────────────────────────────────────────────────────────────────────
# 最低薬価品目 R7 (Excel)
# Sheet content cols: No | 内注外区分 | 品名 | 成分 | 剤形 | 規格 | 会社名
# (Same as futasaisan R7 plus an extra 剤形 column at index 4.)
# ─────────────────────────────────────────────────────────────────────
def parse_saitei_yakka_r7() -> list[dict]:
    path = RAW / "saitei_yakka_r7.xlsx"
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.active
        out: list[dict] = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i < 2:
                continue  # title + header
            dosage_form = nfkc(row[1])
            brand = nfkc(row[2])
            generic = nfkc(row[3])
            # row[4] is 剤形 ("錠"/"カプセル"/etc.); we don't use it for the join
            strength = nfkc(row[5]) if len(row) > 5 else ""
            company = nfkc(row[6]) if len(row) > 6 else ""
            if not brand or not dosage_form:
                continue
            out.append({
                "flag": "saitei_yakka_r7",
                "dosage_form": dosage_form,
                "brand_name": brand,
                "generic_name": generic,
                "strength": strength,
                "company": company,
            })
        return out
    finally:
        wb.close()


# ─────────────────────────────────────────────────────────────────────
# 経済安保 特定重要物資 (抗菌性物質製剤)
# Hard-coded from MHLW's 公表 page — only 4 成分 認定済 (R5.7.7 + R5.7.28).
# Updates should be infrequent; revisit when the MHLW page adds a 3rd 認定.
# Source page: https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryou/keizaianpo_koukinseizai.html
# ─────────────────────────────────────────────────────────────────────
def parse_keizai_anpo() -> list[dict]:
    # The keizai_anpo designation uses an order/salt notation that doesn't
    # exactly match yakka's. e.g. "ピペラシリンナトリウム・タゾバクタムナトリウム"
    # in the MHLW announcement maps to yakka's "タゾバクタム・ピペラシリン水和物".
    # We attach an `aliases` list for the yakka-generic-name matcher.
    return [
        # 第1号認定 (令和5年7月7日)
        {
            "flag": "keizai_anpo",
            "generic_name": "アンピシリンナトリウム・スルバクタムナトリウム",
            "aliases": ["スルバクタム・アンピシリン", "アンピシリン・スルバクタム"],
            "designation_no": 1,
            "designated_at": "2023-07-07",
            "authorized_companies": ["Meiji Seika ファルマ", "富士フイルム富山化学", "大塚化学"],
        },
        {
            "flag": "keizai_anpo",
            "generic_name": "ピペラシリンナトリウム・タゾバクタムナトリウム",
            "aliases": ["タゾバクタム・ピペラシリン水和物", "タゾバクタム・ピペラシリン"],
            "designation_no": 1,
            "designated_at": "2023-07-07",
            "authorized_companies": ["Meiji Seika ファルマ", "富士フイルム富山化学", "大塚化学"],
        },
        # 第2号認定 (令和5年7月28日)
        {
            "flag": "keizai_anpo",
            "generic_name": "セファゾリンナトリウム",
            "aliases": ["セファゾリンナトリウム水和物"],
            "designation_no": 2,
            "designated_at": "2023-07-28",
            "authorized_companies": ["シオノギファーマ", "Pharmira"],
        },
        {
            "flag": "keizai_anpo",
            "generic_name": "セフメタゾールナトリウム",
            "aliases": [],
            "designation_no": 2,
            "designated_at": "2023-07-28",
            "authorized_companies": ["シオノギファーマ", "Pharmira"],
        },
    ]


# ─────────────────────────────────────────────────────────────────────
# 安定確保医薬品 (PDF) — generic-name level, with category A/B/C.
# Format example:  "内   333 ワルファリンカリウム"
# Section headers:  "（１）...カテゴリＡ..."  /  "（２）...カテゴリＢ..."  /  ...
# ─────────────────────────────────────────────────────────────────────
_AK_SECTION_RE = re.compile(r"カテゴリ([ＡＢＣABC])")
_AK_ROW_RE = re.compile(r"^\s*(内|注|外)\s+(\d{3})\s+(.+?)\s*$")
_AK_FORM_MAP = {"内": "内用薬", "注": "注射薬", "外": "外用薬"}


def parse_antei_kakuho() -> list[dict]:
    pdf = RAW / "antei_kakuho.pdf"
    txt = RAW / "antei_kakuho.txt"
    if not txt.exists() or txt.stat().st_mtime < pdf.stat().st_mtime:
        subprocess.run(
            ["pdftotext", "-layout", str(pdf), str(txt)],
            check=True,
        )
    category = None
    out: list[dict] = []
    for line in txt.read_text(encoding="utf-8").splitlines():
        m = _AK_SECTION_RE.search(line)
        if m:
            c = m.group(1)
            # Map full-width ＡＢＣ to half-width
            category = {"Ａ": "A", "Ｂ": "B", "Ｃ": "C"}.get(c, c)
            continue
        m = _AK_ROW_RE.match(line)
        if not m and category:
            continue
        if m and category:
            form_char, yakkoubunrui, generic = m.groups()
            out.append({
                "flag": f"antei_kakuho_{category}",
                "category": category,
                "dosage_form": _AK_FORM_MAP[form_char],
                "yakkoubunrui_3": yakkoubunrui,
                "generic_name": nfkc(generic),
                "generic_name_normalized": normalize_generic(generic),
            })
    return out


# ─────────────────────────────────────────────────────────────────────
# 医療用医薬品供給状況報告 (月次 Excel)
# Sheet '供給状況一覧表'  cols (0-indexed):
#   [4]  ⑤YJコード
#   [5]  ⑥品名
#   [6]  ⑦製造販売業者名
#   [11] ⑫出荷対応の状況  ("①通常出荷" | "②限定出荷（自社の事情）" | "③限定出荷（他社品の影響）" | "④限定出荷（その他）" | "⑤供給停止")
#   [13] ⑭限定出荷/供給停止の理由
#   [14] ⑮解除・解消見込み
#
# Returns one record per row; status mapped to "limited" | "stopped".
# Rows with "①通常出荷" are excluded — only shortage rows are returned.
# ─────────────────────────────────────────────────────────────────────
_SUPPLY_STATUS_MAP: dict[str, str] = {
    "②限定出荷（自社の事情）":   "limited",
    "③限定出荷（他社品の影響）": "limited",
    "④限定出荷（その他）":      "limited",
    "⑤供給停止":               "stopped",
}


def parse_kyokyu_jokyo() -> list[dict]:
    path = RAW / "kyokyu_jokyo.xlsx"
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.active
        out: list[dict] = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i < 2:
                continue  # title + header
            if not row[4]:
                continue  # YJコードなし（薬価未収載品等）
            # Do NOT apply nfkc to the status cell — NFKC converts circled
            # digits (①②…) to plain ASCII digits and breaks map lookups.
            status_raw = str(row[11]).strip() if row[11] else ""
            status = _SUPPLY_STATUS_MAP.get(status_raw)
            if status is None:
                continue  # 通常出荷 or 未記載はスキップ
            out.append({
                "yj_code":    nfkc(row[4]),
                "brand_name": nfkc(row[5]) if row[5] else "",
                "company":    nfkc(row[6]) if row[6] else "",
                "supply_status": status,
                "supply_status_raw": status_raw,
                "reason":     nfkc(row[13]) if row[13] else "",
                "resolution": nfkc(row[14]) if row[14] else "",
            })
        return out
    finally:
        wb.close()


if __name__ == "__main__":
    r6 = parse_futasaisan_r6()
    r7 = parse_futasaisan_r7()
    kis = parse_kisoteki_r7()
    saitei = parse_saitei_yakka_r7()
    ak = parse_antei_kakuho()
    anpo = parse_keizai_anpo()
    kyokyu = parse_kyokyu_jokyo()
    print(f"futasaisan R6   : {len(r6)} rows; sample: {r6[0] if r6 else None}")
    print(f"futasaisan R7   : {len(r7)} rows; sample: {r7[0] if r7 else None}")
    print(f"kisoteki   R7   : {len(kis)} rows; sample: {kis[0] if kis else None}")
    print(f"saitei_yakka R7 : {len(saitei)} rows; sample: {saitei[0] if saitei else None}")
    print(f"antei_kakuho    : {len(ak)} rows; sample: {ak[0] if ak else None}")
    print(f"keizai_anpo     : {len(anpo)} rows; sample: {anpo[0] if anpo else None}")
    print(f"kyokyu_jokyo    : {len(kyokyu)} rows; sample: {kyokyu[0] if kyokyu else None}")
    # Category breakdown
    from collections import Counter
    print(f"  AK by category: {Counter(r['category'] for r in ak)}")
