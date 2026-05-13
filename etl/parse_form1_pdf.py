"""Parse MHLW 安定供給ガイドライン 様式1 PDF files produced by pdftotext -layout.

Primary extraction uses the 製造形態 field (①②③...) as a positional anchor:
  everything before the anchor → YJ code / brand / MAH / maker
  first 2+-space-delimited token after the anchor → 原薬製造国

Visual-width column detection (from the header row) is kept as a fallback for
PDFs that omit the 製造形態 column.

Output records are compatible with parse_form1.py.
"""
from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORM1_DIR = ROOT / "data" / "raw" / "form1"
INDEX_PATH = ROOT / "etl" / "form1_index.json"

from parse_jga import split_countries, canon_country
from normalize import nfkc

import unicodedata

_YJ_RE = re.compile(r"\d{7}[A-Za-z]\d{4}")
_YJ_FULL_RE = re.compile(r"^\d{7}[A-Za-z]\d{4}$")  # entire field is a YJ code
_FINAL_PURIF_RE = re.compile(r"[（(]最終精製[：:]\s*(.+?)[)）]")

# 製造形態: circle-numbered field that immediately precedes 原薬製造国.
# Matches ①全て自社製造, ②全て委託, ③包装等のみ自社, etc.
_SEIZO_KEITAI_RE = re.compile(r"[①②③④⑤⑥⑦⑧][^\s]*(?:\s[^\s①-⑨]+)?")

# Drug category values in the 薬剤区分 column (common values in MHLW template)
_DRUG_CATEGORIES = frozenset(
    {"注射薬", "内用薬", "外用薬", "歯科用薬剤", "体外診断用医薬品", "眼科用薬", "医療用ガス"}
)

# Column header keywords — used only for the visual-width country fallback
_COL_KW: list[tuple[str, re.Pattern]] = [
    ("country", re.compile(r"原薬.*製造国|製造国|原産国")),
]


# ── Visual-width helpers (country fallback only) ─────────────────────────────

def _vwidth(ch: str) -> int:
    eaw = unicodedata.east_asian_width(ch)
    return 2 if eaw in ("W", "F") else 1


def _visual_pos(s: str, char_idx: int) -> int:
    return sum(_vwidth(c) for c in s[:char_idx])


def _char_at_visual(s: str, vis_x: int, vis_width: int = 80) -> str:
    cur_vis = 0
    start_char = None
    for i, ch in enumerate(s):
        w = _vwidth(ch)
        if cur_vis >= vis_x and start_char is None:
            start_char = i
        if start_char is not None and cur_vis >= vis_x + vis_width:
            chunk = s[start_char:i]
            break
        cur_vis += w
    else:
        chunk = s[start_char:] if start_char is not None else ""
    m = re.match(r"(\S.*?)(?:\s{2,}|$)", chunk)
    return nfkc(m.group(1).strip()) if m else ""


def _country_col_pos(header_line: str) -> int | None:
    """Return visual x-position of the country column header, or None."""
    for _, pat in _COL_KW:
        m = pat.search(header_line)
        if m:
            return _visual_pos(header_line, m.start())
    return None


# ── PDF text extraction ──────────────────────────────────────────────────────

def _pdftotext(path: Path) -> str:
    txt = path.with_suffix(".txt")
    if not txt.exists() or txt.stat().st_mtime < path.stat().st_mtime:
        r = subprocess.run(
            ["pdftotext", "-layout", str(path), str(txt)],
            capture_output=True,
        )
        if r.returncode != 0:
            return ""
    return txt.read_text(encoding="utf-8", errors="replace")


# ── Line classifiers ─────────────────────────────────────────────────────────

def _is_header_line(line: str) -> bool:
    return bool(
        re.search(r"原薬.*製造国|製造国|原産国", line)
        and re.search(r"品名|販売名|製品名", line)
    )


def _is_data_line(line: str) -> bool:
    return bool(_YJ_RE.search(line))


def _split_fields(text: str) -> list[str]:
    parts = re.split(r"\s{2,}", text.strip())
    return [p.strip() for p in parts if p.strip()]


# ── Anchor-based extraction ──────────────────────────────────────────────────

def _country_by_anchor(line: str) -> str:
    """Return country field text using 製造形態 (①②...) as positional anchor."""
    m = _SEIZO_KEITAI_RE.search(line)
    if not m:
        return ""
    after = line[m.end():]
    cm = re.match(r"\s{2,}(\S.*?)(?:\s{2,}|$)", after)
    return nfkc(cm.group(1).strip()) if cm else ""


def _parse_before_anchor(line: str) -> tuple[str | None, str, str]:
    """Return (yj, brand, mah) from the portion before the 製造形態 anchor.

    Standard MHLW template column order before anchor:
      [薬剤区分]  [薬価コード]  [YJコード]?  [製造販売業者]  [品名]  [規格...]

    Strategy:
    - Skip known drug-category values (注射薬, 内用薬, …)
    - Skip all standalone YJ-code fields; keep first as yj
    - Remaining clean[0] = MAH, clean[1] = brand
    """
    m_anchor = _SEIZO_KEITAI_RE.search(line)
    before = line[: m_anchor.start()].strip() if m_anchor else line.strip()
    fields = _split_fields(before)

    yj: str | None = None
    clean: list[str] = []
    for f in fields:
        if re.match(r"^\d{1,3}$", f):  # bare row number
            continue
        if nfkc(f) in _DRUG_CATEGORIES:  # 薬剤区分 column (normalize CJK radicals)
            continue
        if _YJ_FULL_RE.match(f):  # standalone YJ / 薬価コード field
            if yj is None:
                yj = f
            continue  # always skip, even duplicates
        clean.append(f)

    mah   = clean[0] if clean else ""
    brand = clean[1] if len(clean) > 1 else ""
    return yj, brand, mah


# ── Main parser ──────────────────────────────────────────────────────────────

def parse_file(path: Path, company: str, source_url: str) -> list[dict]:
    text = _pdftotext(path)
    if not text:
        return []

    out: list[dict] = []
    disclosed_at = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m")
    country_col_x: int | None = None
    in_table = False

    for line in text.splitlines():
        # Reset on new 【様式 block
        if re.search(r"【様式", line):
            in_table = False
            country_col_x = None
            continue

        # Detect table start from header row (even mid-file for multi-section PDFs)
        if _is_header_line(line):
            country_col_x = _country_col_pos(line)
            in_table = country_col_x is not None
            continue

        if not in_table:
            continue

        if not _is_data_line(line):
            continue

        # Country: anchor (製造形態 ①②...) first — reliable regardless of column layout.
        country_field = _country_by_anchor(line)
        if not country_field and country_col_x is not None:
            country_field = _char_at_visual(line, country_col_x)

        if not country_field:
            continue

        # YJ / brand / MAH: anchor-based extraction handles all MHLW template variants.
        yj, brand, mah = _parse_before_anchor(line)

        # Fall back YJ to first match anywhere in line
        if yj is None:
            yj_m = _YJ_RE.search(line)
            yj = yj_m.group(0) if yj_m else None

        if not brand and not yj:
            continue

        # ── 非公表 ───────────────────────────────────────────────────────
        if re.search(r"非公表|不明|未定", country_field):
            out.append({
                "company":         mah or company,
                "yj_code":         yj,
                "brand_name":      brand,
                "generic_name":    "",
                "countries":       [],
                "country_iso":     [],
                "notes":           ["原薬製造国：非公表"],
                "source_url":      source_url,
                "disclosed_at":    disclosed_at,
                "manufacturer":    "",
                "disclosure_type": "form1_pdf",
            })
            continue

        # ── (最終精製: X) notes ──────────────────────────────────────────
        notes: list[str] = []
        for f in _FINAL_PURIF_RE.findall(country_field):
            c = canon_country(f)
            if c:
                notes.append(
                    f"国内最終精製: {c[0]}" if c[1] == "JP" else f"最終精製: {c[0]}"
                )

        country_tuples = split_countries(country_field)
        if not country_tuples:
            continue

        out.append({
            "company":         mah or company,
            "yj_code":         yj,
            "brand_name":      brand,
            "generic_name":    "",
            "countries":       [c[0] for c in country_tuples],
            "country_iso":     [c[1] for c in country_tuples],
            "notes":           notes,
            "source_url":      source_url,
            "disclosed_at":    disclosed_at,
            "manufacturer":    "",
            "disclosure_type": "form1_pdf",
        })

    return out


def parse_all() -> list[dict]:
    if not INDEX_PATH.exists():
        print("  form1_pdf: form1_index.json not found — skipping")
        return []

    index: list[dict] = json.loads(INDEX_PATH.read_text("utf-8"))
    out: list[dict] = []

    for entry in index:
        local = entry.get("form1_pdf_local")
        if not local:
            continue
        path = FORM1_DIR / local
        if not path.exists():
            continue
        rows = parse_file(path, entry["company"], entry.get("form1_pdf_url", ""))
        print(f"  form1_pdf {entry['company']}: {len(rows)} rows")
        out.extend(rows)

    return out


if __name__ == "__main__":
    rows = parse_all()
    print(f"\nTOTAL form1_pdf rows: {len(rows)}")
    for r in rows[:5]:
        print(" ", r)
