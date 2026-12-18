"""Hopper Line — language identification (Station 2, Agent C).

Primary detector: ``fast-langdetect`` (fastText lid.176) — fast, broad coverage.
Tiebreak / short-text detector: ``lingua`` — slower but far more accurate on
short or mixed snippets, restricted to a curated language set relevant to this
corpus (Russian / Ukrainian / Bulgarian / English / German / Swedish / French).

Both detectors are CPU-only. The public API returns ranked
``[{"lang": "ru", "conf": 0.97}, ...]`` lists keyed by ISO-639-1 codes.

Robust to empty input, pre-reform Cyrillic orthography, and arbitrary control
characters: fastText raises on embedded newlines, so all text is sanitized to a
single line before detection.
"""
from __future__ import annotations

import re
from typing import Optional

from fast_langdetect import detect as _ft_detect
from lingua import Language, LanguageDetectorBuilder

# ---------------------------------------------------------------------------
# Tunable thresholds.
# ---------------------------------------------------------------------------
#: Texts shorter than this (after sanitizing) are "short" → use lingua tiebreak.
SHORT_TEXT_CHARS = 60
#: fastText top score below this is "low confidence" → consult lingua.
LOW_CONF_SCORE = 0.55
#: Top-k languages requested from each detector.
TOP_K = 3
#: Lingua confidence floor — values below this are dropped from the ranking.
LINGUA_MIN_CONF = 0.05
#: Max characters fed to a single detection call (cheap guard on huge pages).
MAX_DETECT_CHARS = 20_000

#: Curated language set for the lingua tiebreak detector (this corpus's reality:
#: Imperial/Soviet Russian, Ukrainian, Bulgarian, plus common Western languages).
_LINGUA_LANGUAGES = (
    Language.RUSSIAN,
    Language.UKRAINIAN,
    Language.BULGARIAN,
    Language.ENGLISH,
    Language.GERMAN,
    Language.SWEDISH,
    Language.FRENCH,
)

#: Whitespace/control-char collapse pattern (fastText rejects embedded newlines).
_WS_RE = re.compile(r"\s+")

# Build the lingua detector once (model load is the expensive part). Lazily
# initialised so importing this module never blocks if lingua is unavailable.
_lingua_detector = None


def _get_lingua():
    """Return the shared lingua detector, building it on first use."""
    global _lingua_detector
    if _lingua_detector is None:
        _lingua_detector = (
            LanguageDetectorBuilder.from_languages(*_LINGUA_LANGUAGES).build()
        )
    return _lingua_detector


def _sanitize(text: str) -> str:
    """Collapse all whitespace to single spaces and trim.

    fastText raises ``ValueError`` on embedded newlines; this also bounds the
    detection cost on very long pages.
    """
    if not text:
        return ""
    cleaned = _WS_RE.sub(" ", text).strip()
    return cleaned[:MAX_DETECT_CHARS]


def _fasttext_rank(text: str) -> list[dict]:
    """Ranked languages from fastText. Returns ``[]`` on empty/failed input."""
    if not text:
        return []
    try:
        raw = _ft_detect(text, k=TOP_K)
    except Exception:
        return []
    out: list[dict] = []
    for item in raw:
        lang = str(item.get("lang", "")).lower()
        score = float(item.get("score", 0.0))
        if lang:
            out.append({"lang": lang, "conf": round(score, 4)})
    return out


def _lingua_rank(text: str) -> list[dict]:
    """Ranked languages from lingua over the curated set. ``[]`` on failure."""
    if not text:
        return []
    try:
        cv = _get_lingua().compute_language_confidence_values(text)
    except Exception:
        return []
    out: list[dict] = []
    for c in cv:
        conf = float(c.value)
        if conf < LINGUA_MIN_CONF:
            continue
        code = c.language.iso_code_639_1.name.lower()
        out.append({"lang": code, "conf": round(conf, 4)})
    out.sort(key=lambda d: -d["conf"])
    return out[:TOP_K]


def detect_languages(text: str) -> list[dict]:
    """Detect the language(s) of a single text snippet.

    Strategy:
      * fastText is the primary, fast detector.
      * If the text is short (``< SHORT_TEXT_CHARS``) **or** fastText's top score
        is low (``< LOW_CONF_SCORE``) **or** fastText returned nothing, defer to
        lingua's curated-set detector as a tiebreak.
      * If lingua also yields nothing, fall back to whatever fastText produced.

    Returns a ranked list ``[{"lang": "ru", "conf": 0.97}, ...]`` (ISO-639-1
    codes). Empty/whitespace input returns ``[]``.
    """
    clean = _sanitize(text)
    if not clean:
        return []

    ft = _fasttext_rank(clean)
    top_conf = ft[0]["conf"] if ft else 0.0
    needs_tiebreak = (
        len(clean) < SHORT_TEXT_CHARS
        or top_conf < LOW_CONF_SCORE
        or not ft
    )

    result = ft
    if needs_tiebreak:
        ling = _lingua_rank(clean)
        if ling:
            result = ling
    return _disambiguate_uk_ru(clean, result)


#: Ukrainian-only letters (absent from Russian, modern or pre-reform).
_UK_ONLY = frozenset("їєґ")
#: Russian-only letters (absent from Ukrainian), incl. pre-reform yat/fita/izhitsa.
#: ``і`` is deliberately EXCLUDED — it is shared by Ukrainian AND pre-reform Russian.
_RU_ONLY = frozenset("ыэъёѣѳѵ")


def _disambiguate_uk_ru(text: str, ranked: list[dict]) -> list[dict]:
    """Fix lingua's pre-reform-Russian → Ukrainian confusion.

    lingua reads pre-reform Russian orthography (decimal ``і``, yat ``ѣ``, hard-sign
    word endings) as Ukrainian. When the top two candidates are exactly {uk, ru},
    decide by script-EXCLUSIVE letters: ``ї/є/ґ`` ⇒ Ukrainian; ``ы/э/ъ/ё`` + pre-reform
    ``ѣ/ѳ/ѵ`` ⇒ Russian. Reorders so the winner ranks first (confidences preserved);
    a tie or any other language pair is left untouched.
    """
    if len(ranked) < 2 or {ranked[0]["lang"], ranked[1]["lang"]} != {"uk", "ru"}:
        return ranked
    low = text.lower()
    uk = sum(low.count(c) for c in _UK_ONLY)
    ru = sum(low.count(c) for c in _RU_ONLY)
    if uk == ru:
        return ranked
    winner = "uk" if uk > ru else "ru"
    return sorted(ranked, key=lambda r: (r["lang"] != winner, -r["conf"]))


def detect_doc_languages(texts: list[str]) -> list[dict]:
    """Aggregate per-page detections into a document-level ranked language list.

    Each non-empty page text is detected independently; the top language of each
    page casts a vote (weighted by its confidence), and remaining languages cast
    fractional weighted votes. The aggregate is normalized to confidences summing
    to ~1.0 and returned ranked.

    Voting (rather than naive concatenation) keeps a few long pages from drowning
    out the rest and degrades gracefully on mixed-language documents.
    """
    if not texts:
        return []

    weights: dict[str, float] = {}
    n_voted = 0
    for raw in texts:
        ranked = detect_languages(raw)
        if not ranked:
            continue
        n_voted += 1
        # Primary language gets full weight; trailing langs get their own conf.
        for rank_pos, entry in enumerate(ranked):
            lang = entry["lang"]
            conf = entry["conf"]
            # Down-weight lower-ranked languages so the page's primary dominates.
            vote = conf * (1.0 if rank_pos == 0 else 0.5)
            weights[lang] = weights.get(lang, 0.0) + vote

    if not weights:
        return []

    total = sum(weights.values())
    if total <= 0:
        return []
    ranked = sorted(
        ({"lang": lang, "conf": round(w / total, 4)} for lang, w in weights.items()),
        key=lambda d: -d["conf"],
    )
    return ranked


# ---------------------------------------------------------------------------
# Smoke test on representative snippets.
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import json

    print("=" * 70)
    print("language.py smoke test")
    print("=" * 70)

    samples: dict[str, str] = {
        "russian": (
            "Отчет по Главному тюремному управлению за тысяча восемьсот "
            "восемьдесят второй год содержит подробную статистику."
        ),
        "english": (
            "This is a plain English paragraph about prison administration "
            "statistics for the reporting year."
        ),
        "pre_reform_ru": (
            "Въ началѣ сего отчета приводятся свѣдѣнія о числѣ "
            "заключённыхъ и расходахъ казны за минувшій годъ."
        ),
        "mixed_en_ru": (
            "Summary table follows. Сводная таблица приводится ниже "
            "с указанием численности населения по губерниям."
        ),
        "short_ru": "Это короткий текст.",
        "empty": "",
    }

    for name, txt in samples.items():
        res = detect_languages(txt)
        print(f"\n[{name}] -> {json.dumps(res, ensure_ascii=False)}")

    print("\n" + "-" * 70)
    print("detect_doc_languages (sampled pages):")
    doc_texts = [
        samples["russian"],
        samples["pre_reform_ru"],
        samples["mixed_en_ru"],
        samples["english"],
        samples["short_ru"],
    ]
    doc_res = detect_doc_languages(doc_texts)
    print(json.dumps(doc_res, ensure_ascii=False, indent=2))
