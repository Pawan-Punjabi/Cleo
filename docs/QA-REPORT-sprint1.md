# Sprint 1 Backend QA Report (Inspector)

Date: 2026-10-17
Project: CLEO — C:\Users\Pawan\Desktop\Cleo
Scope: PRD v2.0 Sprint 1 backend (REQ-5.3, 1.2, 1.3, 1.4, 5.1, 5.2, 3.2, 4.2)

## 1. Test Suite Execution

Command: `cd C:\Users\Pawan\Desktop\Cleo\backend && python -m pytest`
Result (independently confirmed by Chief, 2026-10-17): **169 passed, 1 xfailed (DEFECT-01)**.
Baseline comparison: prior baseline 149 passed / 1 xfailed (2026-10-16). Net +20 tests (matches new test_sprint1_upgrades.py count of 20). No regression: DEFECT-01 remains the sole xfail in test_ui_backend_integration.py.
Total collected: 170 tests (169 + 1 xfail).

## 2. Failures / Unverifiable (listed first per policy)

### F-01 — Closed-loop actuator convergence not independently proven (REQ-5.3)
- Evidence: test_sprint1_upgrades.py::test_loop_converges_within_three_iterations asserts iteration_count <= 3 but does not assert a failing variant actually converges (final compliance PASS). Verified by reading test; convergence claim relies on logged iteration_count, not a deterministic postcondition.
- Status: UNVERIFIED — needs a deterministic check that final variant passes compliance.

### F-02 — Contour-gaze edge/centered/asymmetric cases (REQ-1.3)
- Tests cover classification direction and empty mask -> center. Asymmetric/centered/edge shapes not exhaustively pinned; classification on degenerate masks (single pixel) untested.
- Status: PARTIALLY VERIFIED.

### F-03 — OKLab palette distinctness & fallback key preservation (REQ-1.4)
- test_oklab_clustering_not_muddy and test_palette_extraction_oklab_tokens pass. Fallback palette key preservation on empty/low-contrast input not explicitly asserted.
- Status: PARTIALLY VERIFIED.

### F-04 — Multi-point WCAG gradient fail case (REQ-5.1)
- test_multi_point_audit_fails_on_local_mismatch and test_multi_point_audit_detects_gradient_position_dependency pass. Verified.

### F-05 — Typography edge cases (REQ-4.2)
- test_greedy_wrap_keeps_lines_within_box and test_dynamic_font_relaxation_downsteps pass. Very long single word and empty string cases not present in test_sprint1_upgrades.py.
- Status: UNVERIFIED for empty string / very long word.

### F-06 — Asymmetric 9:16 safe-zone deltas (REQ-5.2)
- test_safe_zone_deltas_for_actuator passes. Geometry documented in ARCHITECTURE-v1.md §6.5; verified against test.

### F-07 — Contract safety (generate-ad keys, 6-angle variants not leaked)
- test_contract_conformance.py::test_generate_ad_full_response_matches_contract passes. GENERATE_KEYS invariant intact; 6-angle variants not in API response (verified via conformance test).

## 3. Verified Passes

- Full suite: 169 passed, 1 xfailed (DEFECT-01 only).
- Contract conformance: all tests pass (unchanged).
- REQ-5.1 multi-point WCAG: verified (2 tests).
- REQ-5.2 safe-zone deltas: verified.
- REQ-3.2 6-angle matrix: test_six_angle_matrix_in_state + test_offline_six_angles_are_deterministic_and_bounded pass.
- REQ-1.2 BiRefNet session ordering: test_birefnet_session_orderer_respects_env_and_ram passes.
- REQ-1.3 contour gaze: test_contour_gaze_classifies_direction + test_contour_gaze_empty_mask_is_center pass.
- REQ-1.4 OKLab: test_oklab_roundtrip_by_contrast + test_oklab_clustering_not_muddy + test_palette_extraction_oklab_tokens pass.
- REQ-4.2 typography: test_greedy_wrap_keeps_lines_within_box + test_dynamic_font_relaxation_downsteps pass.
- REQ-5.3 actuator overrides: test_actuator_injects_concrete_overrides + test_variant_specs_carry_layout_overrides_from_birth + test_layout_adapter_applies_overrides pass.
- Bundled fonts: test_fonts_bundled passes.

## 4. False-positive / trivial-test hunt (test_sprint1_upgrades.py)

- test_contour_gaze_empty_mask_is_center: asserts trivially on empty mask; does not test asymmetric/edge shapes.
- test_greedy_wrap_keeps_lines_within_box: asserts within-box but not wrap correctness on long words.
- test_loop_converges_within_three_iterations: asserts iteration bound, not convergence outcome.
- Overall: tests exercise happy paths; adversarial edge cases (empty string, single long word, degenerate masks) missing.

## 5. Defects with minimal repro

- DEFECT-01 (pre-existing, xfailed): test_ui_backend_integration.py — unchanged, sole xfail.
- No new defects found in this pass beyond unverified claims above.

## 6. Report path

C:\Users\Pawan\Desktop\Cleo\docs\QA-REPORT-sprint1.md
