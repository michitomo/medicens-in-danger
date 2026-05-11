"""Parse JGA member companies' self-disclosed API country-of-origin tables.

Currently covers 5 companies whose data is publicly downloadable:
- 沢井製薬       (xlsx with YJ code column — direct join)
- 高田製薬       (3-column PDF: 製品名 / 原薬名 / 原産国)
- 鶴原製薬       (3-column PDF)
- 全星薬品工業   (PDF with up to 3 country columns)
- キョーリンリメディオ (PDF with compound country strings)

Each parser yields records of the form:
  {
    company: str,            # company name (the disclosing manufacturer)
    yj_code: str | None,     # if the source provides it (sawai only)
    brand_name: str,         # 販売名 from the source (raw, post-NFKC)
    generic_name: str,       # 原薬名 / 一般名
    countries: list[str],    # one or more country names, normalized
    source_url: str,         # primary citation
    disclosed_at: str,       # ISO date "YYYY-MM" inferred from each doc
  }
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from openpyxl import load_workbook

from normalize import nfkc

ROOT = Path(__file__).resolve().parents[1]
JGA = ROOT / "data" / "raw" / "jga"

# Country-name canonicalization. Maps any free-text country mention to a
# canonical Japanese name + ISO 3166-1 alpha-2 code.
COUNTRY_MAP: dict[str, tuple[str, str]] = {
    "日本": ("日本", "JP"),
    "国内": ("日本", "JP"),
    "JAPAN": ("日本", "JP"),
    "中国": ("中国", "CN"),
    "中華人民共和国": ("中国", "CN"),
    "CHINA": ("中国", "CN"),
    "韓国": ("韓国", "KR"),
    "大韓民国": ("韓国", "KR"),
    "KOREA": ("韓国", "KR"),
    "インド": ("インド", "IN"),
    "INDIA": ("インド", "IN"),
    "イタリア": ("イタリア", "IT"),
    "ITALY": ("イタリア", "IT"),
    "スペイン": ("スペイン", "ES"),
    "SPAIN": ("スペイン", "ES"),
    "フランス": ("フランス", "FR"),
    "ドイツ": ("ドイツ", "DE"),
    "GERMANY": ("ドイツ", "DE"),
    "アメリカ": ("アメリカ", "US"),
    "米国": ("アメリカ", "US"),
    "アメリカ合衆国": ("アメリカ", "US"),
    "USA": ("アメリカ", "US"),
    "イギリス": ("イギリス", "GB"),
    "英国": ("イギリス", "GB"),
    "UK": ("イギリス", "GB"),
    "スイス": ("スイス", "CH"),
    "オランダ": ("オランダ", "NL"),
    "ベルギー": ("ベルギー", "BE"),
    "アイルランド": ("アイルランド", "IE"),
    "オーストリア": ("オーストリア", "AT"),
    "ハンガリー": ("ハンガリー", "HU"),
    "ポーランド": ("ポーランド", "PL"),
    "チェコ": ("チェコ", "CZ"),
    "イスラエル": ("イスラエル", "IL"),
    "シンガポール": ("シンガポール", "SG"),
    "台湾": ("台湾", "TW"),
    "ベトナム": ("ベトナム", "VN"),
    "タイ": ("タイ", "TH"),
    "メキシコ": ("メキシコ", "MX"),
    "カナダ": ("カナダ", "CA"),
    "ブラジル": ("ブラジル", "BR"),
    "アルゼンチン": ("アルゼンチン", "AR"),
    "オーストラリア": ("オーストラリア", "AU"),
    "ニュージーランド": ("ニュージーランド", "NZ"),
    "ロシア": ("ロシア", "RU"),
    "ウクライナ": ("ウクライナ", "UA"),
    "トルコ": ("トルコ", "TR"),
    "デンマーク": ("デンマーク", "DK"),
    "スウェーデン": ("スウェーデン", "SE"),
    "ノルウェー": ("ノルウェー", "NO"),
    "フィンランド": ("フィンランド", "FI"),
    "ポルトガル": ("ポルトガル", "PT"),
    "ギリシャ": ("ギリシャ", "GR"),
    "ルーマニア": ("ルーマニア", "RO"),
    "スロベニア": ("スロベニア", "SI"),
    "クロアチア": ("クロアチア", "HR"),
    "ヨルダン": ("ヨルダン", "JO"),
    "南アフリカ": ("南アフリカ", "ZA"),
    "マレーシア": ("マレーシア", "MY"),
    "インドネシア": ("インドネシア", "ID"),
    "プエルトリコ": ("プエルトリコ", "PR"),
}


def canon_country(s: str) -> tuple[str, str] | None:
    """Map a free-text country name to (canonical_jp, iso2). Returns None if
    unrecognized; the raw string is preserved separately for review."""
    s = nfkc(s).strip().rstrip("、,")
    if not s:
        return None
    if s in COUNTRY_MAP:
        return COUNTRY_MAP[s]
    # Try a prefix lookup (e.g. "中華人民共和国（最終精製：日本）" → "中華人民共和国")
    for key in COUNTRY_MAP:
        if s.startswith(key):
            return COUNTRY_MAP[key]
    return None


_PAREN_RE = re.compile(r"[（(].*?[)）]")


def split_countries(field: str) -> list[tuple[str, str]]:
    """Split a multi-country string into canonical countries."""
    field = nfkc(field)
    # Drop parenthetical comments like "(最終精製：日本)" — but ALSO keep their
    # countries: callers handle the inner Japan separately when needed.
    field = _PAREN_RE.sub(" ", field)
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for tok in re.split(r"[、,／/\s]+", field):
        tok = tok.strip()
        if not tok:
            continue
        c = canon_country(tok)
        if c and c[1] not in seen:
            out.append(c)
            seen.add(c[1])
    return out


def _pdftotext(path: Path) -> str:
    txt = path.with_suffix(".txt")
    if not txt.exists() or txt.stat().st_mtime < path.stat().st_mtime:
        subprocess.run(["pdftotext", "-layout", str(path), str(txt)], check=True)
    return txt.read_text(encoding="utf-8")


# ─────────────────────────────────────────────────────────────────────
# Per-company parsers
# ─────────────────────────────────────────────────────────────────────
def parse_sawai() -> list[dict]:
    """沢井製薬 (xlsx). The only one of the five that gives us a YJ code."""
    path = JGA / "sawai.xlsx"
    wb = load_workbook(path, read_only=True, data_only=True)
    out: list[dict] = []
    try:
        ws = wb.active
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i < 4:
                continue
            yj = nfkc(row[2]) if row[2] else ""
            if not yj or not yj[:1].isdigit():
                continue
            brand = nfkc(row[4])
            countries: list[tuple[str, str]] = []
            seen: set[str] = set()
            for col in (8, 9, 10):
                if col >= len(row):
                    break
                v = nfkc(row[col]) if row[col] else ""
                if not v:
                    continue
                c = canon_country(v)
                if c and c[1] not in seen:
                    countries.append(c)
                    seen.add(c[1])
            if not countries:
                continue
            out.append({
                "company": "沢井製薬",
                "yj_code": yj,
                "brand_name": brand,
                "generic_name": "",
                "countries": [c[0] for c in countries],
                "country_iso": [c[1] for c in countries],
                "notes": [],
                "source_url": "https://med.sawai.co.jp/pdf/announce/announce06.pdf",
                "disclosed_at": "2026-04",
            })
    finally:
        wb.close()
    return out


_TAKATA_RE = re.compile(r"^(\S.*?)\s{2,}(\S.*?)\s{2,}(\S.+?)\s*$")


def parse_takata() -> list[dict]:
    """高田製薬 (PDF). Three columns: 製品名 / 原薬名 / 原産国."""
    text = _pdftotext(JGA / "takata.pdf")
    out: list[dict] = []
    for line in text.splitlines():
        line = line.rstrip()
        if not line or "製品名" in line or "原薬製造国" in line or "GJ-" in line:
            continue
        m = _TAKATA_RE.match(line)
        if not m:
            continue
        brand, generic, country = m.groups()
        countries = split_countries(country)
        if not countries:
            continue
        out.append({
            "company": "高田製薬",
            "yj_code": None,
            "brand_name": nfkc(brand),
            "generic_name": nfkc(generic),
            "countries": [c[0] for c in countries],
            "country_iso": [c[1] for c in countries],
            "notes": [],
            "source_url": "https://www.takata-seiyaku.co.jp/medical/hs6nik000000fs94-att/genyaku.pdf",
            "disclosed_at": "2025-12",
        })
    return out


def parse_tsuruhara() -> list[dict]:
    """鶴原製薬 (PDF). Same 3-column shape as 高田."""
    text = _pdftotext(JGA / "tsuruhara.pdf")
    out: list[dict] = []
    for line in text.splitlines():
        line = line.rstrip()
        if not line or "製品名" in line or "鶴原" in line and "株式会社" in line:
            continue
        m = _TAKATA_RE.match(line)
        if not m:
            continue
        brand, generic, country = m.groups()
        countries = split_countries(country)
        if not countries:
            continue
        out.append({
            "company": "鶴原製薬",
            "yj_code": None,
            "brand_name": nfkc(brand),
            "generic_name": nfkc(generic),
            "countries": [c[0] for c in countries],
            "country_iso": [c[1] for c in countries],
            "notes": [],
            "source_url": "http://www.tsuruhara-seiyaku.co.jp/medical/member/products/genyaku2019.pdf",
            "disclosed_at": "2022-03",
        })
    return out


# 全星: 製品名 [≥2 spaces] 原薬名 [≥2 spaces] (country1 [≥2 spaces] country2 [≥2 spaces] country3)?
_ZENSEI_RE = re.compile(r"^(\S.*?)\s{2,}(\S.*?)\s{2,}(.+)$")


def parse_zensei() -> list[dict]:
    """全星薬品工業 (PDF). Up to 3 country columns."""
    text = _pdftotext(JGA / "zensei.pdf")
    out: list[dict] = []
    for line in text.splitlines():
        line = line.rstrip()
        if not line or "品" == line.strip() or "全星薬品" in line or "原薬製造国" in line:
            continue
        m = _ZENSEI_RE.match(line)
        if not m:
            continue
        brand, generic, country_field = m.groups()
        # country_field may contain 1-3 countries separated by spaces
        countries = split_countries(country_field)
        if not countries:
            continue
        out.append({
            "company": "全星薬品工業",
            "yj_code": None,
            "brand_name": nfkc(brand),
            "generic_name": nfkc(generic),
            "countries": [c[0] for c in countries],
            "country_iso": [c[1] for c in countries],
            "notes": [],
            "source_url": "https://zensei-med.jp/pharmaceutical/report/seizokoku.pdf",
            "disclosed_at": "2024-06",
        })
    return out


def parse_kyorin() -> list[dict]:
    """キョーリンリメディオ (PDF). The country field can carry
    "(最終精製：日本)" — meaning the API substance was made abroad and
    only its FINAL purification happened in Japan. Per the MHLW survey
    (R3 fiscal year), this is supply-chain category ③ (粗品/最終品輸入＋
    国内精製・加工) and is *not* true 国産. We therefore exclude such
    "Japan" mentions from the main country list and surface them as a
    note instead."""
    text = _pdftotext(JGA / "kyorin.pdf")
    out: list[dict] = []
    for line in text.splitlines():
        line = line.rstrip()
        if not line or "製品名" in line or "原薬製造国" in line.strip()[:8]:
            continue
        # Skip section / page headers
        if line.startswith("注）") or line.startswith("更新日"):
            continue
        m = _ZENSEI_RE.match(line)
        if not m:
            continue
        brand, generic, country_field = m.groups()
        # Capture any (最終精製：X) annotation BEFORE removing parens.
        finals = re.findall(r"[（(]最終精製[：:]\s*(.+?)[)）]", country_field)
        countries = split_countries(country_field)
        notes: list[str] = []
        for f in finals:
            c = canon_country(f)
            if c:
                notes.append(f"国内最終精製: {c[0]}" if c[1] == "JP" else f"最終精製: {c[0]}")
        if not countries:
            continue
        out.append({
            "company": "キョーリンリメディオ",
            "yj_code": None,
            "brand_name": nfkc(brand),
            "generic_name": nfkc(generic),
            "countries": [c[0] for c in countries],
            "country_iso": [c[1] for c in countries],
            "notes": notes,
            "source_url": "https://www.med.kyorin-rmd.com/products-doc/genyaku.pdf",
            "disclosed_at": "2024-04",
        })
    return out


PARSERS = [
    ("沢井製薬", parse_sawai),
    ("高田製薬", parse_takata),
    ("鶴原製薬", parse_tsuruhara),
    ("全星薬品工業", parse_zensei),
    ("キョーリンリメディオ", parse_kyorin),
]


def parse_all() -> list[dict]:
    out: list[dict] = []
    for name, fn in PARSERS:
        rows = fn()
        print(f"  JGA {name}: {len(rows)} rows")
        out.extend(rows)
    return out


if __name__ == "__main__":
    rows = parse_all()
    print(f"\nTOTAL JGA rows: {len(rows)}")
    for r in rows[:5]:
        print(" ", r)
