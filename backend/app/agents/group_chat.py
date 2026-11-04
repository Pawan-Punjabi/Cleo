"""EP-19 / Grok-style Multi-Agent Collaborative Group Chat Engine.

Enables the 4 CLEO specialists (Market Intelligence, Art Director,
Canvas Builder, Compliance Critic) and the Planner to converse with each
other and with the human user in a shared conversational workspace.

Features:
- Direct agent mentions (@market_intel, @art_director, @canvas_builder, @compliance_critic, @planner, @all)
- Multi-agent collaborative roundtable discussions on creative ideation and feedback
- Inter-agent dialogue handoffs with recipient tracking
- Dual-mode execution: Gemini live mode with guaranteed deterministic fallback
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

from app.agents.planner import DISPLAY_NAMES
from app.llm.gemini import complete_json, is_live

logger = logging.getLogger(__name__)

# Canonical agent keys
AGENT_KEYS = ("market_intel", "art_director", "canvas_builder", "compliance_critic", "planner")

# Mention alias map
MENTION_ALIASES: dict[str, str] = {
    "all": "all",
    "everyone": "all",
    "team": "all",
    "market_intel": "market_intel",
    "market_intelligence": "market_intel",
    "market": "market_intel",
    "intel": "market_intel",
    "strategist": "market_intel",
    "art_director": "art_director",
    "art": "art_director",
    "director": "art_director",
    "designer": "art_director",
    "creative": "art_director",
    "canvas_builder": "canvas_builder",
    "canvas": "canvas_builder",
    "builder": "canvas_builder",
    "renderer": "canvas_builder",
    "compliance_critic": "compliance_critic",
    "critic": "compliance_critic",
    "compliance": "compliance_critic",
    "qa": "compliance_critic",
    "planner": "planner",
    "moderator": "planner",
}

_MENTION_RE = re.compile(r"@([a-zA-Z0-9_]+)", re.IGNORECASE)


def extract_mentions(text: str) -> list[str]:
    """Extract and normalize all recognized @agent mentions from text."""
    matches = _MENTION_RE.findall(text or "")
    resolved: list[str] = []
    for m in matches:
        low = m.lower()
        if low in MENTION_ALIASES:
            canonical = MENTION_ALIASES[low]
            if canonical not in resolved:
                resolved.append(canonical)
    return resolved


def _clean_str(val: Any) -> str:
    return str(val or "").strip()


# --------------------------------------------------------------------------- #
# Deterministic Fallback Generation for Multi-Agent Discussions
# --------------------------------------------------------------------------- #

def _fallback_agent_reply(
    agent: str,
    user_message: str,
    product_name: str,
    context: dict[str, Any],
    recipient: str = "user",
) -> str:
    """Generate in-character response for a single agent in fallback mode."""
    prod = product_name or "this product"
    low = user_message.lower()

    if agent == "market_intel":
        if "audience" in low or "target" in low or "who" in low:
            return (
                f"For {prod}, the core high-intent segment is urban professionals and digital natives "
                f"seeking premium utility. Key value proposition: elevated performance with effortless aesthetics."
            )
        if "compet" in low or "market" in low or "price" in low:
            return (
                f"In this market tier, consumers benchmark {prod} against premium lifestyle offerings. "
                f"We should emphasize differentiated build quality and tangible daily benefits over generic specs."
            )
        return (
            f"Analyzing the positioning for {prod}: to maximize conversion, our messaging needs to lead with "
            f"the core USP and an emotionally resonant benefit. @art_director, what visual tone are you seeing?"
        )

    if agent == "art_director":
        if "color" in low or "theme" in low or "dark" in low or "neon" in low:
            return (
                f"I'm envisioning a high-contrast palette: deep matte charcoal contrasted by vivid editorial accents. "
                f"Bold typographic hierarchy with a punchy headline will give {prod} an unmistakable presence."
            )
        if "headline" in low or "copy" in low:
            return (
                f"Headline concept for {prod}: 'Engineered For The Exceptional.' "
                f"Paired with concise subcopy that lets the product silhouette command the frame."
            )
        return (
            f"@market_intel Love that direction. For {prod}, I'm pitching a bold editorial angle with dramatic lighting "
            f"and sculpted shadows. @canvas_builder, make sure we preserve clear negative space for the headline in 9:16 and 1:1."
        )

    if agent == "canvas_builder":
        if "aspect" in low or "ratio" in low or "size" in low:
            return (
                f"We adapt layouts dynamically across 1:1 (feed), 9:16 (story/reel), 16:9 (display), and A4 (print). "
                f"Elements are mathematically placed using golden-ratio grid anchors—never stretched."
            )
        return (
            f"@art_director On it. I'll stage {prod} straight-on with ground shadow grounding and compute the padding "
            f"so badges and CTA stay well within platform safe zones. @compliance_critic, keep an eye on text contrast."
        )

    if agent == "compliance_critic":
        if "contrast" in low or "wcag" in low or "safe" in low:
            return (
                f"WCAG 2.1 AA mandates at least 4.5:1 contrast for body copy and 3:1 for large headlines. "
                f"Platform safe zones keep essential messaging outside the top 15% and bottom 20% Instagram/TikTok chrome."
            )
        return (
            f"@canvas_builder Ready to audit. I'll verify the 20% text density ceiling and run squint legibility gates "
            f"to guarantee maximum thumb-stopping clarity before final delivery."
        )

    # Planner
    return (
        f"@user The studio team has weighed in on {prod}! We can lock these creative directions into our campaign plan. "
        f"Say 'approved' or 'go ahead' whenever you're ready to build."
    )


def _roundtable_fallback(
    user_message: str,
    product_name: str,
    context: dict[str, Any],
) -> list[dict[str, Any]]:
    """Simulate a dynamic group chat dialogue among all 4 agents + Planner."""
    prod = product_name or "this product"

    mi_text = (
        f"Looking at {prod}: the strongest angle is framing it around premium convenience and modern lifestyle appeal. "
        f"@art_director, how should we translate this into visual copy?"
    )
    ad_text = (
        f"@market_intel I suggest a sophisticated minimalist aesthetic—sculptural studio lighting with deep neutral backgrounds. "
        f"Headline pitch: 'Define Your Standard.' @canvas_builder, let's keep the hero product centered."
    )
    cb_text = (
        f"@art_director Locked in. I will calculate balanced negative space across 1:1 and 9:16 aspect ratios. "
        f"@compliance_critic, I'll pass the composite to you to ensure high contrast against the dark background."
    )
    cc_text = (
        f"@canvas_builder Standing by. As long as headline text maintains 4.5:1 contrast with a subtle scrim underlay, "
        f"this will breeze through WCAG AA and platform safe zones."
    )
    pl_text = (
        f"@user The team is fully aligned on the 'Define Your Standard' creative direction! "
        f"Would you like us to generate the full campaign plan and start rendering your posters?"
    )

    return [
        {"agent": "market_intel", "display_name": DISPLAY_NAMES["market_intel"], "text": mi_text, "recipient": "art_director"},
        {"agent": "art_director", "display_name": DISPLAY_NAMES["art_director"], "text": ad_text, "recipient": "canvas_builder"},
        {"agent": "canvas_builder", "display_name": DISPLAY_NAMES["canvas_builder"], "text": cb_text, "recipient": "compliance_critic"},
        {"agent": "compliance_critic", "display_name": DISPLAY_NAMES["compliance_critic"], "text": cc_text, "recipient": "planner"},
        {"agent": "planner", "display_name": DISPLAY_NAMES["planner"], "text": pl_text, "recipient": "user"},
    ]


# --------------------------------------------------------------------------- #
# Live Multi-Agent Dialogue with Gemini
# --------------------------------------------------------------------------- #

_MULTI_AGENT_SCHEMA = (
    'Return STRICT JSON format: {"turns": [{"agent": "market_intel|art_director|canvas_builder|compliance_critic|planner", '
    '"recipient": "agent_key|user|all", "text": "in-character dialog string"}]}'
)

_SYSTEM_PERSONAS = """
You are simulating a collaborative ad agency studio chat room where 4 specialist AI agents and a Planner chat with each other and the human user.
Agents:
1. market_intel (Market Intelligence): Consumer strategist. Speaks to market positioning, buyer personas, value props, competitive advantages.
2. art_director (Art Director): Creative lead. Speaks to visual aesthetics, typography, lighting, color palettes, emotional tone, and headline hooks.
3. canvas_builder (Canvas Builder): Production & layout engineer. Speaks to aspect ratios (1:1, 9:16, 16:9, A4), compositional grids, visual hierarchy, and backdrop rendering.
4. compliance_critic (Compliance Critic): QA & brand auditor. Speaks to WCAG AA contrast, 20% text density limit, platform safe zones, and legibility.
5. planner (Planner): Conductor. Keeps discussion organized, summarizes team consensus, and asks the user for next steps.

Rules:
- Agents talk DIRECTLY to one another using @mentions (e.g. '@art_director', '@compliance_critic', '@user').
- Keep each turn concise, punchy, and natural (1-3 sentences per agent).
- Make sure agents build on what previous agents said, debating or agreeing collaboratively like in Grok / AutoGen.
"""


def generate_multi_agent_dialogue(
    user_message: str,
    state: dict[str, Any],
) -> list[dict[str, Any]]:
    """Generate a sequence of conversational turns among agents and/or user.

    Handles:
    - Targeted single-agent mentions (@market_intel, @art_director, etc.)
    - Multi-agent discussions (@all or open questions/brainstorming)
    """
    mentions = extract_mentions(user_message)
    product_name = _clean_str(state.get("product_name"))
    offer_obj = _clean_str(state.get("offer_objective"))
    prod_desc = _clean_str(state.get("product_description"))
    context = {"product_name": product_name, "offer_objective": offer_obj, "product_description": prod_desc}

    # Case 1: Targeted single agent mention (excluding "all")
    targeted = [m for m in mentions if m in AGENT_KEYS]
    if len(targeted) == 1 and "all" not in mentions:
        target_agent = targeted[0]
        # In live mode:
        if is_live():
            prompt = (
                f"{_SYSTEM_PERSONAS}\n\n"
                f"Context: Product='{product_name}', Goal='{offer_obj}', Description='{prod_desc}'.\n"
                f"The user addressed @{target_agent} with message: \"{user_message}\".\n"
                f"Have {target_agent} reply directly to @user in character. If appropriate, {target_agent} can also tag another agent to loop them in.\n"
                f"{_MULTI_AGENT_SCHEMA}"
            )
            parsed = complete_json(target_agent, prompt)
            if isinstance(parsed, dict) and isinstance(parsed.get("turns"), list) and parsed["turns"]:
                turns = []
                for t in parsed["turns"]:
                    ag = t.get("agent") or target_agent
                    turns.append({
                        "agent": ag,
                        "display_name": DISPLAY_NAMES.get(ag, ag.replace("_", " ").title()),
                        "text": _clean_str(t.get("text")),
                        "recipient": _clean_str(t.get("recipient") or "user"),
                    })
                return turns

        # Fallback for single agent
        text = _fallback_agent_reply(target_agent, user_message, product_name, context, recipient="user")
        return [{
            "agent": target_agent,
            "display_name": DISPLAY_NAMES.get(target_agent, target_agent.replace("_", " ").title()),
            "text": text,
            "recipient": "user",
        }]

    # Case 2: Group discussion (@all or conversational question/debate)
    if is_live():
        prompt = (
            f"{_SYSTEM_PERSONAS}\n\n"
            f"Context: Product='{product_name}', Goal='{offer_obj}', Description='{prod_desc}'.\n"
            f"User message: \"{user_message}\".\n"
            f"Generate a lively 3 to 5 turn discussion among the agents (e.g. Market Intelligence -> Art Director -> Canvas/Critic -> Planner) "
            f"where they brainstorm and deliberate on the user's idea, tagging each other with @mentions, and conclude with the Planner asking the user if they'd like to proceed.\n"
            f"{_MULTI_AGENT_SCHEMA}"
        )
        parsed = complete_json("planner", prompt)
        if isinstance(parsed, dict) and isinstance(parsed.get("turns"), list) and parsed["turns"]:
            turns = []
            for t in parsed["turns"]:
                ag = t.get("agent")
                if ag in AGENT_KEYS:
                    turns.append({
                        "agent": ag,
                        "display_name": DISPLAY_NAMES.get(ag, ag.replace("_", " ").title()),
                        "text": _clean_str(t.get("text")),
                        "recipient": _clean_str(t.get("recipient") or "all"),
                    })
            if turns:
                return turns

    # Guaranteed Fallback Roundtable
    return _roundtable_fallback(user_message, product_name, context)
