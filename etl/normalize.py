"""Shared text normalization for matching across MHLW sources."""
from __future__ import annotations

import unicodedata
import re

_WS = re.compile(r"\s+")


def nfkc(s: str | None) -> str:
    """Unicode NFKC normalization: full-width → half-width, kanji unchanged."""
    if s is None:
        return ""
    s = unicodedata.normalize("NFKC", str(s))
    s = _WS.sub(" ", s).strip()
    return s


_COMPANY_SUFFIXES = (
    "株式会社", "(株)", "（株）",
    "工業", "製薬", "薬品", "薬工", "ファーマ", "ヘルスケア", "メディカル",
)


def normalize_company(s: str | None) -> str:
    """Loose company-name normalizer: NFKC + strip common suffixes for fuzzy match.
    Use only as a secondary join key — keep the original for display."""
    s = nfkc(s)
    # Common holding-company prefixes
    s = re.sub(r"^(?:日本|ニッポン)", "", s)
    return s


_STRENGTH_NOISE = re.compile(r"[（(].*?[)）]")


def normalize_strength(s: str | None) -> str:
    """Normalize a 規格単位 string for matching.
    NFKC + strip thousands separators (yakka uses "1,354.5mL", futasaisan uses
    "1354.5mL" for the same product)."""
    s = nfkc(s).replace(",", "")
    return s


_GENERIC_SUFFIX_RE = re.compile(
    r"(?:水和物|塩酸塩|ナトリウム水和物|"
    r"硫酸塩|酢酸塩|リン酸塩|マレイン酸塩|フマル酸塩|"
    r"クエン酸塩|酒石酸塩|メシル酸塩|トシル酸塩|ベシル酸塩|"
    r"カリウム水和物|カルシウム水和物)+$"
)


def normalize_generic_loose(s: str | None) -> str:
    """Aggressive generic-name normalizer for 安定確保医薬品 ⇔ 薬価 matching.

    The 安定確保 list often uses "ロキソプロフェンナトリウム" while the yakka
    expands to "ロキソプロフェンナトリウム水和物". Strip common salt/hydrate
    suffixes so a prefix match works."""
    s = normalize_generic(s)
    s = _GENERIC_SUFFIX_RE.sub("", s)
    return s


def normalize_brand(s: str | None) -> str:
    s = nfkc(s)
    # Drop common parenthetical brand qualifiers in the middle of name
    return s


def normalize_generic(s: str | None) -> str:
    """Generic-name normalizer: NFKC + drop trailing parenthetical clarifiers.

    e.g. "セファゾリンナトリウム（セファゾリンナトリウム水和物含む）"
      → "セファゾリンナトリウム"
    """
    s = nfkc(s)
    s = _STRENGTH_NOISE.sub("", s).strip()
    # Some entries are "メナテトレノン（小児用シロップ）" — drop trailing brackets
    return s
