"""Parse 薬価基準収載品目リスト (4 Excel files: 内用/注射/外用/歯科).

Output: list of dict drug records keyed by YJ code (12-digit).
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from openpyxl import load_workbook

from normalize import nfkc

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"

FILES = [
    RAW / "yakka_naiyo.xlsx",
    RAW / "yakka_chusha.xlsx",
    RAW / "yakka_gaiyo.xlsx",
    RAW / "yakka_shika.xlsx",
]

# Column indices (zero-based) in the ＨＰ用 sheet
COL_KUBUN = 0          # 区分 (内用薬/注射薬/外用薬/歯科用薬剤)
COL_YJ = 1             # 薬価基準収載医薬品コード
COL_GENERIC = 2        # 成分名
COL_STRENGTH = 3       # 規格
COL_KYOKU = 4          # 局 (日本薬局方)
COL_NARCOTIC = 5       # 麻/毒/向 等
COL_NOTE_MARK = 6      # ※ 等
COL_BRAND = 7          # 品名
COL_MAKER = 8          # メーカー名
COL_GE_BONUS = 9       # 加算対象後発品マーカー (★ 等)
COL_INNOVATOR = 10     # 先発医薬品 (先発品/局方 等)
COL_HAS_GE = 11        # 同一剤形・規格の後発医薬品がある先発医薬品 (◇)
COL_PRICE = 12         # 薬価
COL_EXPIRY = 13        # 経過措置による使用期限
COL_REMARK = 14        # 備考


def parse_file(path: Path) -> Iterable[dict]:
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb["ＨＰ用"]
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i == 0:
                continue  # header
            if row[COL_YJ] is None:
                continue
            yj = nfkc(row[COL_YJ])
            if not yj or not yj[0].isdigit():
                continue
            yield {
                "yj_code": yj,
                "dosage_form": nfkc(row[COL_KUBUN]),
                "generic_name": nfkc(row[COL_GENERIC]),
                "strength": nfkc(row[COL_STRENGTH]),
                "brand_name": nfkc(row[COL_BRAND]),
                "company": nfkc(row[COL_MAKER]),
                "is_jp_pharmacopoeia": nfkc(row[COL_KYOKU]) == "局",
                "is_innovator": nfkc(row[COL_INNOVATOR]) == "先発品",
                "is_generic_bonus": bool(nfkc(row[COL_GE_BONUS])),
                "has_generic": bool(nfkc(row[COL_HAS_GE])),
                "nhi_price": _to_float(row[COL_PRICE]),
                "expiry": nfkc(row[COL_EXPIRY]),
                "remark": nfkc(row[COL_REMARK]),
            }
    finally:
        wb.close()


def _to_float(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_all() -> list[dict]:
    rows: list[dict] = []
    for p in FILES:
        n0 = len(rows)
        rows.extend(parse_file(p))
        print(f"  {p.name}: +{len(rows) - n0} rows")
    return rows


if __name__ == "__main__":
    rows = parse_all()
    print(f"\nTOTAL: {len(rows)} drug entries")
    print(f"Sample: {rows[0]}")
