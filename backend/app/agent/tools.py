"""Validated tool registry for the studio agent.

Each tool is a thin, typed wrapper over an existing pipeline capability:

- ``plan_campaign``          — record the visible step plan for this turn
- ``run_market_intelligence``— Agent 1 (audience / USP / moodboard)
- ``run_art_director``       — Agent 2 (copy + image prompt)
- ``render_posters``         — Agent 3 (render selected ratios)
- ``audit_posters``          — Agent 4 (compliance + quality score)
- ``list_artifacts``         — inspect posters already rendered this turn
- ``edit_artifact``          — re-render one ratio with an instruction

Tools mutate the shared state the specialists already understand and return a
small summary for the model. Prerequisites are enforced here, not trusted to
the model; a bad call returns a structured, retryable failure.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional

SUPPORTED_RATIOS = ["1:1", "16:9", "4:3", "3:4", "9:16", "4:5", "2:3", "11:17", "A4"]
DEFAULT_RATIOS = ["1:1", "9:16", "16:9", "A4"]

MAX_RENDERS_PER_TURN = 3
MAX_AUDITS_PER_TURN = 2
MAX_PLANS_PER_TURN = 1
MAX_SEARCHES_PER_TURN = 4

TOOL_TITLES = {
    "plan_campaign": "Planning the campaign",
    "run_market_intelligence": "Researching audience & positioning",
    "run_art_director": "Directing the creative",
    "render_posters": "Rendering posters",
    "audit_posters": "Auditing quality",
    "list_artifacts": "Checking artifacts",
    "edit_artifact": "Editing a poster",
    "web_image_search": "Searching reference imagery",
    "web_search": "Looking up facts",
}

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "plan_campaign",
        "description": (
            "Record a short step plan for this turn before doing the work. "
            "Use once per turn when the user asks for a campaign, a poster, or asks what you will do."
        ),
        "args": {"goal": "optional string — the campaign goal"},
    },
    {
        "name": "run_market_intelligence",
        "description": "Analyze the product's audience, USP, moodboard keywords and tone.",
        "args": {},
    },
    {
        "name": "run_art_director",
        "description": (
            "Create the ad copy variants and the image prompt. Requires market intelligence. "
            "Pass direction to steer the creative (e.g. 'bold red background')."
        ),
        "args": {"direction": "optional string (max 400 chars)"},
    },
    {
        "name": "render_posters",
        "description": (
            "Render posters for one or more ratios. Requires an art-director variant. "
            "Re-rendering after an audit applies the auditor's layout fixes."
        ),
        "args": {"ratios": "optional array of supported ratios; defaults to the turn ratios"},
    },
    {
        "name": "audit_posters",
        "description": "Audit the rendered posters (WCAG, density, safe zones) and return the score/approval.",
        "args": {},
    },
    {
        "name": "list_artifacts",
        "description": "List the posters rendered so far (ratio, URL, prompt).",
        "args": {},
    },
    {
        "name": "edit_artifact",
        "description": (
            "Re-render ONE existing poster ratio with a concrete instruction "
            "(e.g. 'larger headline', 'change background to sand'). Requires an existing artifact."
        ),
        "args": {
            "ratio": "required supported ratio",
            "instruction": "required string (max 400 chars)",
            "variant": "optional 'A' or 'B'",
        },
    },
    {
        "name": "web_image_search",
        "description": (
            "Search the web for reference images for ANY visual question — competitor "
            "posters, moodboard inspiration, category ad styles. Returns image URLs the "
            "UI can gallery. Use when the user asks to see examples, styles or competitors."
        ),
        "args": {"query": "required string (max 200 chars)", "count": "optional int 1-12, default 6"},
    },
    {
        "name": "web_search",
        "description": (
            "Look up short factual snippets for any question (market facts, trends, "
            "terminology). Use sparingly, only when images are not the answer."
        ),
        "args": {"query": "required string (max 200 chars)", "count": "optional int 1-8, default 4"},
    },
]


@dataclass
class AgentContext:
    session_id: str
    run_id: str
    turn_id: str
    ratios: list[str]
    reference_artifact_id: Optional[str] = None
    reference_ratio: Optional[str] = None


@dataclass
class ToolResult:
    ok: bool
    summary: str
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    retryable: bool = True
    extra: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #

_DEFAULT_NAMES = {
    "1:1": "Square Poster 1:1",
    "9:16": "Vertical Poster 9:16",
    "16:9": "Landscape Poster 16:9",
    "4:3": "Landscape Poster 4:3",
    "3:4": "Portrait Poster 3:4",
    "4:5": "Portrait Poster 4:5",
    "2:3": "Portrait Poster 2:3",
    "11:17": "Tall Poster 11:17",
    "A4": "Print Poster A4",
}


def poster_name(product_name: str, ratio: str) -> str:
    base = " ".join(str(product_name or "").split())
    if not base:
        return _DEFAULT_NAMES.get(ratio, f"Poster {ratio}")
    if len(base) > 24:
        base = base[:24].rsplit(" ", 1)[0].rstrip() or base[:24]
    return base


def normalize_ratios(value: Any, fallback: list[str]) -> list[str]:
    if isinstance(value, str):
        value = [part.strip() for part in value.split(",")]
    if not isinstance(value, (list, tuple)):
        value = []
    picked = [str(v).strip() for v in value if str(v).strip() in SUPPORTED_RATIOS]
    deduped: list[str] = []
    for ratio in picked:
        if ratio not in deduped:
            deduped.append(ratio)
    return deduped[:6] or [r for r in fallback if r in SUPPORTED_RATIOS] or list(DEFAULT_RATIOS)


def _active_spec(state: dict[str, Any]) -> dict[str, Any]:
    active = str(state.get("active_variant") or "A").upper()
    key = "variant_b_spec" if active == "B" else "variant_a_spec"
    return state.get(key) or {}


def _artifact(state: dict[str, Any], ratio: str, url: str) -> dict[str, Any]:
    spec = _active_spec(state)
    return {
        "id": f"{state.get('run_id', '')}::{ratio}",
        "ratio": ratio,
        "url": url,
        "name": poster_name(str(state.get("product_name") or ""), ratio),
        "prompt": str(spec.get("image_prompt") or state.get("image_prompt") or ""),
        "run_id": str(state.get("run_id") or ""),
    }


def _merge_artifacts(state: dict[str, Any], artifacts: list[dict[str, Any]]) -> None:
    existing = list(state.get("agent_artifacts") or [])
    by_id = {str(item.get("id")): item for item in existing if isinstance(item, dict)}
    for artifact in artifacts:
        by_id[str(artifact.get("id"))] = artifact
    state["agent_artifacts"] = list(by_id.values())


def _plan_step(state: dict[str, Any], tool: str, status: str) -> Optional[dict[str, Any]]:
    plan = state.get("agent_plan")
    if not isinstance(plan, dict):
        return None
    changed = False
    for step in plan.get("steps") or []:
        if step.get("tool") == tool and step.get("status") != status:
            step["status"] = status
            changed = True
    return plan if changed else None


def mark_plan_running(state: dict[str, Any], tool: str) -> Optional[dict[str, Any]]:
    return _plan_step(state, tool, "running")


def _complete(state: dict[str, Any], summary: str, **kwargs: Any) -> ToolResult:
    plan = _plan_step(state, kwargs.pop("tool", ""), "done")
    extra = dict(kwargs.pop("extra", {}) or {})
    if plan is not None:
        extra["plan"] = plan
    return ToolResult(ok=True, summary=summary, extra=extra, **kwargs)


def _fail(message: str, retryable: bool = True) -> ToolResult:
    return ToolResult(ok=False, summary="", error=message, retryable=retryable)


def _append_direction(state: dict[str, Any], direction: str) -> None:
    direction = direction.strip()[:400]
    if not direction:
        return
    state["image_prompt"] = f"{state.get('image_prompt') or ''}\n{direction}".strip()
    spec = _active_spec(state)
    if spec:
        base = str(spec.get("image_prompt") or "")
        spec["image_prompt"] = f"{base}\n{direction}".strip()


def _render(state: dict[str, Any], ctx: AgentContext, ratios: list[str], direction: str = "") -> ToolResult:
    from app.agents.canvas_builder import run_canvas_builder_agent

    if not (state.get("variant_a_spec") or state.get("variant_b_spec")):
        return _fail("Art direction is missing — run run_art_director first.")

    if direction:
        _append_direction(state, direction)

    current_iter = max(1, int(state.get("iteration_count") or 1))
    # The auditor also advances iteration_count when it rejects. Only advance
    # again when this state has already rendered at the current iteration.
    if state.get("rendered_image_urls") and int(state.get("render_iteration") or 0) == current_iter:
        state["iteration_count"] = current_iter + 1
    state["render_iteration"] = int(state.get("iteration_count") or 1)

    state["ratios"] = list(ratios)
    run_canvas_builder_agent(state)

    urls = state.get("rendered_image_urls") or {}
    produced: list[dict[str, Any]] = []
    for ratio in ratios:
        url = urls.get(ratio)
        if url:
            produced.append(_artifact(state, ratio, str(url)))
    if not produced:
        return _fail("The renderer produced no posters for the requested ratios.")
    _merge_artifacts(state, produced)
    return _complete(
        state,
        f"Rendered {len(produced)} poster(s): " + ", ".join(a["ratio"] for a in produced) + ".",
        artifacts=produced,
        tool="render_posters",
    )


# --------------------------------------------------------------------------- #
# tools
# --------------------------------------------------------------------------- #

def _tool_plan_campaign(state: dict[str, Any], args: dict[str, Any], ctx: AgentContext) -> ToolResult:
    goal = str(args.get("goal") or state.get("offer_objective") or state.get("user_message") or "").strip()
    plan = state.get("agent_plan")
    if isinstance(plan, dict) and plan.get("steps"):
        return _complete(state, "Plan is already ready.", extra={"plan": plan})

    steps = [
        {"id": 1, "tool": "run_market_intelligence", "title": "Research audience & positioning", "status": "pending"},
        {"id": 2, "tool": "run_art_director", "title": "Direct the creative & image prompt", "status": "pending"},
        {"id": 3, "tool": "render_posters", "title": "Render the requested posters", "status": "pending"},
        {"id": 4, "tool": "audit_posters", "title": "Audit quality & compliance", "status": "pending"},
    ]
    plan = {"goal": goal[:300], "version": 1, "ratios": list(ctx.ratios), "steps": steps}
    state["agent_plan"] = plan
    return ToolResult(ok=True, summary=f"Plan ready with {len(steps)} steps.", extra={"plan": plan})


def _tool_market_intelligence(state: dict[str, Any], args: dict[str, Any], ctx: AgentContext) -> ToolResult:
    from app.agents.market_intelligence import run_market_intelligence_agent

    state.update(run_market_intelligence_agent(state) or {})
    intel = state.get("market_intelligence") or {}
    summary = (
        f"Audience: {intel.get('target_audience', 'unknown')}. "
        f"USP: {intel.get('core_usp', 'unknown')}."
    )
    return _complete(state, summary, tool="run_market_intelligence")


def _tool_art_director(state: dict[str, Any], args: dict[str, Any], ctx: AgentContext) -> ToolResult:
    from app.agents.art_director import run_art_director_agent

    if not state.get("market_intelligence"):
        return _fail("Market intelligence is missing — run run_market_intelligence first.")
    direction = str(args.get("direction") or "").strip()[:400]
    if direction:
        _append_direction(state, direction)
    state.update(run_art_director_agent(state) or {})
    spec = _active_spec(state)
    headline = str(spec.get("headline") or "").strip()
    summary = f"Creative ready — headline “{headline}”." if headline else "Creative variants are ready."
    return _complete(state, summary, tool="run_art_director")


def _tool_render_posters(state: dict[str, Any], args: dict[str, Any], ctx: AgentContext) -> ToolResult:
    ratios = normalize_ratios(args.get("ratios"), ctx.ratios)
    return _render(state, ctx, ratios)


def _tool_audit_posters(state: dict[str, Any], args: dict[str, Any], ctx: AgentContext) -> ToolResult:
    from app.agents.compliance_critic import run_compliance_critic_agent

    if not state.get("rendered_image_urls"):
        return _fail("There are no posters to audit — run render_posters first.")
    state.update(run_compliance_critic_agent(state) or {})
    report = state.get("compliance_report") or {}
    score = float(report.get("overall_score", state.get("overall_quality_score", 0.0)) or 0.0)
    approved = bool(report.get("is_approved") or state.get("is_approved"))
    applied = list(state.get("self_correction_applied") or [])
    if approved:
        summary = f"Approved at {score:.2f}."
    elif applied:
        summary = f"Not approved at {score:.2f}. Applied fixes: " + ", ".join(applied[:3]) + "."
    else:
        summary = f"Not approved at {score:.2f}. No safe automatic fix remains."
    return _complete(
        state,
        summary,
        tool="audit_posters",
        extra={"approved": approved, "score": score, "applied": applied},
    )


def _tool_list_artifacts(state: dict[str, Any], args: dict[str, Any], ctx: AgentContext) -> ToolResult:
    artifacts = list(state.get("agent_artifacts") or [])
    if not artifacts:
        return ToolResult(ok=True, summary="No posters have been rendered yet.")
    summary = "; ".join(f"{a.get('ratio')} → {a.get('url')}" for a in artifacts[:6])
    return ToolResult(ok=True, summary=summary, artifacts=artifacts)


def _tool_edit_artifact(state: dict[str, Any], args: dict[str, Any], ctx: AgentContext) -> ToolResult:
    ratio = str(args.get("ratio") or ctx.reference_ratio or "").strip()
    instruction = str(args.get("instruction") or "").strip()[:400]
    variant = str(args.get("variant") or "").strip().upper()

    if ratio not in SUPPORTED_RATIOS:
        return _fail(f"ratio must be one of: {', '.join(SUPPORTED_RATIOS)}.")
    if not instruction:
        return _fail("edit_artifact needs a concrete instruction.")
    if not state.get("rendered_image_urls", {}).get(ratio):
        return _fail(f"There is no {ratio} poster to edit — render it first.")
    if variant in ("A", "B"):
        state["active_variant"] = variant

    result = _render(state, ctx, [ratio], direction=instruction)
    if result.ok:
        result.summary = f"Edited the {ratio} poster: {instruction}"
    return result


def _tool_web_image_search(state: dict[str, Any], args: dict[str, Any], ctx: AgentContext) -> ToolResult:
    from app.llm.image_search import search_images

    query = str(args.get("query") or "").strip()[:200]
    if not query:
        return _fail("web_image_search needs a query.")
    try:
        count = int(args.get("count") or 6)
    except (TypeError, ValueError):
        count = 6
    images = search_images(query, count)
    if not images:
        return _fail("Image search returned nothing (provider offline or rate-limited).")
    titles = ", ".join(str(i.get("title") or "")[:40] for i in images[:3] if i.get("title"))
    suffix = f" — {titles}" if titles else ""
    return _complete(
        state,
        f"Found {len(images)} image(s) for “{query}”{suffix}.",
        tool="web_image_search",
        extra={"query": query, "images": images},
    )


def _tool_web_search(state: dict[str, Any], args: dict[str, Any], ctx: AgentContext) -> ToolResult:
    from app.llm.image_search import search_text

    query = str(args.get("query") or "").strip()[:200]
    if not query:
        return _fail("web_search needs a query.")
    try:
        count = int(args.get("count") or 4)
    except (TypeError, ValueError):
        count = 4
    snippets = search_text(query, count)
    if not snippets:
        return _fail("The lookup returned nothing (provider offline or rate-limited).")
    return _complete(
        state,
        f"Found {len(snippets)} snippet(s) for “{query}”.",
        tool="web_search",
        extra={"query": query, "snippets": snippets},
    )


_TOOLS = {
    "plan_campaign": _tool_plan_campaign,
    "run_market_intelligence": _tool_market_intelligence,
    "run_art_director": _tool_art_director,
    "render_posters": _tool_render_posters,
    "audit_posters": _tool_audit_posters,
    "list_artifacts": _tool_list_artifacts,
    "edit_artifact": _tool_edit_artifact,
    "web_image_search": _tool_web_image_search,
    "web_search": _tool_web_search,
}


def tool_names() -> list[str]:
    return list(_TOOLS)


def tool_catalog() -> str:
    lines = []
    for spec in TOOL_SPECS:
        args = json.dumps(spec.get("args") or {})
        lines.append(f"- {spec['name']}: {spec['description']} Args: {args}")
    return "\n".join(lines)


def execute_tool(
    name: str, args: dict[str, Any], state: dict[str, Any], ctx: AgentContext
) -> ToolResult:
    """Run one tool; never raises (a failure is a structured ToolResult)."""
    fn = _TOOLS.get(name)
    if fn is None:
        return _fail(f"Unknown tool: {name}", retryable=False)
    try:
        return fn(state, args if isinstance(args, dict) else {}, ctx)
    except Exception as exc:  # tool bugs degrade to a visible failure
        return _fail(f"{type(exc).__name__}: {exc}"[:300], retryable=True)


def validate_action(raw: Any) -> tuple[Optional[dict[str, Any]], str]:
    """Normalize a model/fallback decision into {thought, tool, args} | {thought, final}."""
    if not isinstance(raw, dict):
        return None, "decision is not an object"
    thought = str(raw.get("thought") or "").strip()[:600]

    final = raw.get("final")
    if isinstance(final, str) and final.strip():
        return {"thought": thought, "final": final.strip()[:4000]}, ""

    tool = str(raw.get("tool") or raw.get("action") or "").strip()
    if tool not in _TOOLS:
        return None, f"unknown tool: {tool or '(missing)'}"
    args = raw.get("args") or {}
    if not isinstance(args, dict):
        return None, "args must be an object"
    try:
        if len(json.dumps(args)) > 2000:
            return None, "args are too large"
    except (TypeError, ValueError):
        return None, "args are not JSON-serializable"
    return {"thought": thought, "tool": tool, "args": args}, ""


def snapshot_state(state: dict[str, Any]) -> dict[str, Any]:
    """Compact, model-facing summary of the pipeline state."""
    report = state.get("compliance_report") or {}
    spec = _active_spec(state)
    return {
        "product": state.get("product_name"),
        "goal": state.get("offer_objective"),
        "has_product_images": bool(
            state.get("clean_image_paths") or state.get("raw_image_paths")
        ),
        "ratios": list(state.get("ratios") or []),
        "market_intelligence_ready": bool(state.get("market_intelligence")),
        "variants_ready": bool(state.get("variant_a_spec") or state.get("variant_b_spec")),
        "artifacts": [
            {"ratio": a.get("ratio"), "url": a.get("url")}
            for a in (state.get("agent_artifacts") or [])
            if isinstance(a, dict)
        ],
        "active_variant": state.get("active_variant"),
        "headline": spec.get("headline"),
        "audit": {
            "approved": bool(report.get("is_approved") or state.get("is_approved")),
            "score": report.get("overall_score", state.get("overall_quality_score", 0.0)),
        }
        if report
        else None,
        "iteration_count": state.get("iteration_count", 1),
        "reference_ratio": state.get("reference_ratio"),
        "ui_directives": list(state.get("ui_directives") or [])[-3:],
    }
