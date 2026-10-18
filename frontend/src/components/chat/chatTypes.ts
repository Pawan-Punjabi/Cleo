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
  | RunErrorEvent;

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
