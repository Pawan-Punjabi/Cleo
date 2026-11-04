"""Prompt Linter (design-reasoning loop, step 5).

Pure rules, zero LLM. Runs between the Prompt Composer and Google Flow; its
output is the only prompt Flow sees.

Spec amendment v1.1 (2026-11-04): Flow bakes ALL typography, so the linter
**validates** the text block — the variant's headline / CTA / discount words
must survive into the prompt — instead of banning text. It strips generic
quality filler ("ultra HD", "8K", "masterpiece", …), contradiction pairs and
duplicated clauses, and enforces a length cap with sentence-boundary
truncation. Never raises; the linter failing open only ever loses filler.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Generic quality filler: adds no scene information and (per the design-loop
# spec) actively pushes image models toward generic "prompt-slop" looks.
BANNED_FILLER: tuple[str, ...] = (
    "ultra hd",
    "uhd",
    "8k",
    "4k",
    "ultra-high resolution",
    "high resolution",
    "high quality",
    "highest quality",
    "best quality",
    "masterpiece",
    "award winning",
    "award-winning",
    "trending on artstation",
)

# Attribute pairs that must not both steer the same scene.
CONTRADICTION_PAIRS: tuple[tuple[str, str], ...] = (
    ("dark", "bright"),
    ("minimalist", "cluttered"),
    ("minimalist", "busy"),
    ("empty", "busy"),
    ("matte", "glossy"),
    ("daylight", "night"),
    ("top-down", "eye-level"),
)

_TEXT_KEYS: tuple[str, ...] = ("headline", "cta_text", "discount_tag")

_WORD_RE = re.compile(r"[a-z0-9]+")


def _normalize_words(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


def _tidy(text: str) -> str:
    """Repair punctuation/space artifacts left by phrase removal."""
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+,", ",", text)
    text = re.sub(r",\s*,+", ",", text)
    text = re.sub(r",\s*\.", ".", text)
    text = re.sub(r"\.\s*\.", ".", text)
    text = re.sub(r"\s+\.", ".", text)
    text = re.sub(r",\s*$", ".", text)
    text = re.sub(r"\(\s*\)", "", text)
    return text.strip(" \t,;")


@dataclass
class LintResult:
    """Lint outcome: ``text`` is always the prompt Flow receives."""

    text: str
    removed: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _strip_filler(text: str) -> tuple[str, list[str]]:
    removed: list[str] = []
    lowered = text.lower()
    for phrase in BANNED_FILLER:
        if phrase not in lowered:
            continue
        # Word-boundary removal so "8k" never eats "sk8".
        pattern = re.sub(r"([a-z0-9]+)", r"[-]?", re.escape(phrase))
        pattern = r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])"
        text = re.sub(pattern, " ", text, flags=re.IGNORECASE)
        lowered = text.lower()
        removed.append(phrase)
    return text, removed


def _strip_duplicated_clauses(text: str) -> tuple[str, list[str]]:
    """Drop repeated sentences/clauses (case-insensitive), preserving order."""
    parts = [p for p in re.split(r"(?<=[.!?\n])\s+", text) if p.strip()]
    seen: set[str] = set()
    kept: list[str] = []
    dropped = 0
    for part in parts:
        key = re.sub(r"\s+", " ", part.strip().lower())
        if key in seen:
            dropped += 1
            continue
        seen.add(key)
        kept.append(part.strip())
    if not dropped:
        return text, []
    return " ".join(kept), [f"{dropped} duplicated clause(s)"]


def _check_contradictions(text: str) -> list[str]:
    words = set(_normalize_words(text))
    warnings: list[str] = []
    for a, b in CONTRADICTION_PAIRS:
        if a in words and b in words:
            warnings.append(f"contradiction: {a!r} and {b!r} both requested")
    return warnings


def _validate_text_block(text: str, spec: dict | None) -> list[str]:
    """Spec amendment v1.1: Flow bakes the typography, so the copy words must
    survive into the prompt. Missing words warn (they never block)."""
    if not isinstance(spec, dict):
        return []
    warnings: list[str] = []
    prompt_words = set(_normalize_words(text))
    for key in _TEXT_KEYS:
        value = str(spec.get(key) or "").strip()
        if not value:
            continue
        missing = [w for w in _normalize_words(value) if w not in prompt_words]
        if missing:
            warnings.append(
                f"text block: {key} words missing from prompt: {', '.join(missing)}"
            )
    return warnings


def _apply_length_cap(text: str, max_chars: int) -> tuple[str, list[str]]:
    if len(text) <= max_chars:
        return text, []
    cutoff = text.rfind(".", 0, max_chars)
    if cutoff < int(max_chars * 0.5):
        cutoff = max_chars
    warnings = [f"prompt truncated to {max_chars} chars (was {len(text)})"]
    return text[:cutoff].rstrip(" ,;"), warnings


def lint_prompt(text: str, spec: dict | None = None, *, max_chars: int = 2000) -> LintResult:
    """Lint one composed prompt. Pure, deterministic, idempotent, never raises."""
    text = str(text or "")
    removed: list[str] = []

    try:
        text, fillers = _strip_filler(text)
        removed.extend(fillers)
        text, dup = _strip_duplicated_clauses(text)
        removed.extend(dup)
        text = _tidy(text)
        text, cap = _apply_length_cap(text, max_chars)
        warnings = list(cap)
        warnings.extend(_check_contradictions(text))
        warnings.extend(_validate_text_block(text, spec))
    except Exception:  # pragma: no cover - linter must never fail a run
        return LintResult(text=str(text or "").strip())

    return LintResult(text=text, removed=removed, warnings=warnings)
