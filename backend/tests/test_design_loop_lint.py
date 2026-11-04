"""Prompt Linter tests (design-reasoning loop, step 5).

Pure rules, zero LLM, deterministic and idempotent. Spec amendment v1.1:
the linter VALIDATES the text block (Flow bakes the typography) instead of
banning text.
"""

from __future__ import annotations

from app.agents.design_loop.lint import lint_prompt


# --------------------------------------------------------------------------- #
# banned filler
# --------------------------------------------------------------------------- #

def test_banned_filler_is_stripped():
    result = lint_prompt(
        "A poster of Aurora Headphones, ultra HD, 8K, masterpiece, high quality, "
        "on a studio pedestal."
    )
    lowered = result.text.lower()
    for phrase in ("ultra hd", "8k", "masterpiece", "high quality"):
        assert phrase not in lowered
    assert "aurora headphones" in lowered
    assert "studio pedestal" in lowered
    assert "ultra hd" in result.removed or "8k" in result.removed


def test_filler_removal_never_eats_words():
    # The banned token must not match inside a longer word (sk8, bake4k...).
    result = lint_prompt("A skateboard deck poster with sk8 culture vibes, 8k quality.")
    assert "skateboard" in result.text.lower()
    assert "sk8" in result.text.lower()


def test_punctuation_artifacts_are_tidied():
    result = lint_prompt("Crisp studio shot, 8K, ultra-high resolution, soft light.")
    assert ", ," not in result.text
    assert " ,." not in result.text
    assert result.text.count(",,") == 0


# --------------------------------------------------------------------------- #
# duplicated clauses
# --------------------------------------------------------------------------- #

def test_duplicated_sentences_are_collapsed():
    result = lint_prompt(
        "The product sits on a marble plinth. The light is soft and warm. "
        "The light is soft and warm. Shot at eye level."
    )
    assert result.text.lower().count("the light is soft and warm") == 1
    assert result.removed and "duplicated" in result.removed[0]


# --------------------------------------------------------------------------- #
# contradictions
# --------------------------------------------------------------------------- #

def test_contradiction_pairs_warn():
    result = lint_prompt("A dark, bright scene with moody shadows and vivid highlights.")
    assert any("contradiction" in w and "dark" in w for w in result.warnings)


def test_no_contradiction_no_warning():
    result = lint_prompt("A dark scene with moody shadows and a warm rim light.")
    assert not any("contradiction" in w for w in result.warnings)


# --------------------------------------------------------------------------- #
# text-block validation (spec amendment v1.1: Flow bakes the typography)
# --------------------------------------------------------------------------- #

def test_text_block_words_present_no_warning():
    spec = {"headline": "Limited Time", "cta_text": "Shop Now", "discount_tag": "Save 30%"}
    result = lint_prompt(
        'Render the integrated poster typography exactly: bold display headline '
        '"Limited Time", a promotional badge claim reading "Save 30%", and a '
        'call-to-action button "Shop Now".'
    )
    assert not any("text block" in w for w in lint_prompt(result.text, spec).warnings)


def test_text_block_missing_words_warn_never_block():
    spec = {"headline": "Limited Time Sale", "cta_text": "Shop Now"}
    result = lint_prompt("A serene studio scene with soft daylight.")
    out = lint_prompt(result.text, spec)
    assert any("headline" in w for w in out.warnings)
    assert any("cta_text" in w for w in out.warnings)
    # Warnings never block: the linted text is still returned for Flow.
    assert out.text


def test_absent_spec_skips_validation():
    result = lint_prompt("A serene studio scene with soft daylight.", None)
    assert not any("text block" in w for w in result.warnings)


# --------------------------------------------------------------------------- #
# length cap
# --------------------------------------------------------------------------- #

def test_length_cap_truncates_at_sentence_boundary():
    words = [
        "marble", "teak", "brass", "linen", "satin", "veneer", "concrete",
        "glass", "suede", "walnut",
    ]
    long_prompt = " ".join(
        f"The product sits on a {adj} plinth under a soft warm key light."
        for adj in words
    ) * 10
    result = lint_prompt(long_prompt, max_chars=600)
    assert len(result.text) <= 600
    assert any("truncated" in w for w in result.warnings)


def test_within_cap_never_truncated():
    result = lint_prompt("A short scene.", max_chars=600)
    assert result.text == "A short scene."
    assert not any("truncated" in w for w in result.warnings)


# --------------------------------------------------------------------------- #
# invariants
# --------------------------------------------------------------------------- #

def test_lint_is_idempotent():
    raw = (
        "A commercial poster for Aurora Headphones, 8K, ultra HD, on a "
        "marble plinth. Bold display headline. Bold display headline."
    )
    first = lint_prompt(raw)
    second = lint_prompt(first.text)
    assert first.text == second.text


def test_lint_is_deterministic():
    raw = "A commercial poster, 8K, masterpiece, studio pedestal."
    assert lint_prompt(raw).text == lint_prompt(raw).text


def test_lint_never_empty_for_nonempty_input():
    result = lint_prompt("8K, masterpiece, ultra HD, high quality")
    assert result.text  # filler-only input still yields usable text


def test_empty_input_passes_through():
    result = lint_prompt("")
    assert result.text == ""
    assert result.removed == []
