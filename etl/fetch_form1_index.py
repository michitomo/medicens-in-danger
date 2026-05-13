"""Scrape the MHLW 安定供給情報公表 index page and build company → 様式1 URL map.

The page has an HTML table with fixed column layout (data rows have 8 cells):
  col 0: section label (【あ行】 etc.)
  col 1: 企業名
  col 2: 企業ホームページ
  col 3: 医療関係者向けページ
  col 4: 様式1 URL
  col 5-7: 様式2-4

Output: data/raw/form1/_index.json  — list of:
  {
    "company": str,
    "form1_url": str | null,    # URL from 様式1 column (or resolved xlsx)
    "form1_direct": bool,       # True = direct .xlsx link
    "form1_local": str | null   # filename under data/raw/form1/ (direct only)
  }

For company-page links (form1_direct=False), a second-level fetch looks for
.xlsx hrefs on the linked page. This covers most mid-size companies that
publish a stable-supply info page hosting the Excel download.
"""
from __future__ import annotations

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse, urlsplit, urlunsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
FORM1_DIR = ROOT / "data" / "raw" / "form1"
INDEX_PATH = ROOT / "etl" / "form1_index.json"

MHLW_INDEX = (
    "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/"
    "iryou/kouhatu-iyaku/02_00001.html"
)
MHLW_BASE = "https://www.mhlw.go.jp"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

_COMPANY_COL = 1   # 企業名 column index in data rows
_FORM1_COL = 4     # 様式1 column index in data rows
_MIN_DATA_COLS = 5 # rows with fewer cells are header rows (rowspan/colspan artifacts)

_SECTION_RE = re.compile(r"【.+行】|企業名|^\s*$")
_DIRECT_RE = re.compile(r"\.xlsx?$", re.IGNORECASE)
_XLSX_LINK_RE = re.compile(r"\.xlsx?(?:[?#]|$)", re.IGNORECASE)


class _TableParser(HTMLParser):
    """Flat row parser — rowspan/colspan are ignored (handled by column constants)."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[tuple[str, str | None]]] = []
        self._row: list[tuple[str, str | None]] = []
        self._text: list[str] = []
        self._href: str | None = None
        self._in_cell = False

    def handle_starttag(self, tag: str, attrs: list) -> None:
        d = dict(attrs)
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._text = []
            self._href = None
            self._in_cell = True
        elif tag == "a" and self._in_cell:
            h = d.get("href", "")
            if h and not h.startswith(("#", "javascript")):
                self._href = h

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._in_cell:
            self._in_cell = False
            self._row.append(("".join(self._text).strip(), self._href))
        elif tag == "tr" and self._row:
            self.rows.append(self._row)
            self._row = []

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._text.append(data)


def _encode_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(
        path=quote(parts.path, safe="/:@!$&'()*+,;="),
        query=quote(parts.query, safe="=&+%"),
    ))


def _fetch_html(url: str, timeout: int = 20) -> str | None:
    try:
        req = Request(_encode_url(url), headers={"User-Agent": UA})
        with urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", errors="replace")
    except Exception as e:
        print(f"  WARN fetch: {url}: {e}", file=sys.stderr)
        return None


def _resolve_xlsx(page_url: str) -> str | None:
    """Fetch a company page and return the first .xlsx href found, or None."""
    html = _fetch_html(page_url, timeout=15)
    if not html:
        return None
    base = page_url.rsplit("#", 1)[0]  # strip fragment for urljoin base
    for m in re.finditer(r'href=["\']([^"\']+\.xlsx[^"\']*)["\']', html, re.IGNORECASE):
        raw = m.group(1)
        abs_url = urljoin(base, raw) if raw.startswith("/") else raw
        if abs_url.startswith("http"):
            return abs_url
    return None


def _company_slug(name: str) -> str:
    safe = re.sub(r"[^\w]", "_", name, flags=re.UNICODE).strip("_")
    return safe[:60]


def _abs(href: str) -> str:
    if href.startswith("/"):
        return MHLW_BASE + href
    return href


def scrape(follow_pages: bool = True) -> list[dict]:
    """Scrape index page and optionally follow company pages to find xlsx URLs."""
    html = _fetch_html(MHLW_INDEX, timeout=30)
    if not html:
        print("ERROR: could not fetch MHLW index page", file=sys.stderr)
        return []

    parser = _TableParser()
    parser.feed(html)

    results: list[dict] = []
    seen: set[str] = set()

    for row in parser.rows:
        if len(row) < _MIN_DATA_COLS:
            continue
        company = row[_COMPANY_COL][0].strip()
        if not company or _SECTION_RE.match(company):
            continue
        if company in seen:
            continue
        seen.add(company)

        raw_href = row[_FORM1_COL][1]
        url: str | None = _abs(raw_href) if raw_href else None

        # If the URL is a direct xlsx, done.
        if url and _DIRECT_RE.search(url):
            slug = _company_slug(company)
            results.append({
                "company": company,
                "form1_url": url,
                "form1_direct": True,
                "form1_local": f"{slug}_form1.xlsx",
            })
            continue

        # If URL is a company page, try to resolve the xlsx from it.
        resolved: str | None = None
        if url and follow_pages:
            resolved = _resolve_xlsx(url)

        if resolved:
            slug = _company_slug(company)
            results.append({
                "company": company,
                "form1_url": resolved,
                "form1_direct": True,
                "form1_local": f"{slug}_form1.xlsx",
            })
        else:
            results.append({
                "company": company,
                "form1_url": url,
                "form1_direct": False,
                "form1_local": None,
            })

    return results


def main() -> int:
    import argparse
    p = argparse.ArgumentParser(description="Build form1 URL index from MHLW page")
    p.add_argument("--no-follow", action="store_true", help="skip second-level page fetch")
    p.add_argument("--force", action="store_true", help="re-scrape even if index exists")
    args = p.parse_args()

    FORM1_DIR.mkdir(parents=True, exist_ok=True)

    if INDEX_PATH.exists() and not args.force:
        print(f"skip  _index.json already exists (use --force to re-scrape)")
        return 0

    print("Scraping MHLW index page ...")
    entries = scrape(follow_pages=not args.no_follow)
    direct = sum(1 for e in entries if e["form1_direct"])
    print(f"Found {len(entries)} companies  ({direct} with downloadable xlsx)")

    INDEX_PATH.write_text(
        json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Saved → {INDEX_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
