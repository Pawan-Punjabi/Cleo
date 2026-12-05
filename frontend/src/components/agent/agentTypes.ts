/**
 * Types for the studio agent panel (POST /api/agent/chat).
 *
 * The panel is a local transcript of what the agent did: thoughts, tool calls,
 * artifacts and the final reply. The backend owns the pipeline state; these
 * types only describe what the SSE stream carries.
 */

import type { UiCard } from "./cards/uiCardTypes";

export interface PosterEntry {
  id: string; // `${run_id}::${ratio}` — dedupes re-renders of the same run
  name: string;
  ratio: string;
  url: string;
  image_prompt: string;
}

export interface Artifact {
  id: string;
  ratio: string;
  url: string;
  name?: string;
  prompt?: string;
  run_id?: string;
}

export interface PlanStep {
  id: number;
  tool: string;
  title: string;
  status: "pending" | "running" | "done";
}

export interface AgentPlan {
  goal?: string;
  ratios?: string[];
  steps: PlanStep[];
}

export type ToolStatus = "running" | "ok" | "failed";

export interface ToolCall {
  call_id: string;
  step: number;
  name: string;
  title: string;
  args: Record<string, unknown>;
  status: ToolStatus;
  summary?: string;
  error?: string;
  retryable?: boolean;
  duration_ms?: number;
  artifacts?: Artifact[];
}

export type ChatItem =
  | { kind: "user"; id: string; text: string }
  | { kind: "assistant"; id: string; text: string }
  | { kind: "reasoning"; id: string; thoughts: string[] }
  | { kind: "tool"; id: string; call: ToolCall }
  | { kind: "artifact"; id: string; artifact: Artifact }
  | { kind: "card"; id: string; card: UiCard }
  | { kind: "notice"; id: string; level: "info" | "warn" | "error"; text: string };

export interface AgentRunMeta {
  run_id: string;
  turn_id: string;
  llm_mode: "live" | "fallback";
  model: string | null;
  ratios: string[];
  resumed: boolean;
}

export type AgentPhase = "idle" | "streaming" | "paused" | "error";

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

/** Keep the product name (compact) as the poster name; ratio is the fallback. */
export function posterNameFromRun(productName: string | undefined, ratio: string): string {
  const base = (productName || "").replace(/\s+/g, " ").trim();
  if (!base) return posterDefaultName(ratio);
  const compact =
    base.length > 24 ? base.slice(0, 24).replace(/\s+\S*$/, "").trimEnd() : base;
  return compact || posterDefaultName(ratio);
}
