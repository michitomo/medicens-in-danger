"""Download raw open data from MHLW.

Idempotent: skips files that already exist locally unless --force is given.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"

SOURCES: dict[str, str] = {
    # 薬価基準収載品目リスト (令和8年3月18日適用)
    "yakka_naiyo.xlsx":  "https://www.mhlw.go.jp/topics/2025/04/xls/tp20260318-01_01.xlsx",
    "yakka_chusha.xlsx": "https://www.mhlw.go.jp/topics/2025/04/xls/tp20260318-01_02.xlsx",
    "yakka_gaiyo.xlsx":  "https://www.mhlw.go.jp/topics/2025/04/xls/tp20260318-01_03.xlsx",
    "yakka_shika.xlsx":  "https://www.mhlw.go.jp/topics/2025/04/xls/tp20250613-01_04.xlsx",

    # 令和7年度 薬価改定 別添 (中医協 / 厚労省)
    "futasaisan_r7.xlsx": "https://www.mhlw.go.jp/content/12404000/001429317.xlsx",
    "kisoteki_r7.xlsx":   "https://www.mhlw.go.jp/content/12404000/001429314.xlsx",

    # 令和6年度 不採算品再算定 (PDF, 1943品目特例)
    "futasaisan_r6.pdf": "https://www.mhlw.go.jp/content/12404000/001218699.pdf",

    # 安定確保医薬品 (R3.10.1 修正版, 506成分)
    "antei_kakuho.pdf": "https://www.mhlw.go.jp/content/10807000/000785498.pdf",
}


def download(url: str, dest: Path) -> int:
    req = Request(url, headers={"User-Agent": "medicens-in-danger/0.1 (+github)"})
    with urlopen(req, timeout=60) as r:
        data = r.read()
    dest.write_bytes(data)
    return len(data)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--force", action="store_true", help="redownload existing files")
    args = p.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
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
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
