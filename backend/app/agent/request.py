"""Request model and pipeline-state seeding for the studio agent.

The request carries the same product-context fields the studio already has
(ingest, brand kit, EP-15/16/17 options) plus the agent turn fields. Seeding
maps it onto the exact ``AdEngineState`` shape the four specialists consume,
so tools call the SAME node functions as the sync pipeline.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from pydantic import BaseModel, field_validator

DEFAULT_RATIOS = ["1:1", "9:16", "16:9", "A4"]

_REFERENCE_NOTE_RE = re.compile(r"\[Reference:[^\]]*\]", re.IGNORECASE | re.DOTALL)


class AgentChatRequest(BaseModel):
    """Turn request. New agent fields are additive and optional."""

    session_id: str
    chat_history: list[dict[str, str]] | None = None
    message: str
    product_name: str = ""
    palette_data: dict = {}
    product_bbox: dict = {}
    offer_objective: str = ""
    product_description: str = ""
    raw_image_path: str = ""
    clean_image_path: str = ""
    raw_image_paths: list[str] = []
    clean_image_paths: list[str] = []
    active_variant: str = "A"
    brand_id: str = ""
    ratios: list[str] | None = None

    # Agent control (additive).
    resume_turn_id: str = ""
    # Stop signal: a blank turn request carrying this id marks the running turn
    # cancelled server-side (the client also aborts its SSE reader).
    cancel_turn_id: str = ""
    reference_artifact_id: str = ""
    reference_ratio: str = ""

    # EP-16 optional offer/price signals.
    campaign_goal: str = ""
    discount_percent: float | None = None
    price_text: str = ""
    price_was: str = ""
    price_now: str = ""
    region: str = ""
    locale: str = ""
    # EP-15 optional structured brief inputs.
    audience: str = ""
    tone_of_voice: str = ""
    cta_text: str = ""
    design_archetype: str = ""
    disclaimer_text: str = ""
    require_logo: bool = False
    # EP-17 optional staged scene.
    scene: dict | None = None
    staging_archetype: str = "auto"
    use_ai_image: bool = True
    image_prompt: str = ""
    image_model: str = "google/flow"
    poster_type: str = ""
    design_style: str = ""
    color_theme: str = ""
    custom_hex: str = ""
    copy_layout: str = ""
    mood_tags: list[str] = []
    aspect_ratio: str = ""

    @field_validator("design_archetype")
    @classmethod
    def _validate_design_archetype(cls, value: str) -> str:
        from app.render.decision import normalize_archetype

        normalized = normalize_archetype(value)
        if value and value.strip() and not normalized:
            raise ValueError(
                "design_archetype must be one of: clean_d2c_modern, "
                "luxury_editorial, high_impact_retail, neo_brutalist"
            )
        return normalized


def fold_brief(req: AgentChatRequest) -> tuple[str, str]:
    """The message is the turn's campaign brief (structured params win)."""
    message = _REFERENCE_NOTE_RE.sub(" ", req.message.strip()).strip()
    offer_objective = req.offer_objective.strip() or message
    product_description = req.product_description.strip()
    if message and message not in product_description:
        product_description = f"{product_description}\n{message}".strip()
    return offer_objective, product_description


def product_context(req: AgentChatRequest) -> dict:
    """New product-context values for the session row (may be empty)."""
    return {
        "product_name": req.product_name.strip(),
        "product_description": req.product_description.strip(),
        "offer_objective": req.offer_objective.strip(),
        "raw_image_path": req.raw_image_path.strip(),
        "clean_image_path": req.clean_image_path.strip(),
        "raw_image_paths": list(req.raw_image_paths or []),
        "clean_image_paths": list(req.clean_image_paths or []),
        "brand_id": req.brand_id.strip(),
    }


def turn_brief(
    req: AgentChatRequest, session_state: Optional[dict]
) -> tuple[str, str, str]:
    """Fold this turn's ask over the session's stored product context."""
    stored = (session_state or {}).get("product_context") or {}
    product_name = req.product_name.strip() or str(stored.get("product_name") or "").strip()
    offer_objective = (
        req.offer_objective.strip()
        or str(stored.get("offer_objective") or "").strip()
    )
    product_description = (
        req.product_description.strip()
        or str(stored.get("product_description") or "").strip()
    )
    turn_ask = _REFERENCE_NOTE_RE.sub(" ", req.message.strip()).strip()
    if not offer_objective:
        offer_objective = turn_ask
    if turn_ask and turn_ask not in product_description:
        product_description = f"{product_description}\n{turn_ask}".strip()
    return product_name, offer_objective, product_description


def build_initial_state(
    req: AgentChatRequest,
    *,
    session_state: Optional[dict],
    brand_kit: Optional[dict],
    run_id: str,
    turn_id: str,
    llm_mode: str,
) -> dict[str, Any]:
    """Seed the same state shape the four specialists and sync route use."""
    raw_paths = req.raw_image_paths or ([req.raw_image_path] if req.raw_image_path else [])
    clean_paths = req.clean_image_paths or (
        [req.clean_image_path] if req.clean_image_path else []
    )
    clean_paths = clean_paths or raw_paths
    product_name, offer_objective, product_description = turn_brief(req, session_state)
    ratios = list(req.ratios) if req.ratios else list(DEFAULT_RATIOS)

    return {
        "run_id": run_id,
        "turn_id": turn_id,
        "product_name": product_name or req.product_name.strip(),
        "offer_objective": offer_objective,
        "product_description": product_description,
        "raw_image_path": raw_paths[0] if raw_paths else None,
        "clean_image_path": clean_paths[0] if clean_paths else None,
        "raw_image_paths": raw_paths,
        "clean_image_paths": clean_paths,
        "palette_data": req.palette_data,
        "product_bbox": req.product_bbox,
        "market_intelligence": {},
        "variant_a_spec": {},
        "variant_b_spec": {},
        "variants": {},
        "active_variant": req.active_variant or "A",
        "canvas_layouts": {},
        "rendered_images": {},
        "rendered_image_urls": {},
        "compliance_report": {},
        "overall_quality_score": 0.0,
        "iteration_count": 1,
        "is_approved": False,
        "self_correction_logs": [],
        "self_correction_applied": [],
        "brand_kit": brand_kit,
        "llm_mode": llm_mode,
        "session_id": req.session_id.strip(),
        "chat_history": req.chat_history or [],
        "ratios": ratios,
        "campaign_goal": req.campaign_goal,
        "discount_percent": req.discount_percent,
        "price_text": req.price_text,
        "price_was": req.price_was,
        "price_now": req.price_now,
        "region": req.region,
        "locale": req.locale,
        "audience": req.audience,
        "tone_of_voice": req.tone_of_voice,
        "cta_text": req.cta_text,
        "design_archetype": req.design_archetype,
        "disclaimer_text": req.disclaimer_text,
        "require_logo": req.require_logo,
        "scene": req.scene,
        "staging_archetype": req.staging_archetype or "auto",
        "use_ai_image": req.use_ai_image,
        # Chat turns always synthesize a fresh prompt from the brief + message.
        "image_prompt": "",
        "image_model": req.image_model or "google/flow",
        "poster_type": req.poster_type,
        "design_style": req.design_style,
        "color_theme": req.color_theme,
        "custom_hex": req.custom_hex,
        "copy_layout": req.copy_layout,
        "mood_tags": req.mood_tags,
        "aspect_ratio": req.aspect_ratio,
        # Agent-specific.
        "user_message": req.message.strip(),
        "agent_plan": None,
        "agent_artifacts": [],
        "reference_artifact_id": req.reference_artifact_id.strip() or None,
        "reference_ratio": req.reference_ratio.strip() or None,
        "ui_directives": [],
    }


def final_payload(state: dict[str, Any]) -> dict[str, Any]:
    """Response body handed to the studio UI (no base64 renders)."""
    return {
        "run_id": state.get("run_id", ""),
        "turn_id": state.get("turn_id", ""),
        "market_intelligence": state.get("market_intelligence", {}),
        "variant_a_spec": state.get("variant_a_spec", {}),
        "variant_b_spec": state.get("variant_b_spec", {}),
        "active_variant": state.get("active_variant", "A"),
        "canvas_layouts": state.get("canvas_layouts", {}),
        "rendered_image_urls": state.get("rendered_image_urls", {}),
        "compliance_report": state.get("compliance_report", {}),
        "overall_quality_score": state.get("overall_quality_score", 0.0),
        "iteration_count": state.get("iteration_count", 1),
        "is_approved": state.get("is_approved", False),
        "self_correction_logs": state.get("self_correction_logs", []),
        "agent_plan": state.get("agent_plan"),
        "artifacts": state.get("agent_artifacts") or [],
        "product_name": state.get("product_name", ""),
    }
