"""Download raw open data from MHLW and JGA member companies.

Idempotent: skips files that already exist locally unless --force is given.
JGA sources need a browser-like User-Agent and sometimes a 医療関係者 cookie.
form1 sources are scraped from the MHLW index page (02_00001.html).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
JGA_DIR = RAW / "jga"
FORM1_DIR = RAW / "form1"
INDEX_PATH = ROOT / "etl" / "form1_index.json"

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

SOURCES: dict[str, str] = {
    # 薬価基準収載品目リスト (令和8年3月18日適用)
    "yakka_naiyo.xlsx":  "https://www.mhlw.go.jp/topics/2025/04/xls/tp20260318-01_01.xlsx",
    "yakka_chusha.xlsx": "https://www.mhlw.go.jp/topics/2025/04/xls/tp20260318-01_02.xlsx",
    "yakka_gaiyo.xlsx":  "https://www.mhlw.go.jp/topics/2025/04/xls/tp20260318-01_03.xlsx",
    "yakka_shika.xlsx":  "https://www.mhlw.go.jp/topics/2025/04/xls/tp20250613-01_04.xlsx",

    # 令和7年度 薬価改定 別添 (中医協 / 厚労省)
    "futasaisan_r7.xlsx":   "https://www.mhlw.go.jp/content/12404000/001429317.xlsx",
    "kisoteki_r7.xlsx":     "https://www.mhlw.go.jp/content/12404000/001429314.xlsx",
    "saitei_yakka_r7.xlsx": "https://www.mhlw.go.jp/content/12404000/001429348.xlsx",

    # 令和6年度 不採算品再算定 (PDF, 1943品目特例)
    "futasaisan_r6.pdf": "https://www.mhlw.go.jp/content/12404000/001218699.pdf",

    # 安定確保医薬品 (R3.10.1 修正版, 506成分)
    "antei_kakuho.pdf": "https://www.mhlw.go.jp/content/10807000/000785498.pdf",

    # 医療用医薬品供給状況 (月次 Excel, 全16,000品目超)
    # URL changes monthly — use auto-discovery from the hub page.
    "kyokyu_jokyo.xlsx": "AUTO",
}

# MHLW hub page for supply situation data (used to discover latest Excel URL).
KYOKYU_HUB = (
    "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/"
    "kenkou_iryou/iryou/kouhatu-iyaku/04_00003.html"
)

# JGA member companies — self-disclosed API country-of-origin tables.
# Some sites gate the PDF behind a "medical pro" cookie.
JGA_SOURCES: dict[str, dict[str, str]] = {
    "sawai.xlsx": {
        "url": "https://med.sawai.co.jp/pdf/announce/announce06.pdf",
        "cookie": "",
    },
    "takata.pdf": {
        "url": "https://www.takata-seiyaku.co.jp/medical/hs6nik000000fs94-att/genyaku.pdf",
        "cookie": "medical=yes",
    },
    "tsuruhara.pdf": {
        "url": "http://www.tsuruhara-seiyaku.co.jp/medical/member/products/genyaku2019.pdf",
        "cookie": "",
    },
    "zensei.pdf": {
        "url": "https://zensei-med.jp/pharmaceutical/report/seizokoku.pdf",
        "cookie": "",
    },
    "kyorin.pdf": {
        "url": "https://www.med.kyorin-rmd.com/products-doc/genyaku.pdf",
        "cookie": "",
    },
}


def _discover_kyokyu_url() -> str:
    """Discover the latest supply-situation Excel URL from the MHLW hub page.

    The filename changes every month (e.g. 260512 → 260703 → …), so we
    scrape the hub page to avoid a hardcoded URL that goes stale.
    """
    import re

    req = Request(KYOKYU_HUB, headers={"User-Agent": UA})
    with urlopen(req, timeout=30) as r:
        html = r.read().decode("utf-8")
    m = re.search(r'/content/10800000/260\d{3}iyakuhinkyoukyu\.xlsx', html)
    if not m:
        raise RuntimeError(
            "Could not find supply situation Excel URL on MHLW hub page; "
            f"check {KYOKYU_HUB}"
        )
    return f"https://www.mhlw.go.jp{m.group()}"


def _encode_url(url: str) -> str:
    """Percent-encode non-ASCII characters in the URL path/query (host is kept as-is)."""
    parts = urlsplit(url)
    safe_path = quote(parts.path, safe="/:@!$&'()*+,;=")
    safe_query = quote(parts.query, safe="=&+%")
    return urlunsplit(parts._replace(path=safe_path, query=safe_query))


def download(url: str, dest: Path, cookie: str = "") -> int:
    headers = {"User-Agent": UA}
    if cookie:
        headers["Cookie"] = cookie
    req = Request(_encode_url(url), headers=headers)
    with urlopen(req, timeout=60) as r:
        data = r.read()
    dest.write_bytes(data)
    return len(data)


def _fetch_form1(force: bool) -> None:
    """Build form1 index (if needed), download all direct xlsx and PDF files."""
    import sys as _sys
    sys.path.insert(0, str(Path(__file__).parent))
    from fetch_form1_index import scrape, FORM1_DIR as _FD

    _FD.mkdir(parents=True, exist_ok=True)

    if not INDEX_PATH.exists() or force:
        print("→ Scraping MHLW form1 index ...")
        entries = scrape(follow_pages=True)
        direct = sum(1 for e in entries if e["form1_direct"])
        pdf_entries = sum(1 for e in entries if e.get("form1_pdf_url"))
        print(f"   {len(entries)} companies  ({direct} with downloadable xlsx, {pdf_entries} with PDF)")
        INDEX_PATH.write_text(
            json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    else:
        entries = json.loads(INDEX_PATH.read_text("utf-8"))
        print(f"   form1 index: {len(entries)} entries (cached; use --force to refresh)")

    for entry in entries:
        if not entry.get("form1_direct") or not entry.get("form1_local"):
            continue
        dest = _FD / entry["form1_local"]
        if dest.exists() and not force:
            print(f"skip  form1/{entry['form1_local']}  ({dest.stat().st_size:,} bytes)")
            continue
        try:
            size = download(entry["form1_url"], dest)
            print(f"ok    form1/{entry['form1_local']}  ({size:,} bytes)")
        except Exception as e:
            print(f"WARN  form1/{entry['form1_local']}: {e}", file=sys.stderr)

    pdf_count = 0
    for entry in entries:
        if not entry.get("form1_pdf_url") or not entry.get("form1_pdf_local"):
            continue
        dest = _FD / entry["form1_pdf_local"]
        if dest.exists() and not force:
            pdf_count += 1
            continue
        try:
            size = download(entry["form1_pdf_url"], dest)
            print(f"ok    form1/{entry['form1_pdf_local']}  ({size:,} bytes)")
            pdf_count += 1
        except Exception as e:
            print(f"WARN  form1/{entry['form1_pdf_local']}: {e}", file=sys.stderr)
    if pdf_count:
        print(f"   form1 PDFs: {pdf_count} downloaded/skipped")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--force", action="store_true", help="redownload existing files")
    p.add_argument("--no-form1", action="store_true", help="skip form1 download step")
    args = p.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    JGA_DIR.mkdir(parents=True, exist_ok=True)
    FORM1_DIR.mkdir(parents=True, exist_ok=True)
    failed: list[str] = []
    for name, url_or_marker in SOURCES.items():
        dest = RAW / name
        if dest.exists() and not args.force:
            print(f"skip  {name}  ({dest.stat().st_size:,} bytes already on disk)")
            continue
        # Auto-discover supply-situation URL (changes monthly)
        if url_or_marker == "AUTO":
            try:
                url_or_marker = _discover_kyokyu_url()
                print(f"→ discovered supply-situation URL: {url_or_marker}")
            except Exception as e:
                print(f"FAIL  {name}: {e}", file=sys.stderr)
                failed.append(name)
                continue
        try:
            size = download(url_or_marker, dest)
            print(f"ok    {name}  ({size:,} bytes)")
        except Exception as e:
            print(f"FAIL  {name}: {e}", file=sys.stderr)
            failed.append(name)
    for name, spec in JGA_SOURCES.items():
        dest = JGA_DIR / name
        if dest.exists() and not args.force:
            print(f"skip  jga/{name}  ({dest.stat().st_size:,} bytes already on disk)")
            continue
        try:
            size = download(spec["url"], dest, cookie=spec.get("cookie", ""))
            print(f"ok    jga/{name}  ({size:,} bytes)")
        except Exception as e:
            # JGA sources are best-effort
            print(f"WARN  jga/{name}: {e}", file=sys.stderr)

    if not args.no_form1:
        print("→ Downloading MHLW form1 files ...")
        _fetch_form1(args.force)

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
