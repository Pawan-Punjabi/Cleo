# CLEO Multi-Agent Interaction Plan

CLEO employs a cyclic LangGraph multi-agent pipeline composed of 4 specialist agents. Each agent refines a specific portion of the advertisement spec before passing the state (`AdEngineState`) to the next.

## Pipeline Flow

1. **Market Intelligence Agent**
   - **Input:** Product name, description, user brief (offer objective), target audience, tone of voice.
   - **Role:** Sharpens the audience persona, defines the core USP, suggests moodboard keywords, refines the tone, and generates 3 value propositions.
   - **Output:** Writes to the `market_intelligence` dictionary in the state.
   - **Fallback:** Rule-based persona and USP templates if LLM is unavailable.

2. **Visual Art Director Agent**
   - **Input:** The output of Market Intelligence, color palette, staging archetype, chat history (optional).
   - **Role:** Refines copy and design direction using 6 research-backed advertising-psychology angles. Generates A/B variants, hero words, badges/tags, and the `image_prompt` (used for Google Flow or AI generators). If chat history is provided and the user asks for a new poster, it can dynamically adapt the `image_prompt`.
   - **Output:** Writes to `variant_a_spec`, `variant_b_spec`, `variants`, and sets the `image_prompt` for the AI backdrop.
   - **Fallback:** Category-to-archetype deterministic map and curated hero words.

3. **Canvas Builder Agent**
   - **Input:** The refined specs from Art Director (`variant_a_spec` or `variant_b_spec`), the `image_prompt`, aspect ratios, and the original product images.
   - **Role:** Executes the spec. If `use_ai_image` is enabled and an `image_prompt` exists, it calls the `image_gen` module (e.g., Google Flow) to generate the poster backdrops. It binds the frozen poster templates, calculates element layouts mathematically per ratio (no stretching), and renders the final composites.
   - **Output:** Writes the raw layouts to `canvas_layouts`, and the generated images to `rendered_images` / `rendered_image_urls`.
   - **Fallback:** Uses pure template math and local deterministic rendering (Pillow) with scene plates if external AI generation is unavailable.

4. **Compliance Critic Agent**
   - **Input:** The rendered output layouts and metrics from the Canvas Builder.
   - **Role:** Audits the draft against WCAG 2.1 AA contrast rules, 20% text-density limits, platform safe zones, saliency eye-flow, and a squint legibility gate. If it fails (score < 0.85), it writes concrete layout overrides (actuator deltas).
   - **Output:** Updates `overall_quality_score`, `is_approved`, `compliance_report`, and `self_correction_applied`. If `is_approved` is False, the workflow loops back to Canvas Builder (up to 3 iterations).
   - **Fallback:** Never needs LLM; operates entirely on deterministic computer-vision math.

## Continuous Loop (Self-Correction)
- `market_intel` -> `art_director` -> `canvas_builder` -> `compliance_critic`
- If `compliance_critic` rejects the output and max iterations (3) are not met, the graph conditionally routes back to `canvas_builder` with the applied `layout_overrides` injected into the variant spec.
- Otherwise, the flow terminates and the final approved renders are delivered to the user.
