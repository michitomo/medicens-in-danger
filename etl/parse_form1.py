"""Parse MHLW 安定供給ガイドライン 様式1 Excel files.

Column names are detected by scanning the first 20 rows for keyword matches.
Requires at least a brand-name column and one country column to be found.

Output records are compatible with parse_jga.py, plus two new fields:
  manufacturer: str         # 製剤製造業者名 (empty string if not disclosed)
  disclosure_type: "form1"  # always "form1"
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
FORM1_DIR = ROOT / "data" / "raw" / "form1"

# Import country tools from parse_jga so normalization stays consistent.
from parse_jga import COUNTRY_MAP, split_countries, canon_country
from normalize import nfkc


# ── Column header keyword patterns (order matters: more specific first) ──
_COL_PATTERNS: list[tuple[str, re.Pattern]] = [
    # 薬価基準収載医薬品コード must be checked before YJコード — it matches yakka's yj_code.
    # YJコード in form1 uses a different numbering scheme and will NOT match yakka.
    ("yj",           re.compile(r"薬価基準収載|薬価コード|識別コード|品目コード|YJコード|YJ")),
    ("brand",        re.compile(r"販売名|品名(?!コード)|製品名|商品名")),
    ("generic",      re.compile(r"一般名|成分名|有効成分")),
    ("mah",          re.compile(r"製造販売業者|販売業者")),
    ("manufacturer", re.compile(r"製剤製造業者|製造業者|委託製造")),
    ("country",      re.compile(r"原薬.*製造国|製造国|原産国|仕入先.*国|供給源.*国")),
]

_YJ_RE = re.compile(r"^\d{7}[A-Za-z]\d{4}$")  # e.g. 2646713M1268
_FINAL_PURIF_RE = re.compile(r"[（(]最終精製[：:]\s*(.+?)[)）]")


def _cell_str(cell) -> str:
    v = cell.value
    if v is None:
        return ""
    return nfkc(str(v))


def _detect_header(ws) -> tuple[int, dict[str, list[int]]] | None:
    """Return (header_row_idx, col_map) for the first valid header row, or None.

    col_map values are lists because "country" can span multiple columns.

    Merged-cell correction: some templates merge the country column header cell
    across two columns (e.g., header text is in col N but data lands in col N-1).
    We verify each detected country column index against the first data row and
    shift left by 1 if needed.
    """
    for row_idx, row in enumerate(ws.iter_rows(max_row=20)):
        texts = [_cell_str(c) for c in row]
        col_map: dict[str, list[int]] = {}
        matched: set[int] = set()
        for col_idx, text in enumerate(texts):
            if not text:
                continue
            for col_type, pat in _COL_PATTERNS:
                if pat.search(text) and col_idx not in matched:
                    col_map.setdefault(col_type, []).append(col_idx)
                    matched.add(col_idx)
                    break
        if "brand" in col_map and "country" in col_map:
            # Verify country column(s) against first data row.
            # openpyxl iter_rows is 1-indexed; header is at (row_idx+1), data starts at row_idx+2.
            data_rows = list(ws.iter_rows(min_row=row_idx + 2, max_row=row_idx + 4))
            if data_rows:
                first_data = [_cell_str(c) for c in data_rows[0]]
                adjusted: list[int] = []
                for cc in col_map["country"]:
                    val = first_data[cc] if cc < len(first_data) else ""
                    if val:
                        adjusted.append(cc)
                    elif cc > 0:
                        prev_val = first_data[cc - 1] if (cc - 1) < len(first_data) else ""
                        if prev_val:
                            adjusted.append(cc - 1)
                if adjusted:
                    col_map["country"] = adjusted
            return row_idx, col_map
    return None


def _infer_date(path: Path) -> str:
    dt = datetime.fromtimestamp(path.stat().st_mtime)
    return dt.strftime("%Y-%m")


def parse_file(path: Path, company: str, source_url: str) -> list[dict]:
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception as e:
        print(f"  WARN form1: cannot open {path.name}: {e}")
        return []

    out: list[dict] = []
    disclosed_at = _infer_date(path)

    try:
        for ws in wb.worksheets:
            result = _detect_header(ws)
            if result is None:
                continue

            header_row_idx, col_map = result
            brand_col   = col_map["brand"][0]
            yj_col      = col_map.get("yj", [None])[0]
            generic_col = col_map.get("generic", [None])[0]
            mah_col     = col_map.get("mah", [None])[0]
            mfr_col     = col_map.get("manufacturer", [None])[0]
            country_cols = col_map.get("country", [])

            for row in ws.iter_rows(min_row=header_row_idx + 2):
                cells = list(row)

                brand = _cell_str(cells[brand_col]) if brand_col < len(cells) else ""
                if not brand:
                    continue

                yj: str | None = None
                if yj_col is not None and yj_col < len(cells):
                    raw = _cell_str(cells[yj_col]).replace("-", "").replace("ー", "")
                    if _YJ_RE.match(raw):
                        yj = raw

                generic = _cell_str(cells[generic_col]) if (generic_col is not None and generic_col < len(cells)) else ""
                mah     = _cell_str(cells[mah_col])     if (mah_col is not None     and mah_col < len(cells))     else ""
                mfr     = _cell_str(cells[mfr_col])     if (mfr_col is not None     and mfr_col < len(cells))     else ""

                raw_parts = [
                    _cell_str(cells[cc])
                    for cc in country_cols
                    if cc < len(cells) and _cell_str(cells[cc])
                ]
                if not raw_parts:
                    continue

                combined = " ".join(raw_parts)

                # "非公表" means the company chose not to disclose the country.
                # Record the entry with an empty country list + a note, rather than dropping.
                if re.search(r"非公表|不明|未定", combined):
                    out.append({
                        "company":          mah or company,
                        "yj_code":          yj,
                        "brand_name":       brand,
                        "generic_name":     generic,
                        "countries":        [],
                        "country_iso":      [],
                        "notes":            ["原薬製造国：非公表"],
                        "source_url":       source_url,
                        "disclosed_at":     disclosed_at,
                        "manufacturer":     mfr,
                        "disclosure_type":  "form1",
                    })
                    continue

                country_tuples = split_countries(combined)
                if not country_tuples:
                    continue

                notes: list[str] = []
                for f in _FINAL_PURIF_RE.findall(combined):
                    c = canon_country(f)
                    if c:
                        notes.append(
                            f"国内最終精製: {c[0]}" if c[1] == "JP" else f"最終精製: {c[0]}"
                        )

                out.append({
                    "company":          mah or company,
                    "yj_code":          yj,
                    "brand_name":       brand,
                    "generic_name":     generic,
                    "countries":        [c[0] for c in country_tuples],
                    "country_iso":      [c[1] for c in country_tuples],
                    "notes":            notes,
                    "source_url":       source_url,
                    "disclosed_at":     disclosed_at,
                    "manufacturer":     mfr,
                    "disclosure_type":  "form1",
                })

            break  # use first sheet with a valid header

    finally:
        wb.close()

    return out


def parse_all() -> list[dict]:
    index_path = FORM1_DIR / "_index.json"
    if not index_path.exists():
        print("  form1: _index.json not found — skipping")
        return []

    index: list[dict] = json.loads(index_path.read_text("utf-8"))
    out: list[dict] = []

    for entry in index:
        local = entry.get("form1_local")
        if not local:
            continue
        path = FORM1_DIR / local
        if not path.exists():
            continue
        rows = parse_file(path, entry["company"], entry.get("form1_url", ""))
        print(f"  form1 {entry['company']}: {len(rows)} rows")
        out.extend(rows)

    return out


if __name__ == "__main__":
    rows = parse_all()
    print(f"\nTOTAL form1 rows: {len(rows)}")
    for r in rows[:3]:
        print(" ", r)
