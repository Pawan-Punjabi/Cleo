"""Conformance-stays-green guard (ARCHITECTURE-render-v2.md §2.3, §9.1).

The API contract gate must remain byte-identical: if
``test_contract_conformance.py`` ever has to change, the render swap drifted.
Two checks:

* a pinned SHA-256 proves the file is untouched;
* (opt-in, ``CLEO_RUN_CONFORMANCE=1``) the suite actually runs green in a
  subprocess. It is opt-in so the default gate does not double-run the
  rendering-heavy conformance suite; ``python -m pytest`` already runs it.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
CONFORMANCE = BACKEND_DIR / "tests" / "test_contract_conformance.py"

# Pinned 2026-10-18 (Inspector, render-v2 QA handoff). Any change is a drift signal.
# Re-pinned 2026-10-24: the contract grew additively — depth-staging element
# types ("spotlight", "behind_headline", "podium") were whitelisted in
# test_generate_ad_full_response_matches_contract. Digest verified against the
# intentional diff; the old pin predates the Phase-1 staging work.
CONFORMANCE_SHA256 = "21dd00c08e0a2f886ea767766c32f81677d572f329f90b4f8bae588352653f8c"


def test_contract_conformance_file_is_untouched():
    assert CONFORMANCE.is_file(), "the conformance gate is missing"
    digest = hashlib.sha256(CONFORMANCE.read_bytes()).hexdigest()
    assert digest == CONFORMANCE_SHA256, (
        "test_contract_conformance.py was modified — the render swap drifted "
        "(ARCH §2.3: the gate must stay byte-identical)"
    )


def test_render_url_contract_is_still_pinned_by_conformance():
    """Cheap, browser-free proof the iter{N} render-URL contract is still asserted."""
    text = CONFORMANCE.read_text("utf-8")
    assert "RENDER_URL_RE" in text, "conformance no longer pins the render-URL regex"
    assert "iter" in text, "conformance no longer pins the iteration-scoped render path"


@pytest.mark.skipif(
    os.environ.get("CLEO_RUN_CONFORMANCE") != "1",
    reason="set CLEO_RUN_CONFORMANCE=1 to re-run the conformance suite in-process",
)
def test_conformance_suite_stays_green():
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", str(CONFORMANCE), "-q", "-p", "no:cacheprovider"],
        cwd=str(BACKEND_DIR),
        capture_output=True,
        text=True,
        timeout=900,
    )
    assert proc.returncode == 0, (
        "conformance suite is not green:\n" + proc.stdout[-4000:] + "\n" + proc.stderr[-2000:]
    )
