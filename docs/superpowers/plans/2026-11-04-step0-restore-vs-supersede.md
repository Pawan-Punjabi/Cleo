# Step 0 — Restore-vs-Supersede Audit (2026-11-04)

**Base:** checkpoint `62a096a` (parallel-session rewrite of `art_director.py`)
**Decision axis (spec amendment v1.1):** **copy-as-data** (strings/keys that feed
the Flow prompt text block or the API contract → restore) vs **copy-as-drawing**
(machinery that only existed to render the PIL/HTML text layer → deleted with
that layer in Phase B).
**Gate result:** 320 passed / 0 failed (was 307 passed / 13 failed).

## Disposition table

| Removed feature | Disposition | Reason |
|---|---|---|
| `variant_id` on both variant specs | **Restore-as-data** | API-contract §4.4 key; identity for active-variant selection; travels into the Flow text block. |
| Six-angle psychology matrix (`ANGLE_KEYS`, `_offline_six_angles`, `_llm_six_angles_if_configured`) + `state["variants"]` | **Restore-as-data** | Copy diversity is data, not drawing. Offline branch is deterministic and bounded (REQ-3.2 AC2/AC3). Phase C's concept generator layers *scene* diversity on top; the matrix keeps supplying *copy* diversity and the chat "considered" notes. |
| Variant A = feature angle, B = urgency angle (`LIMITED TIME: …`) | **Restore-as-data** (supersedes the rewrite's static "Experience X" / "The New Standard in X" specs) | The static two-spec stand-in deleted the contract shape; the matrix is the documented source (contract D4 backward-compat). |
| CTA override + 20-char clamp (EP-15 REQ-15.4) | **Restore-as-data** | Clamp keeps Flow-baked text short; override is a user-input contract, not a renderer feature. |
| `discount_tag` / `badge_kind` via `apply_badge_engine` (price pair → "Save 29%") | **Restore-as-data** | `badge_engine.py` survived the rewrite untouched; the claim string feeds the Flow text block. |
| `bg_gradient` / `text_color` / `accent_color` / `visual_hierarchy` defaults | **Restore-as-data** | Contract §4.4 keys; colors also ground the prompt's color-grade language. |
| `layout_overrides` from birth (`NEUTRAL_OVERRIDES`) | **Restore-as-data now; dies in Phase B** | `compliance_report.layout_overrides_applied` is a documented contract key and the field must exist until the text layer (and with it the overrides vocabulary) is deleted in Phase B. |
| Layout-override actuator + iteration-2 convergence (critic mutates overrides, re-render converges) | **Restore now; delete-with-text-layer in Phase B** | The actuator lives in `compliance_critic.py` and only mutates data the gradient renderer consumed; the convergence tests (`test_actuator_injects_concrete_overrides`, `test_failing_variant_converges_to_passing_compliance`, `test_generate_ad_self_corrects_contrast_and_converges`) pin the offline gradient path, which still exists in Phase A. Phase B deletes the text-drawing layer and re-pins these tests to the Flow-only reality. |
| Rewrite's invented spec keys `badge_text` / `layout_style` | **Deleted** | Unconsumed by canvas, renderer, frontend, or tests — artifacts of the stripped rewrite. |
| `style_packs` variation deck (`deal_hands`, `variation_seed`, `art_direction_text`) | **Superseded — not restored** | Already deleted by the parallel session; Phase C's concept generator replaces look variation with per-product scene reasoning. Recorded here so the deletion is a decision, not an accident. |
| `hero_word` / `kicker` / `font_family` spec stamping | **Not restored** | Drawing-side metadata; nothing has consumed them since the canvas rewrite. They die with the text layer regardless. |

## Kept from the rewrite (unchanged)

- `STYLE_STAGING_MAP` / `ARCHETYPE_STAGING_MAP` / `STYLE_TYPOGRAPHY_MAP` /
  `COLOR_THEME_MAP` / `DEFAULT_STYLE_PALETTES` + `_derive_dynamic_staging`
- `compile_prompt_from_sidebar_inputs` (the structured template — stays as the
  prompt-content basis until Phase B/C replace it on the Flow path)
- `_craft_commercial_image_prompt` (new `palette=` signature) + chat-history
  live refinement path
- Archetype resolution: `design_archetype`/`staging_archetype`, else `standard`

## Phase B follow-ups queued from this audit

1. Delete the PIL/HTML text-drawing layer (canvas fallback path, gradient
   render machinery, actuator, `layout_overrides` vocabulary) — Flow is the
   sole typography author.
2. Re-pin the convergence/actuator/contract tests to the Flow-only reality
   (offline → scene-only renders, empty `rendered_image_urls`, no crash).
3. Rewrite D-10/README offline claims (Phase G).
