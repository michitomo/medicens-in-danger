"""Use agent-browser to resolve xlsx/pdf URLs from JS-rendered company pages.

For the ~160 MHLW form1 index entries where form1_direct=False, this script:
  1. Opens the company's URL with agent-browser
  2. Handles common gate patterns (医療関係者確認, 職種選択, etc.)
  3. Eval-scans for .xlsx and .pdf links near 様式1 content
  4. Updates _index.json with resolved URLs and downloads xlsx files
     (PDFs are recorded in form1_pdf_url for potential future parsing)

Idempotent: entries already resolved (form1_direct=True) are skipped.
Resumable: saves _index.json after every successful resolution.

Usage:
    python3 fetch_form1_browser.py [--limit N] [--force] [--dry-run]
    python3 fetch_form1_browser.py --company "東和薬品" --dry-run
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit, quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
FORM1_DIR = ROOT / "data" / "raw" / "form1"
INDEX_PATH = ROOT / "etl" / "form1_index.json"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

# Texts that indicate gate buttons to click (most specific first)
_GATE_TEXTS = [
    "はい",
    "同意する",
    "医療関係者の方はこちら",
    "医療関係者向けサイトへ",
    "医療関係者はこちら",
    "医療関係者",
    "薬剤師",
    "医師",
    "看護師",
    "その他医療関係者",
    "入る",
    "進む",
    "確認",
    "ログイン",
]

# Texts that clearly indicate navigating deeper is needed
_SUPPLY_TEXTS = [
    "後発品の安定供給に関連する情報",
    "安定供給",
    "様式1",
    "原薬の製造国",
    "製造等に関する情報",
]

# URL path patterns indicating a hard login wall (not just a gate)
_LOGIN_URL_PATTERNS = [
    r"/login",
    r"/auth",
    r"/signin",
    r"/sign_in",
    r"login\?",
    r"auth\?",
]


def _encode_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(
        path=quote(parts.path, safe="/:@!$&'()*+,;="),
        query=quote(parts.query, safe="=&+%"),
    ))


def _run(cmd: list[str], timeout: int = 30) -> tuple[int, str, str]:
    try:
        r = subprocess.run(
            ["agent-browser"] + cmd,
            capture_output=True, text=True, timeout=timeout,
        )
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except subprocess.TimeoutExpired:
        return -1, "", "timeout"
    except FileNotFoundError:
        print("ERROR: agent-browser not found", file=sys.stderr)
        sys.exit(1)


def ab_open(url: str) -> bool:
    rc, out, _ = _run(["open", _encode_url(url)], timeout=30)
    if rc != 0:
        return False
    _run(["wait", "--load", "networkidle"], timeout=25)
    return True


def ab_url() -> str:
    rc, out, _ = _run(["get", "url"], timeout=10)
    return out if rc == 0 else ""


def ab_snapshot() -> str:
    rc, out, _ = _run(["snapshot", "-i", "-c"], timeout=20)
    return out if rc == 0 else ""


def ab_eval(js: str) -> str:
    rc, out, _ = _run(["eval", js], timeout=15)
    return out if rc == 0 else ""


def ab_click(ref: str) -> bool:
    rc, _, _ = _run(["click", ref], timeout=15)
    if rc == 0:
        _run(["wait", "--load", "networkidle"], timeout=20)
        return True
    return False


def ab_close() -> None:
    _run(["close", "--all"], timeout=10)


# ─── Link extraction ───────────────────────────────────────────────────────────

_FIND_XLSX_JS = (
    "Array.from(document.querySelectorAll('a'))"
    ".filter(a => /\\.xlsx?/i.test(a.href))"
    ".map(a => a.href)"
)

_FIND_PDF_JS = (
    "Array.from(document.querySelectorAll('a'))"
    ".filter(a => /\\.pdf/i.test(a.href))"
    ".map(a => ({text: a.textContent.trim().slice(0,60), href: a.href}))"
)

# Links near 様式1 headings — walk up from matching heading to its section container
_DYNAMIC_FILE_JS = """
(function() {
  var kws = /様式1|製造等に関する情報|原薬の製造国|Form\\.?1/i;
  // First pass: links whose own text matches
  var out = Array.from(document.querySelectorAll('a'))
    .filter(a => a.href && !a.href.match(/^(#|javascript)/) && kws.test(a.textContent));
  if (out.length) return out.map(a => ({text: a.textContent.trim().slice(0,60), href: a.href}));
  // Second pass: find a heading matching keywords, walk up to a small section container
  var headings = Array.from(document.querySelectorAll('h1,h2,h3,h4,h5'))
    .filter(h => kws.test(h.textContent));
  var results = [], seen = new Set();
  for (var h of headings) {
    var el = h.parentElement;
    while (el && el !== document.body) {
      var links = Array.from(el.querySelectorAll('a'))
        .filter(a => a.href && !a.href.match(/^(#|javascript)/));
      if (links.length > 0 && links.length < 15) {
        for (var a of links) {
          if (!seen.has(a.href)) {
            seen.add(a.href);
            results.push({text: a.textContent.trim().slice(0,60), href: a.href});
          }
        }
        break;
      }
      el = el.parentElement;
    }
  }
  return results.slice(0, 5);
})()
""".strip()


def _parse_json_list(raw: str) -> list:
    if not raw:
        return []
    try:
        result = json.loads(raw)
        return result if isinstance(result, list) else []
    except json.JSONDecodeError:
        return []


def find_xlsx_links() -> list[str]:
    raw = ab_eval(_FIND_XLSX_JS)
    links = _parse_json_list(raw)
    return [_encode_url(l) for l in links if isinstance(l, str) and l.startswith("http")]


_FILE_URL_RE = re.compile(
    r"\.pdf|\.xlsx?|/download|/attach|/media|/upload|/file|"
    r"filedownload|fileloader|getfile|dlfile|php\?.*id=|php\?.*name=",
    re.IGNORECASE,
)


def find_pdf_candidates() -> list[dict]:
    """Return {text, href} dicts for pdf links and form1-labeled dynamic links.

    Only includes URLs that look like actual downloadable files, not HTML pages.
    """
    pdfs = _parse_json_list(ab_eval(_FIND_PDF_JS))
    dynamic = _parse_json_list(ab_eval(_DYNAMIC_FILE_JS))
    seen: set[str] = set()
    out: list[dict] = []
    for item in pdfs + dynamic:
        if isinstance(item, str):
            item = {"text": "", "href": item}
        href = item.get("href", "")
        if not href or not href.startswith("http"):
            continue
        if href in seen:
            continue
        # Only include URLs that plausibly point to a file, not an HTML page
        if not _FILE_URL_RE.search(href):
            continue
        seen.add(href)
        out.append({"text": item.get("text", ""), "href": _encode_url(href)})
    return out


# ─── Gate handling ─────────────────────────────────────────────────────────────

def _is_login_wall(url: str) -> bool:
    """Return True only if the URL itself indicates a hard authentication wall."""
    for pat in _LOGIN_URL_PATTERNS:
        if re.search(pat, url, re.IGNORECASE):
            return True
    return False


def _try_gate(snap: str) -> bool:
    """Click the first gate button found using JS eval (reliable cross-session).
    Returns True if a gate element was clicked or navigated."""
    # Use JS eval to find and click gate elements — more reliable than a11y refs
    # because refs go stale on any re-render, while JS queries the live DOM.
    js = """
(function() {
  var keywords = ['はい', '同意する', '薬剤師（病院）', '薬剤師', '医師', '看護師',
                  'その他医療関係者', '医療関係者の方はこちら', '医療関係者向けサイトへ'];
  var els = Array.from(document.querySelectorAll('a, button'));
  for (var kw of keywords) {
    // normalize whitespace for matching (handles "は　い" with full-width spaces)
    var el = els.find(e => e.textContent.replace(/\\s+/g, '').includes(kw.replace(/\\s+/g, ''))
                          && e.href !== location.href);
    if (el) {
      el.click();
      return 'clicked:' + (el.href || 'button');
    }
  }
  return null;
})()
""".strip()
    raw = ab_eval(js)
    if raw and raw not in ("null", ""):
        try:
            result = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            result = raw
        if isinstance(result, str) and result.startswith("clicked:"):
            _run(["wait", "--load", "networkidle"], timeout=20)
            return True
    return False


def _find_supply_link(snap: str) -> str | None:
    """Return ref of a link that might lead to a 様式1 page."""
    lines = snap.splitlines()
    for kw in _SUPPLY_TEXTS:
        for line in lines:
            if kw in line:
                m = re.search(r"@e\d+", line)
                if m:
                    return m.group(0)
    return None


# ─── Core resolution logic ─────────────────────────────────────────────────────

_DIRECT_PDF_RE = re.compile(r"\.pdf([?#]|$)", re.IGNORECASE)
_DIRECT_XLSX_RE = re.compile(r"\.xlsx?([?#]|$)", re.IGNORECASE)


def _netloc(url: str) -> str:
    """Return the domain (netloc) of a URL."""
    return urlsplit(url).netloc.lower()


def resolve_company(start_url: str, company: str) -> dict | None:
    """
    Navigate to start_url, pass gates, find form1 xlsx (preferred) or pdf.
    Returns {"xlsx": url} or {"pdf": url, "text": text} or None.
    """
    # Short-circuit: if the URL itself is a direct file link, return it immediately.
    if _DIRECT_XLSX_RE.search(start_url):
        return {"xlsx": start_url}
    if _DIRECT_PDF_RE.search(start_url):
        return {"pdf": start_url, "text": ""}

    if not ab_open(start_url):
        print(f"    WARN: could not open {start_url}")
        return None

    current = ab_url()
    start_domain = _netloc(start_url)

    # Hard login wall: URL contains /login, /auth, etc.
    if _is_login_wall(current):
        print(f"    SKIP: login wall at {current}")
        return None

    snap = ab_snapshot()

    def _filter_same_domain(links: list) -> list:
        """Keep only links from the same domain as start_url (or CDNs on any domain)."""
        if not links:
            return links
        # Allow cross-domain for known CDN/storage patterns (e.g. baxterpro.jp hosts
        # multiple companies' docs; wp-content/uploads is always CDN)
        cdn_re = re.compile(r"wp-content/uploads|cdn\.|storage\.|assets\.", re.IGNORECASE)
        def ok(url_or_dict) -> bool:
            url = url_or_dict if isinstance(url_or_dict, str) else url_or_dict.get("href", "")
            dom = _netloc(url)
            return dom == start_domain or cdn_re.search(url)
        filtered = [l for l in links if ok(l)]
        # If nothing survives domain filter, allow same-domain relaxation for pharma sites
        # (some companies host docs on a shared medical portal with a different domain)
        return filtered if filtered else links  # fallback: return all if domain filter removes everything

    # Round 1: look for xlsx directly
    xlsx = find_xlsx_links()
    xlsx = _filter_same_domain(xlsx)
    if xlsx:
        return {"xlsx": xlsx[0]}

    # Round 2: handle gate (confirmation dialogs, job selectors).
    # We try ONCE — if a gate button exists and we click it, we move on.
    # Do NOT loop: supply pages contain nav links with gate keywords (e.g. "医師",
    # "薬剤師") that would navigate us off to other companies' sites.
    cur = ab_url()
    if not _is_login_wall(cur):
        clicked = _try_gate(snap)
        if clicked:
            time.sleep(1)
            snap = ab_snapshot()
            xlsx = find_xlsx_links()
            xlsx = _filter_same_domain(xlsx)
            if xlsx:
                return {"xlsx": xlsx[0]}
            # Check PDFs immediately on landing page
            pdfs = find_pdf_candidates()
            if pdfs:
                for p in pdfs:
                    if re.search(r"様式1|製造等|原薬", p["text"]):
                        return {"pdf": p["href"], "text": p["text"]}
                if pdfs[0]["href"]:
                    return {"pdf": pdfs[0]["href"], "text": pdfs[0]["text"]}
            # If we landed on a non-supply domain root, retry the original URL
            cur = ab_url()
            if cur != start_url and re.search(r"/$|/medical/?$|/top/?$|/index/?$", cur):
                ab_open(start_url)
                snap = ab_snapshot()
                xlsx = find_xlsx_links()
                xlsx = _filter_same_domain(xlsx)
                if xlsx:
                    return {"xlsx": xlsx[0]}

    # Round 3: navigate deeper within same domain only
    nav_attempts = 0
    while nav_attempts < 3:
        ref = _find_supply_link(snap)
        if not ref:
            break
        # Check destination domain before clicking
        href_raw = ab_eval(f"document.querySelector('[ref={ref[1:]}]')?.href || ''")
        if href_raw:
            try:
                dest_href = json.loads(href_raw)
            except Exception:
                dest_href = href_raw.strip('"')
            if dest_href and _netloc(dest_href) not in ("", start_domain):
                break  # would navigate off-domain — stop
        if ab_click(ref):
            nav_attempts += 1
            time.sleep(1)
            snap = ab_snapshot()
            xlsx = find_xlsx_links()
            if xlsx:
                return {"xlsx": xlsx[0]}
        else:
            break

    # Round 4: check for PDF form1 candidates (fallback)
    pdfs = find_pdf_candidates()
    if pdfs:
        # Prefer the first PDF that mentions 様式1 or 製造等
        for p in pdfs:
            if re.search(r"様式1|製造等|原薬", p["text"]):
                return {"pdf": p["href"], "text": p["text"]}
        # Fall back to first PDF only if it's on the same domain
        for p in pdfs:
            if _netloc(p["href"]) == start_domain:
                return {"pdf": p["href"], "text": p["text"]}
        # Accept any PDF if none match domain (some companies use shared portals)
        return {"pdf": pdfs[0]["href"], "text": pdfs[0]["text"]}

    return None


# ─── Download ─────────────────────────────────────────────────────────────────

def _company_slug(name: str) -> str:
    safe = re.sub(r"[^\w]", "_", name, flags=re.UNICODE).strip("_")
    return safe[:60]


def _download(url: str, dest: Path) -> int:
    req = Request(_encode_url(url), headers={"User-Agent": UA})
    with urlopen(req, timeout=60) as r:
        data = r.read()
    dest.write_bytes(data)
    return len(data)


# ─── Main processing ───────────────────────────────────────────────────────────

def process_entries(
    all_entries: list[dict],
    targets: list[dict],
    dry_run: bool,
    force: bool,
    index_path: Path,
) -> tuple[int, int, int]:
    """Process target entries. Returns (xlsx_resolved, pdf_found, failed)."""
    xlsx_resolved = pdf_found = failed = 0

    for i, entry in enumerate(targets, 1):
        company = entry["company"]
        start_url = entry.get("form1_url", "")
        print(f"\n[{i}/{len(targets)}] {company}")
        if not start_url:
            print("    SKIP: no URL")
            continue
        print(f"    {start_url}")

        # Skip if already downloaded (unless --force)
        if entry.get("form1_local") and not force:
            dest = FORM1_DIR / entry["form1_local"]
            if dest.exists():
                print(f"    skip (already downloaded: {entry['form1_local']})")
                xlsx_resolved += 1
                continue

        try:
            result = resolve_company(start_url, company)
        except Exception as e:
            print(f"    ERROR: {e}")
            result = None
        finally:
            ab_close()  # always close browser between companies

        if result is None:
            print("    FAIL: no form1 file found")
            failed += 1
            continue

        if "xlsx" in result:
            url = result["xlsx"]
            slug = _company_slug(company)
            local_name = f"{slug}_form1.xlsx"
            dest = FORM1_DIR / local_name
            if dry_run:
                print(f"    DRY xlsx → {local_name} from {url[:70]}")
                xlsx_resolved += 1
            else:
                try:
                    size = _download(url, dest)
                    print(f"    xlsx → {local_name} ({size:,} bytes)")
                    entry["form1_url"] = url
                    entry["form1_direct"] = True
                    entry["form1_local"] = local_name
                    xlsx_resolved += 1
                    index_path.write_text(
                        json.dumps(all_entries, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                except Exception as e:
                    print(f"    FAIL download: {e}")
                    failed += 1

        elif "pdf" in result:
            url = result["pdf"]
            slug = _company_slug(company)
            local_name = f"{slug}_form1.pdf"
            print(f"    pdf → {local_name} from {url[:70]}")
            if dry_run:
                pdf_found += 1
            else:
                try:
                    dest = FORM1_DIR / local_name
                    size = _download(url, dest)
                    print(f"         saved ({size:,} bytes)")
                    entry["form1_pdf_url"] = url
                    entry["form1_pdf_local"] = local_name
                    pdf_found += 1
                    index_path.write_text(
                        json.dumps(all_entries, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                except Exception as e:
                    print(f"    FAIL pdf download: {e}")
                    failed += 1

    return xlsx_resolved, pdf_found, failed


def main() -> int:
    p = argparse.ArgumentParser(description="Resolve indirect form1 files via agent-browser")
    p.add_argument("--limit", type=int, help="process at most N companies")
    p.add_argument("--force", action="store_true", help="re-process already-downloaded entries")
    p.add_argument("--dry-run", action="store_true", help="find URLs but don't download")
    p.add_argument("--company", help="process only companies matching this substring")
    p.add_argument("--xlsx-only", action="store_true", help="skip PDF-only results")
    args = p.parse_args()

    if not INDEX_PATH.exists():
        print("ERROR: form1_index.json not found — run fetch.py first", file=sys.stderr)
        return 1

    all_entries: list[dict] = json.loads(INDEX_PATH.read_text("utf-8"))

    if args.company:
        targets = [e for e in all_entries if args.company in e["company"]]
    else:
        targets = [
            e for e in all_entries
            if not e.get("form1_direct") and e.get("form1_url")
            and not (e.get("form1_local") and (FORM1_DIR / e["form1_local"]).exists() and not args.force)
        ]

    if not targets:
        print("No entries to process.")
        return 0

    if args.limit:
        targets = targets[:args.limit]

    print(f"Processing {len(targets)} indirect entries...\n")

    xlsx_ok, pdf_ok, failed = process_entries(
        all_entries, targets, args.dry_run, args.force, INDEX_PATH
    )

    total_direct = sum(1 for e in all_entries if e.get("form1_direct"))
    total_pdf = sum(1 for e in all_entries if e.get("form1_pdf_local"))
    print(f"\n{'DRY RUN ' if args.dry_run else ''}Results:")
    print(f"  xlsx resolved: {xlsx_ok}")
    print(f"  pdf found:     {pdf_ok}")
    print(f"  failed:        {failed}")
    print(f"  total direct xlsx in index: {total_direct}")
    print(f"  total pdf in index:         {total_pdf}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
