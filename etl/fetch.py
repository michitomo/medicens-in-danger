"""Download raw open data from MHLW and JGA member companies.

Idempotent: skips files that already exist locally unless --force is given.
JGA sources need a browser-like User-Agent and sometimes a 医療関係者 cookie.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
JGA_DIR = RAW / "jga"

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
    # Hub: https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryou/kouhatu-iyaku/04_00003.html
    "kyokyu_jokyo.xlsx": "https://www.mhlw.go.jp/content/10800000/260508iyakuhinkyoukyu.xlsx",
}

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


def download(url: str, dest: Path, cookie: str = "") -> int:
    headers = {"User-Agent": UA}
    if cookie:
        headers["Cookie"] = cookie
    req = Request(url, headers=headers)
    with urlopen(req, timeout=60) as r:
        data = r.read()
    dest.write_bytes(data)
    return len(data)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--force", action="store_true", help="redownload existing files")
    args = p.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    JGA_DIR.mkdir(parents=True, exist_ok=True)
    failed: list[str] = []
    for name, url in SOURCES.items():
        dest = RAW / name
        if dest.exists() and not args.force:
            print(f"skip  {name}  ({dest.stat().st_size:,} bytes already on disk)")
            continue
        try:
            size = download(url, dest)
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
            # JGA sources are best-effort — if a company's site is down or
            # behind an unrecognized gate, we proceed without their data
            # rather than failing the whole pipeline.
            print(f"WARN  jga/{name}: {e}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
