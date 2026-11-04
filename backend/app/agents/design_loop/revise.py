"""Prompt Reviser + critique loop (design-reasoning loop, step 7).

The Vision Critic's flags drive a targeted rewrite of the scene paragraph and
ONE re-render of the active aspect, at most 2 rounds. The deterministic
flag→directive mapping works offline (pure, testable); the live one-shot
Gemini polish runs only when a key is present. Improvement-gated adoption:
a round that does not improve the score is discarded — the latest GOOD render
ships (D-10). The loop is a strict NO-OP offline.

This module never raises and never touches network itself: rendering and
liveness are injected callables.
"""

from __future__ import annotations

from typing import Callable, Optional

from app.llm.gemini import is_live, stream_completion

# Flag → the concrete creative fix the revised prompt must request.
FLAG_DIRECTIVES: dict[str, str] = {
    "product too small": (
        "Move the camera closer so the product fills more of the frame and "
        "reads as the clear hero of the composition."
    ),
    "product blends into backdrop": (
        "Separate the product from the backdrop with a stronger tonal "
        "contrast and a subtle rim light around its silhouette."
    ),
    "reserved zone occupied": (
        "Keep the reserved text-safe zone completely empty: move every prop, "
        "highlight and shadow out of it."
    ),
    "background busy": (
        "Simplify the background: fewer props, softer depth falloff, cleaner "
        "negative space around the product."
    ),
    "flat tonal balance": (
        "Add a gentle light gradation with soft highlights and shadows so "
        "the scene does not read flat."
    ),
}

_REVISION_MARKER = "Revision focus:"

_REVISER_PROMPT = """You are the prompt reviser for an ad studio. The poster
rendered from the prompt below was critiqued; rewrite the SCENE paragraph to
fix exactly the listed problems. Keep the typography block (headline, badge
claim, CTA) EXACTLY as-is — another component owns it. Return ONLY the revised
prompt, no commentary.

Flags to fix: {flags}
Critique measures: {measures}

Prompt to revise:
{prompt}
"""


def map_flags_to_directives(flags: list[str]) -> list[str]:
    """Known flags → deduped directives in flag order. Unknown flags ignored."""
    seen: set[str] = set()
    out: list[str] = []
    for flag in flags or []:
        directive = FLAG_DIRECTIVES.get(str(flag).strip())
        if directive and directive not in seen:
            seen.add(directive)
            out.append(directive)
    return out


def _split_revision_block(text: str) -> tuple[str, str | None]:
    """Return (base, existing-revision-block) so revision is idempotent."""
    marker_index = text.find(_REVISION_MARKER)
    if marker_index == -1:
        return text, None
    base = text[:marker_index].rstrip()
    return base, text[marker_index:]


def revise_prompt(prompt: str, critique: dict) -> str:
    """Deterministic offline revision: replace any previous revision block
    with directives mapped from the CURRENT flags. No flags → base prompt
    unchanged (previous block dropped). Never raises."""
    prompt = str(prompt or "")
    critique = critique or {}
    flags = critique.get("flags") or []
    base, _existing = _split_revision_block(prompt)
    directives = map_flags_to_directives(flags)
    if not directives:
        return base
    block = _REVISION_MARKER + " " + " ".join(directives)
    return f"{base}\n\n{block}"


def revise_prompt_live(prompt: str, critique: dict) -> Optional[str]:
    """One-shot Gemini polish of the deterministic revision. Returns None on
    any failure / when offline (D-10) — callers keep the deterministic text."""
    if not is_live():
        return None
    try:
        flags = ", ".join(str(f) for f in (critique.get("flags") or [])) or "none"
        measures = str(critique.get("measures") or {})
        rewritten = stream_completion(
            "compliance_critic",
            _REVISER_PROMPT.format(flags=flags, measures=measures, prompt=prompt),
        )
        text = (rewritten or "").strip()
        return text or None
    except Exception:
        return None


def run_critique_rounds(
    prompt: str,
    critique: dict,
    *,
    render_again: Callable[[str], tuple[dict, dict | None]],
    adopt: Optional[Callable[[dict], None]] = None,
    max_rounds: int = 2,
    min_score: int = 70,
    is_live_fn: Callable[[], bool] = is_live,
) -> tuple[str, dict, int]:
    """Critique→revise loop on the active aspect. Returns (final_prompt,
    final_critique, rounds_used).

    ``render_again(prompt)`` must re-render the active aspect with the given
    prompt and re-critique it, returning ``(new_critique, artifacts)`` where
    ``artifacts`` is None when the render failed (D-10: keep the previous one).
    Nothing is persisted until ``adopt(artifacts)`` fires — a round that does
    not IMPROVE the score is discarded and the latest good render ships. The
    loop always stops after ``max_rounds``. Offline (``is_live_fn`` False) it
    is a no-op: zero rounds, inputs returned unchanged.
    """
    rounds = 0
    while rounds < max_rounds and is_live_fn():
        try:
            if (critique.get("score", 100) or 100) >= min_score:
                break
            flags = critique.get("flags") or []
            if not flags:
                break
        except Exception:
            break

        rounds += 1
        deterministic = revise_prompt(prompt, critique)
        revised = revise_prompt_live(deterministic, critique) or deterministic
        try:
            new_critique, artifacts = render_again(revised)
        except Exception:
            new_critique, artifacts = None, None

        if not isinstance(new_critique, dict) or artifacts is None:
            break  # render failed → latest good ships
        try:
            improved = (new_critique.get("score", 0) or 0) >= (critique.get("score", 0) or 0)
        except Exception:
            improved = False
        if improved:
            critique = new_critique
            prompt = revised
            if adopt is not None:
                try:
                    adopt(artifacts)
                except Exception:
                    pass  # D-10: persistence problems never fail a run
        else:
            break  # a worse render ends the loop; the good one already shipped
    return prompt, critique, rounds
