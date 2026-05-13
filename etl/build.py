"""Build the final dataset: join 薬価リスト ⇔ 各フラグリスト, then emit static JSON.

Output (web/public/data/):
  drugs.json      — array of drug records (one per YJ code) with flags
  index.json      — small search index (yj/brand/generic + kana) for client search
  stats.json      — counts of flags, unmatched rows, source metadata
  unmatched.json  — flag rows that did not match any drug (for QA)
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

from normalize import nfkc, normalize_company, normalize_generic, normalize_generic_loose, normalize_strength
from parse_yakka import parse_all as parse_yakka_all
from parse_flags import (
    parse_antei_kakuho,
    parse_futasaisan_r6,
    parse_futasaisan_r7,
    parse_keizai_anpo,
    parse_kisoteki_r7,
    parse_kyokyu_jokyo,
    parse_saitei_yakka_r7,
)
from parse_jga import parse_all as parse_jga_all
from parse_form1 import parse_all as parse_form1_all
from parse_form1_pdf import parse_all as parse_form1_pdf_all

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "web" / "public" / "data"

# ─────────────────────────────────────────────────────────────────────
# Source documents — single source of truth for citations shown on the UI
# ─────────────────────────────────────────────────────────────────────
SOURCES: dict[str, dict[str, str]] = {
    "futasaisan_r6": {
        "label": "令和6年度 不採算品再算定 対象品目 別添5",
        "url": "https://www.mhlw.go.jp/content/12404000/001218699.pdf",
        "issued": "2024-04",
    },
    "futasaisan_r7": {
        "label": "令和7年度 不採算品再算定 対象品目 別添2",
        "url": "https://www.mhlw.go.jp/content/12404000/001429317.xlsx",
        "issued": "2025-04",
    },
    "kisoteki_r7": {
        "label": "令和7年度 基礎的医薬品 対象品目 別添1",
        "url": "https://www.mhlw.go.jp/content/12404000/001429314.xlsx",
        "issued": "2025-04",
    },
    "antei_kakuho": {
        "label": "安定確保医薬品 リスト (R3.10.1 修正版・506成分)",
        "url": "https://www.mhlw.go.jp/content/10807000/000785498.pdf",
        "issued": "2021-10",
    },
    "saitei_yakka_r7": {
        "label": "令和7年度 最低薬価品目 別添7",
        "url": "https://www.mhlw.go.jp/content/12404000/001429348.xlsx",
        "issued": "2025-04",
    },
    "keizai_anpo": {
        "label": "経済安全保障推進法 特定重要物資（抗菌性物質製剤）",
        "url": "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryou/keizaianpo_koukinseizai.html",
        "issued": "2023-07",
    },
    "yakka": {
        "label": "薬価基準収載品目リスト (令和8年3月18日適用)",
        "url": "https://www.mhlw.go.jp/topics/2025/04/tp20250401-01.html",
        "issued": "2026-03",
    },
    "form1_index": {
        "label": "後発品の安定供給に関連する情報の公表（厚労省リンク集・様式1）",
        "url": "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryou/kouhatu-iyaku/02_00001.html",
        "issued": "2024-06",
    },
    "jga_index": {
        "label": "JGA 原薬製造国情報の自主的な公開の状況",
        "url": "https://www.jga.gr.jp/medical/information.html",
        "issued": "—",
    },
    "kyokyu_jokyo": {
        "label": "医療用医薬品供給状況報告（令和8年5月8日現在）",
        "url": "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryou/kouhatu-iyaku/04_00003.html",
        "issued": "2026-05",
    },
}


def _key(dosage_form: str, brand: str, strength: str, company: str) -> tuple:
    """Join key: NFKC + drop commas in strength."""
    return (
        nfkc(dosage_form),
        nfkc(brand),
        normalize_strength(strength),
        nfkc(company),
    )


def _key_no_company(dosage_form: str, brand: str, strength: str) -> tuple:
    return (nfkc(dosage_form), nfkc(brand), normalize_strength(strength))


def build() -> None:
    print("→ Parsing 薬価基準リスト ...")
    yakka = parse_yakka_all()
    print(f"   yakka rows: {len(yakka)}")

    print("→ Parsing flag lists ...")
    f_r6 = parse_futasaisan_r6()
    f_r7 = parse_futasaisan_r7()
    kis = parse_kisoteki_r7()
    saitei = parse_saitei_yakka_r7()
    ak = parse_antei_kakuho()
    anpo = parse_keizai_anpo()
    print(f"   futasaisan R6  : {len(f_r6)}")
    print(f"   futasaisan R7  : {len(f_r7)}")
    print(f"   kisoteki   R7  : {len(kis)}")
    print(f"   saitei_yakka R7: {len(saitei)}")
    print(f"   antei_kakuho   : {len(ak)}")
    print(f"   keizai_anpo    : {len(anpo)}")

    print("→ Parsing 供給状況報告 ...")
    kyokyu = parse_kyokyu_jokyo()
    print(f"   kyokyu_jokyo shortage rows: {len(kyokyu)}")

    print("→ Parsing 様式1 (MHLW form1) API origin tables ...")
    form1 = parse_form1_all()
    print(f"   form1 xlsx rows: {len(form1)}")
    form1_pdf = parse_form1_pdf_all()
    print(f"   form1 pdf  rows: {len(form1_pdf)}")
    form1 = form1 + form1_pdf
    print(f"   form1 total rows: {len(form1)}")

    print("→ Parsing JGA member-company API origin tables ...")
    jga = parse_jga_all()
    print(f"   JGA total rows: {len(jga)}")

    # ───── Build join indices on the yakka side ────────────────────
    by_full: dict[tuple, list[dict]] = defaultdict(list)
    by_no_company: dict[tuple, list[dict]] = defaultdict(list)
    by_generic_form: dict[tuple, list[dict]] = defaultdict(list)
    by_generic_strength_form: dict[tuple, list[dict]] = defaultdict(list)
    by_generic_loose_form: dict[tuple, list[dict]] = defaultdict(list)
    for row in yakka:
        by_full[_key(row["dosage_form"], row["brand_name"], row["strength"], row["company"])].append(row)
        by_no_company[_key_no_company(row["dosage_form"], row["brand_name"], row["strength"])].append(row)
        by_generic_form[(row["dosage_form"], normalize_generic(row["generic_name"]))].append(row)
        by_generic_strength_form[(
            row["dosage_form"],
            normalize_generic(row["generic_name"]),
            normalize_strength(row["strength"]),
        )].append(row)
        by_generic_loose_form[(row["dosage_form"], normalize_generic_loose(row["generic_name"]))].append(row)

    # Build a brand-name index for the JGA join (non-sawai companies don't
    # ship YJ codes — they ship 販売名 only).
    by_brand: dict[tuple, list[dict]] = defaultdict(list)
    for row in yakka:
        by_brand[(nfkc(row["brand_name"]),)].append(row)

    # YJ-indexed flag accumulator
    drug_flags: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "futasaisan_r6": False,
        "futasaisan_r7": False,
        "kisoteki_r7": False,
        "kisoteki_subkubun": None,
        "saitei_yakka_r7": False,
        "antei_kakuho": None,  # one of "A"/"B"/"C"/None
        "keizai_anpo": None,   # {designation_no, designated_at, authorized_companies} | None
        "supply_status": None, # "limited" | "stopped" | None
        "supply_reason": None,
        "supply_resolution": None,
    })
    # YJ-indexed API origin accumulator. Each entry can list multiple
    # disclosing-company records (one drug per manufacturer).
    drug_origins: dict[str, list[dict]] = defaultdict(list)
    unmatched: dict[str, list[dict]] = defaultdict(list)
    match_stats = Counter()

    def attach_flag_by_brand(flag_rows: list[dict], flag_name: str,
                             extra_field: str | None = None,
                             extra_value_key: str | None = None) -> None:
        for r in flag_rows:
            k = _key(r["dosage_form"], r["brand_name"], r["strength"], r["company"])
            hits = by_full.get(k, [])
            if not hits:
                # Fallback 1: drop company (handles 統一名収載 with empty company on yakka side)
                k2 = _key_no_company(r["dosage_form"], r["brand_name"], r["strength"])
                hits = by_no_company.get(k2, [])
                if hits:
                    match_stats[f"{flag_name}_match_no_company"] += 1
            if not hits:
                # Fallback 2: 販売名↔統一名 mismatch — match by generic+strength
                k3 = (
                    r["dosage_form"],
                    normalize_generic(r.get("generic_name", "")),
                    normalize_strength(r["strength"]),
                )
                hits = by_generic_strength_form.get(k3, [])
                if hits:
                    match_stats[f"{flag_name}_match_by_generic"] += 1
            if not hits:
                unmatched[flag_name].append(r)
                match_stats[f"{flag_name}_unmatched"] += 1
                continue
            match_stats[f"{flag_name}_matched"] += 1
            for hit in hits:
                drug_flags[hit["yj_code"]][flag_name] = True
                if extra_field and extra_value_key:
                    drug_flags[hit["yj_code"]][extra_field] = r.get(extra_value_key)

    attach_flag_by_brand(f_r6, "futasaisan_r6")
    attach_flag_by_brand(f_r7, "futasaisan_r7")
    attach_flag_by_brand(kis, "kisoteki_r7",
                         extra_field="kisoteki_subkubun",
                         extra_value_key="kisoteki_subkubun")
    attach_flag_by_brand(saitei, "saitei_yakka_r7")

    # Keizai anpo: 成分-level — flag every yakka row whose generic_name
    # matches one of the 認定 entries (or one of its aliases).
    for r in anpo:
        candidates = [r["generic_name"], *r.get("aliases", [])]
        matched = False
        for cand in candidates:
            target = normalize_generic(cand)
            loose_target = normalize_generic_loose(cand)
            for form in ("内用薬", "注射薬", "外用薬", "歯科用薬剤"):
                hits = by_generic_form.get((form, target), [])
                if not hits:
                    hits = by_generic_loose_form.get((form, loose_target), [])
                for hit in hits:
                    drug_flags[hit["yj_code"]]["keizai_anpo"] = {
                        "designation_no": r["designation_no"],
                        "designated_at": r["designated_at"],
                        "authorized_companies": r["authorized_companies"],
                        "designated_generic": r["generic_name"],
                    }
                    matched = True
        match_stats["keizai_anpo_matched" if matched else "keizai_anpo_unmatched"] += 1

    # Antei kakuho: match by (dosage_form, normalized_generic) — affects every
    # YJ in that group regardless of manufacturer. We collect hits from BOTH
    # the strict and loose indices, deduped on YJ, so that e.g. AK's
    # "セファゾリンナトリウム" tags both the bare-salt and the 水和物 yakka rows.
    cat_rank = {"A": 1, "B": 2, "C": 3}
    for r in ak:
        seen_yj: set[str] = set()
        all_hits: list[dict] = []
        for h in by_generic_form.get((r["dosage_form"], r["generic_name_normalized"]), []):
            if h["yj_code"] not in seen_yj:
                seen_yj.add(h["yj_code"])
                all_hits.append(h)
        for h in by_generic_loose_form.get(
            (r["dosage_form"], normalize_generic_loose(r["generic_name"])), []
        ):
            if h["yj_code"] not in seen_yj:
                seen_yj.add(h["yj_code"])
                all_hits.append(h)
        if not all_hits:
            unmatched["antei_kakuho"].append(r)
            match_stats["antei_kakuho_unmatched"] += 1
            continue
        match_stats["antei_kakuho_matched"] += 1
        for hit in all_hits:
            cur = drug_flags[hit["yj_code"]]["antei_kakuho"]
            if cur is None or cat_rank.get(r["category"], 99) < cat_rank.get(cur, 99):
                drug_flags[hit["yj_code"]]["antei_kakuho"] = r["category"]

    # ───── Join 供給状況 to yakka (direct YJ join) ─────────────────
    # The MHLW Excel carries YJ codes, so we can match without fuzzy logic.
    # Priority rule: "stopped" > "limited" — if a drug appears multiple times
    # (e.g., two manufacturers with different statuses), keep the worse one.
    yakka_yj_set: set[str] = {row["yj_code"] for row in yakka}
    _supply_rank = {"stopped": 2, "limited": 1}
    kyokyu_unmatched: list[dict] = []
    for r in kyokyu:
        yj = r["yj_code"]
        if yj not in yakka_yj_set:
            # The Excel includes 薬価未収載品; just count them
            kyokyu_unmatched.append(r)
            match_stats["kyokyu_unmatched"] += 1
            continue
        cur = drug_flags[yj]["supply_status"]
        new = r["supply_status"]
        if cur is None or _supply_rank.get(new, 0) > _supply_rank.get(cur, 0):
            drug_flags[yj]["supply_status"] = new
            drug_flags[yj]["supply_reason"] = r["reason"]
            drug_flags[yj]["supply_resolution"] = r["resolution"]
        match_stats["kyokyu_matched"] += 1

    # ───── Join form1 records (primary source) ────────────────────
    # form1 records always carry YJ codes (all companies, not just Sawai).
    # Track (yj_code, normalized_company) to avoid double-counting with JGA.
    form1_covered: set[tuple[str, str]] = set()
    form1_unmatched: list[dict] = []

    for r in form1:
        target_yj: str | None = r.get("yj_code")
        if not target_yj:
            hits = by_brand.get((nfkc(r["brand_name"]),), [])
            if hits:
                target_yj = hits[0]["yj_code"]
                match_stats["form1_match_by_brand"] += 1
            else:
                form1_unmatched.append(r)
                match_stats["form1_unmatched"] += 1
                continue
        else:
            match_stats["form1_match_by_yj"] += 1

        if target_yj not in {row["yj_code"] for row in yakka}:
            form1_unmatched.append(r)
            match_stats["form1_unmatched"] += 1
            continue

        cov_key = (target_yj, normalize_company(r["company"]))
        if cov_key in form1_covered:
            continue  # same (drug, company) already added from another file
        form1_covered.add(cov_key)
        drug_origins[target_yj].append({
            "company":          r["company"],
            "countries":        r["countries"],
            "country_iso":      r["country_iso"],
            "notes":            r.get("notes", []),
            "manufacturer":     r.get("manufacturer", ""),
            "source_url":       r["source_url"],
            "disclosed_at":     r["disclosed_at"],
            "disclosure_type":  r.get("disclosure_type", "form1"),
        })

    # ───── Join JGA records (fallback) ────────────────────────────
    # Skip any (yj, company) pair already covered by form1.
    jga_unmatched: list[dict] = []
    for r in jga:
        target_yj = r.get("yj_code")
        if target_yj:
            match_stats["jga_match_by_yj"] += 1
        else:
            hits = by_brand.get((nfkc(r["brand_name"]),), [])
            if hits:
                target_yj = hits[0]["yj_code"]
                match_stats["jga_match_by_brand"] += 1
            else:
                jga_unmatched.append(r)
                match_stats["jga_unmatched"] += 1
                continue

        if (target_yj, normalize_company(r["company"])) in form1_covered:
            match_stats["jga_superseded_by_form1"] += 1
            continue

        drug_origins[target_yj].append({
            "company":          r["company"],
            "countries":        r["countries"],
            "country_iso":      r["country_iso"],
            "notes":            r.get("notes", []),
            "manufacturer":     "",
            "source_url":       r["source_url"],
            "disclosed_at":     r["disclosed_at"],
            "disclosure_type":  "jga",
        })

    # ───── Emit drugs.json (yakka + flags + origins) ───────────────
    drugs_out: list[dict] = []
    for row in yakka:
        flags = drug_flags.get(row["yj_code"], {})
        origins = drug_origins.get(row["yj_code"], [])
        drugs_out.append({
            **row,
            "flags": {
                "futasaisan_r6":    flags.get("futasaisan_r6", False),
                "futasaisan_r7":    flags.get("futasaisan_r7", False),
                "kisoteki_r7":      flags.get("kisoteki_r7",   False),
                "kisoteki_subkubun": flags.get("kisoteki_subkubun"),
                "saitei_yakka_r7":  flags.get("saitei_yakka_r7", False),
                "antei_kakuho":     flags.get("antei_kakuho"),
                "keizai_anpo":      flags.get("keizai_anpo"),
                "supply_status":    flags.get("supply_status"),
                "supply_reason":    flags.get("supply_reason"),
                "supply_resolution": flags.get("supply_resolution"),
            },
            "api_origin": origins,
        })

    DIST.mkdir(parents=True, exist_ok=True)
    (DIST / "drugs.json").write_text(
        json.dumps(drugs_out, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    # ───── Compact search index ────────────────────────────────────
    index = [
        {
            "y": d["yj_code"],
            "b": d["brand_name"],
            "g": d["generic_name"],
            "f": d["dosage_form"],
            "fl": _flag_summary(d["flags"]),
            # Top-level ISO codes for origin (sorted, unique) — for quick
            # display & filtering. Empty when we have no disclosure.
            "o": sorted({c for o in d.get("api_origin", []) for c in o["country_iso"]}),
            # Supply status shorthand: "L"=limited, "S"=stopped, absent=normal
            **( {"ss": d["flags"]["supply_status"][0].upper()}
                if d["flags"].get("supply_status") else {} ),
        }
        for d in drugs_out
    ]
    (DIST / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    # ───── Stats and unmatched (for QA) ────────────────────────────
    flag_totals = Counter()
    origin_totals = Counter()
    origin_country_totals = Counter()
    for d in drugs_out:
        for k, v in d["flags"].items():
            if v is True:
                flag_totals[k] += 1
            elif k == "antei_kakuho" and v:
                flag_totals[k] += 1
            elif k == "keizai_anpo" and v:
                flag_totals[k] += 1
            elif k == "supply_status" and v:
                flag_totals[f"supply_{v}"] += 1
        if d.get("api_origin"):
            origin_totals["with_origin_data"] += 1
            # Per-drug country flags (collapsed across disclosing companies)
            iso_all: set[str] = set()
            for o in d["api_origin"]:
                for iso in o["country_iso"]:
                    iso_all.add(iso)
                    origin_country_totals[iso] += 1
            if iso_all == {"JP"}:
                origin_totals["jp_only"] += 1
            elif "JP" in iso_all:
                origin_totals["jp_plus_overseas"] += 1
            else:
                origin_totals["overseas_only"] += 1
    stats = {
        "generated_at": date.today().isoformat(),
        "yakka_total": len(drugs_out),
        "source_row_counts": {
            "futasaisan_r6": len(f_r6),
            "futasaisan_r7": len(f_r7),
            "kisoteki_r7":   len(kis),
            "antei_kakuho":  len(ak),
            "form1":         len(form1),
            "jga":           len(jga),
            "kyokyu_jokyo":  len(kyokyu),
        },
        "flag_totals": dict(flag_totals),
        "origin_totals": dict(origin_totals),
        "origin_country_totals": dict(origin_country_totals.most_common()),
        "match_stats": dict(match_stats),
        "sources": SOURCES,
    }
    (DIST / "stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    unmatched["form1"] = form1_unmatched
    unmatched["jga"] = jga_unmatched
    unmatched["kyokyu_jokyo"] = kyokyu_unmatched
    (DIST / "unmatched.json").write_text(
        json.dumps(unmatched, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # ───── Report ──────────────────────────────────────────────────
    print()
    print("=" * 60)
    print(f"OUTPUT → {DIST}")
    print(f"  drugs.json   {(DIST / 'drugs.json').stat().st_size:,} bytes")
    print(f"  index.json   {(DIST / 'index.json').stat().st_size:,} bytes")
    print(f"  stats.json   {(DIST / 'stats.json').stat().st_size:,} bytes")
    print()
    print("Flag totals (drugs):")
    for k, v in flag_totals.items():
        print(f"  {k:<20} {v}")
    print()
    print("Match stats (source rows):")
    for k, v in sorted(match_stats.items()):
        print(f"  {k:<35} {v}")


def _flag_summary(flags: dict) -> str:
    """Tiny string summary of flags, packed into the search index.
    Layout: 7 chars total.
      [0] futa_r6  (0/1)
      [1] futa_r7  (0/1)
      [2] kisoteki (0/1)
      [3] saitei_yakka (0/1)
      [4] keizai_anpo  (0/1)
      [5] antei_kakuho A/B/C/-
      [6] supply_status L/S/-  (Limited/Stopped/normal)
    """
    ss = flags.get("supply_status")
    return "".join([
        "1" if flags.get("futasaisan_r6")   else "0",
        "1" if flags.get("futasaisan_r7")   else "0",
        "1" if flags.get("kisoteki_r7")     else "0",
        "1" if flags.get("saitei_yakka_r7") else "0",
        "1" if flags.get("keizai_anpo")     else "0",
        flags.get("antei_kakuho") or "-",
        ss[0].upper() if ss else "-",
    ])


if __name__ == "__main__":
    build()
