/**
 * Chat column types — EP-14 / CLEO-SSE-Chat-Pipeline/1.
 *
 * §3.5 UI data model (client) + §5.2 envelope + §5.3 event catalogue +
 * §5.4 agent constants. Event names and payload field names are LOCKED by
 * docs/spec-chat-pipeline-v1.md — do not rename without a spec revision.
 */

// ---------------------------------------------------------------------------
// §3.5 UI data model (client)
// ---------------------------------------------------------------------------

export type ChatRole = "user" | "assistant" | "system";
export type ChatStatus = "pending" | "streaming" | "complete" | "error";

export interface ChatMessage {
  id: string; // client uuid
  role: ChatRole;
  ts: string; // ISO-8601
  content: string; // user text, or assistant narration
  status: ChatStatus;
  events?: ChatStreamEvent[]; // ordered stream events (assistant bubbles)
  render?: RenderSummary; // present after run.completed
  error?: { code: string; message: string; retryable: boolean };
}

export interface RenderSummary {
  run_id: string; // "run_" + 8 hex
  ratios: string[]; // ["1:1","9:16","16:9","A4"]
  active_ratio: string;
  rendered_image_urls: Record<string, string>; // ratio -> /static/renders/...
  overall_quality_score: number; // 0..1
  is_approved: boolean;
  iteration_count: number; // 1..3
}

// ---------------------------------------------------------------------------
// §5.4 agent values (full agent names, never graph node ids) + labels (A4)
// ---------------------------------------------------------------------------

export type AgentName =
  | "market_intelligence"
  | "art_director"
  | "canvas_builder"
  | "compliance_critic";

export const AGENT_LABELS: Record<AgentName, string> = {
  market_intelligence: "Market Intelligence",
  art_director: "Art Direction",
  canvas_builder: "Layout Synthesis",
  compliance_critic: "Quality Critic",
};

/** §5.6.5 fixed pipeline order for iteration 1. */
export const PIPELINE_ORDER: AgentName[] = [
  "market_intelligence",
  "art_director",
  "canvas_builder",
  "compliance_critic",
];

export const ALL_RATIOS = ["1:1", "9:16", "16:9", "A4"];

// ---------------------------------------------------------------------------
// Structured poster brief (EP-15 / EP-16 / EP-17 optional inputs)
// ---------------------------------------------------------------------------

/** EP-15 REQ-4.3 archetypes — the stable snake keys the backend validates. */
export const ARCHETYPE_OPTIONS = [
  { value: "", label: "Auto" },
  { value: "clean_d2c_modern", label: "Clean D2C Modern" },
  { value: "luxury_editorial", label: "Luxury Editorial" },
  { value: "high_impact_retail", label: "High-Impact Retail" },
  { value: "neo_brutalist", label: "Neo-Brutalist" },
] as const;

/** EP-17 scene families — injected as the backend's `scene-<family>` class. */
export const SCENE_FAMILIES = [
  { value: "", label: "No scene" },
  { value: "studio", label: "Studio" },
  { value: "kitchen", label: "Kitchen" },
  { value: "nature", label: "Nature" },
  { value: "desk", label: "Desk" },
  { value: "festive", label: "Festive" },
] as const;

export const SCENE_FRAMINGS = [
  { value: "straight-on", label: "Straight-on" },
  { value: "flat-lay", label: "Flat-lay" },
] as const;

export interface PosterScene {
  family: string;
  framing: string;
}

/**
 * Client-side brief state. Text fields start empty and numeric fields start as
 * "" so "unset" is distinguishable from 0; the request builder omits them.
 */
export interface PosterBrief {
  ratios: string[];
  campaign_goal: string;
  audience: string;
  tone_of_voice: string;
  cta_text: string;
  disclaimer_text: string;
  design_archetype: string;
  require_logo: boolean;
  scene: PosterScene | null;
  discount_percent: string;
  price_text: string;
  price_was: string;
  price_now: string;
  region: string;
  locale: string;
}

/** Today's request exactly: all four ratios, no scene, all optionals empty. */
export const DEFAULT_BRIEF: PosterBrief = {
  ratios: [...ALL_RATIOS],
  campaign_goal: "",
  audience: "",
  tone_of_voice: "",
  cta_text: "",
  disclaimer_text: "",
  design_archetype: "",
  require_logo: false,
  scene: null,
  discount_percent: "",
  price_text: "",
  price_was: "",
  price_now: "",
  region: "",
  locale: "",
};

// ---------------------------------------------------------------------------
// §5.2 envelope + §5.3 the 8 locked events
// ---------------------------------------------------------------------------

export interface StreamEnvelope {
  seq: number; // monotonic, 1-based
  run_id: string; // "run_" + 8 hex
  ts: string; // ISO-8601 UTC
}

export interface RunStartedEvent extends StreamEnvelope {
  type: "run.started";
  llm_mode: "live" | "fallback";
  model: string | null;
  active_variant: "A" | "B";
  product_name: string;
  brand_id: string; // A1
  ratios: string[]; // A2
  session_id: string; // A3
}

export interface AgentStartedEvent extends StreamEnvelope {
  type: "agent.started";
  agent: AgentName;
  iteration: number;
  agent_label: string; // A4
}

export interface LlmDeltaEvent extends StreamEnvelope {
  type: "llm.delta";
  agent: AgentName;
  delta: string;
}

export interface AgentCompletedEvent extends StreamEnvelope {
  type: "agent.completed";
  agent: AgentName;
  iteration: number;
  summary: Record<string, unknown>; // §5.4 per-agent shapes
  message: string; // A5 (mandatory one-line narration)
}

export interface SelfCorrectionEvent extends StreamEnvelope {
  type: "self.correction";
  iteration: number;
  score: number;
  applied: string[];
  layout_overrides: Record<string, unknown>;
  will_rebuild: boolean; // A6
}

export interface LogLineEvent extends StreamEnvelope {
  type: "log.line";
  level: "info" | "warn" | "error";
  message: string;
}

export interface RunCompletedEvent extends StreamEnvelope {
  type: "run.completed";
  is_approved: boolean;
  overall_score: number;
  iteration_count: number;
  final: Record<string, unknown>; // GenerateResponse minus rendered_images (§5.5)
}

export interface RunErrorEvent extends StreamEnvelope {
  type: "run.error";
  code: string; // agent_failed | llm_failed | stream_interrupted
  message: string;
  agent: string | null;
  retryable: boolean; // A7
}

export type ChatStreamEvent =
  | RunStartedEvent
  | AgentStartedEvent
  | LlmDeltaEvent
  | AgentCompletedEvent
  | SelfCorrectionEvent
  | LogLineEvent
  | RunCompletedEvent
  | RunErrorEvent
  // Plan-first chat router (additive; spec plan-first-chat-router §7)
  | PlanUpdatedEvent
  | StepUpdatedEvent
  | AgentMessageEvent;

// ---------------------------------------------------------------------------
// Plan-first chat router (additive; spec plan-first-chat-router §4/§7/§11)
// ---------------------------------------------------------------------------

export type PlanStepStatus = "pending" | "approved" | "running" | "done" | "failed";

export interface PlanStep {
  id: string; // "step-N"
  agent: string; // graph node key: market_intel | art_director | canvas_builder | compliance_critic
  instruction: string;
  status: PlanStepStatus;
}

/** §4 plan object; unknown extra fields ride along harmlessly. */
export interface PlanDoc {
  version?: number;
  goal?: string;
  product?: string;
  audience?: string;
  offer?: string;
  copy_direction?: string;
  design_direction?: string;
  ratios?: string[];
  steps?: PlanStep[];
  awaits?: "approval" | "info" | null;
  notes?: string[];
}

export interface PlanUpdatedEvent extends StreamEnvelope {
  type: "plan.updated";
  plan: PlanDoc;
  awaits: string | null;
}

export interface StepUpdatedEvent extends StreamEnvelope {
  type: "step.updated";
  step_id: string;
  agent: string;
  status: PlanStepStatus;
}

export type ChatBotKey = "planner" | AgentName;

export interface AgentMessageEvent extends StreamEnvelope {
  type: "agent.message";
  agent: ChatBotKey | string;
  display_name: string;
  text: string;
  recipient?: string;
}


/** Bot brands for chat bubbles and plan rows — pastel studio blocks. */
export interface ChatBotBrand {
  key: string;
  name: string;
  block: string; // bg CSS var
  ink_on_block: "ink" | "white"; // navy block uses white text
}

const _plannerBrand: ChatBotBrand = { key: "planner", name: "Planner", block: "var(--cleo-block-cream)", ink_on_block: "ink" };
const _intelBrand: ChatBotBrand = { key: "market_intelligence", name: "Market Intelligence", block: "var(--cleo-block-lime)", ink_on_block: "ink" };

export const CHAT_BOTS: Record<string, ChatBotBrand> = {
  planner: _plannerBrand,
  market_intelligence: _intelBrand,
  market_intel: _intelBrand, // plan-step node key == full name brand
  art_director: { key: "art_director", name: "Art Director", block: "var(--cleo-block-lilac)", ink_on_block: "ink" },
  canvas_builder: { key: "canvas_builder", name: "Canvas Builder", block: "var(--cleo-block-mint)", ink_on_block: "ink" },
  compliance_critic: { key: "compliance_critic", name: "Compliance Critic", block: "var(--cleo-block-navy)", ink_on_block: "white" },
};

export function botBrand(key: string | null | undefined): ChatBotBrand {
  if (!key) return _plannerBrand;
  return CHAT_BOTS[key] || { key, name: key, block: "var(--cleo-surface-soft)", ink_on_block: "ink" };
}

/**
 * "Worked for Ns" badges (amendment §11.3): wall time between each agent's
 * started / completed frames, keyed `${agent}:${iteration}`.
 */
export function agentDurationsMs(events: ChatStreamEvent[] | undefined): Record<string, number> {
  const started = new Map<string, number>();
  const out: Record<string, number> = {};
  for (const ev of events || []) {
    if (ev.type === "agent.started") started.set(`${ev.agent}:${ev.iteration}`, Date.parse(ev.ts));
    else if (ev.type === "agent.completed") {
      const key = `${ev.agent}:${ev.iteration}`;
      const start = started.get(key);
      const end = Date.parse(ev.ts);
      if (start && end && end > start) out[key] = end - start;
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// §7.1 step timeline row (derived from the event stream)
// ---------------------------------------------------------------------------

export interface StepRow {
  key: string; // `${agent}:${iteration}`
  agent: AgentName;
  iteration: number;
  label: string; // agent_label (A4)
  status: "active" | "complete";
  message?: string; // agent.completed.message (A5)
  summary?: Record<string, unknown>; // agent.completed.summary (§5.4)
  liveText?: string; // market_intelligence prose deltas (§7.3)
  typing?: boolean; // art_director raw-JSON pulse (§7.3)
  repair?: {
    score: number;
    applied: string[];
    will_rebuild: boolean;
  };
  logs?: { level: "info" | "warn" | "error"; message: string }[];
}

/** Derive the §7.1 step rows from the ordered event list (§5.6 ordering). */
export function deriveStepRows(events: ChatStreamEvent[]): StepRow[] {
  const rows: StepRow[] = [];
  const findActive = (agent: AgentName, iteration: number) =>
    rows.find(
      (r) => r.agent === agent && r.iteration === iteration && r.status === "active"
    );

  for (const ev of events) {
    switch (ev.type) {
      case "agent.started":
        rows.push({
          key: `${ev.agent}:${ev.iteration}`,
          agent: ev.agent,
          iteration: ev.iteration,
          label: ev.agent_label,
          status: "active",
        });
        break;
      case "llm.delta": {
        const row = findActive(ev.agent, 1) ?? rows.find((r) => r.agent === ev.agent && r.status === "active");
        if (!row) break;
        // §7.3: MI deltas are prose; AD deltas are raw JSON — pulse only.
        if (ev.agent === "market_intelligence") {
          row.liveText = (row.liveText || "") + ev.delta;
        } else {
          row.typing = true;
        }
        break;
      }
      case "agent.completed": {
        const row = findActive(ev.agent, ev.iteration);
        if (row) {
          row.status = "complete";
          row.message = ev.message;
          row.summary = ev.summary;
        }
        break;
      }
      case "self.correction": {
        const row = [...rows]
          .reverse()
          .find((r) => r.agent === "compliance_critic" && r.iteration === ev.iteration);
        if (row) {
          row.repair = { score: ev.score, applied: ev.applied, will_rebuild: ev.will_rebuild };
        }
        break;
      }
      case "log.line": {
        const row = [...rows].reverse().find((r) => r.status === "active");
        if (row) {
          row.logs = [...(row.logs || []), { level: ev.level, message: ev.message }];
        }
        break;
      }
      default:
        break;
    }
  }
  return rows;
}

// ---------------------------------------------------------------------------
// EP-18 — poster reference registry (client-only; additive, no locked keys)
// ---------------------------------------------------------------------------

/** One generated poster, tracked so chat agents know which prompt to edit. */
export interface PosterEntry {
  id: string; // `${run_id}::${ratio}` — dedupes re-renders of the same run
  name: string; // user-editable; defaults to posterDefaultName(ratio)
  ratio: string; // "1:1" | "9:16" | "16:9" | "A4"
  url: string; // servable /static/renders/... URL (thumbnail + target)
  image_prompt: string; // the prompt that produced this poster (empty if unknown)
}

/** Default chip name per requested spec, e.g. "Square Poster 1:1". */
export function posterDefaultName(ratio: string): string {
  const known: Record<string, string> = {
    "1:1": "Square Poster 1:1",
    "9:16": "Vertical Poster 9:16",
    "16:9": "Landscape Poster 16:9",
    A4: "Print Poster A4",
  };
  return known[ratio] || `Poster ${ratio}`;
}

/**
 * Keep the AI's product name as the poster name — compact and readable.
 * Anything past ~24 chars is trimmed on a word boundary; ratio fallback
 * applies only when the run carried no product name.
 */
export function posterNameFromRun(productName: string | undefined, ratio: string): string {
  const base = (productName || "").replace(/\s+/g, " ").trim();
  if (!base) return posterDefaultName(ratio);
  const compact =
    base.length > 24 ? base.slice(0, 24).replace(/\s+\S*$/, "").trimEnd() : base;
  return compact || posterDefaultName(ratio);
}
