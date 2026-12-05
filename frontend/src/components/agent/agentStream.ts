/**
 * SSE client for POST /api/agent/chat.
 *
 * The route streams `event: <name>` + `data: <json>` frames. `: ping` comment
 * lines are keepalives. Pre-stream HTTP errors (400/404/422) resolve to null and
 * fire onHttpError; a dropped socket before a terminal event fires onDropped.
 */

import type { AgentPlan, Artifact, ToolCall } from "./agentTypes";
import type { UiCard } from "./cards/uiCardTypes";

export type AgentEvent =
  | {
      type: "run.started";
      turn_id: string;
      llm_mode: "live" | "fallback";
      model: string | null;
      product_name: string;
      brand_id: string;
      ratios: string[];
      resumed: boolean;
    }
  | { type: "session.restored"; calls: ToolCall[]; artifacts: Artifact[] }
  | { type: "thought"; step: number; text: string }
  | {
      type: "tool.started";
      step: number;
      call_id: string;
      name: string;
      title: string;
      args: Record<string, unknown>;
    }
  | {
      type: "tool.completed";
      step: number;
      call_id: string;
      name: string;
      summary: string;
      duration_ms: number;
      artifacts?: Artifact[];
    }
  | {
      type: "tool.failed";
      step: number;
      call_id: string;
      name: string;
      error: string;
      duration_ms: number;
      retryable: boolean;
    }
  | { type: "artifact"; artifact: Artifact }
  | { type: "ui.card"; card: UiCard }
  | { type: "assistant.message"; step: number; text: string }
  | { type: "plan"; plan: AgentPlan }
  | {
      type: "run.paused";
      reason: string;
      turn_id: string;
      step: number;
      calls: ToolCall[];
      artifacts: Artifact[];
      message: string;
    }
  | {
      type: "run.completed";
      turn_id: string;
      summary: string;
      calls: ToolCall[];
      artifacts: Artifact[];
      final: Record<string, unknown>;
    }
  | { type: "run.error"; code: string; message: string; retryable: boolean }
  | { type: "log.line"; level: "info" | "warn" | "error"; message: string };

export interface AgentRequestBody {
  session_id: string;
  chat_history?: { role: string; text: string }[];
  message: string;
  product_name: string;
  palette_data: Record<string, unknown>;
  product_bbox: Record<string, unknown>;
  offer_objective?: string;
  product_description?: string;
  raw_image_paths?: string[];
  clean_image_paths?: string[];
  active_variant?: string;
  brand_id?: string;
  ratios?: string[];
  image_model?: string;
  staging_archetype?: string;
  use_ai_image?: boolean;
  // The poster being refined (EP-18 reference registry).
  reference_artifact_id?: string;
  reference_ratio?: string;
  // Resume a paused turn from its checkpoint.
  resume_turn_id?: string;
}

export interface AgentStreamHandlers {
  onEvent: (event: AgentEvent) => void;
  onHttpError: (err: { status: number; code: string; message: string }) => void;
  onDropped: (reason: "user" | "drop") => void;
}

export interface AgentStreamHandle {
  abort: () => void;
}

export const AGENT_ERROR_MESSAGES: Record<string, string> = {
  agent_failed: "The agent hit an error before finishing.",
  product_required: "Add a product photo or URL first.",
  brand_not_found: "That brand kit wasn't found.",
  turn_not_found: "That saved turn no longer exists.",
  turn_running: "That turn is still stopping. Try resuming again in a moment.",
  network_error: "Could not reach the server. Check that the backend is running.",
};

export function agentErrorMessage(code: string): string {
  return AGENT_ERROR_MESSAGES[code] || "Something went wrong. Please try again.";
}

export function newSessionId(): string {
  const bytes = new Uint8Array(4);
  crypto.getRandomValues(bytes);
  return "chat_" + Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

async function readHttpError(res: Response) {
  const raw: unknown = await res.json().catch(() => null);
  const data = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : null;
  const detail = data?.detail;
  let code = "";
  let message = "";
  if (typeof detail === "string") {
    message = detail;
  } else if (detail && typeof detail === "object") {
    const d = detail as Record<string, unknown>;
    code = String(d.code || "");
    message = String(d.message || d.msg || "");
  }
  if (!code && data?.code) code = String(data.code);
  if (!message && data?.message) message = String(data.message);
  if (!code) {
    code =
      res.status === 422
        ? "validation_failed"
        : res.status === 400
          ? "product_required"
          : res.status === 404
            ? "turn_not_found"
            : "http_error";
  }
  if (!message) message = `Request failed with status ${res.status}.`;
  return { status: res.status, code, message };
}

export async function openAgentStream(
  body: AgentRequestBody,
  handlers: AgentStreamHandlers
): Promise<AgentStreamHandle | null> {
  let res: Response;
  try {
    res = await fetch("/api/agent/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    handlers.onHttpError({
      status: 0,
      code: "network_error",
      message: agentErrorMessage("network_error"),
    });
    return null;
  }

  if (!res.ok) {
    handlers.onHttpError(await readHttpError(res));
    return null;
  }
  if (!(res.headers.get("content-type") || "").includes("text/event-stream")) {
    handlers.onHttpError({
      status: res.status,
      code: "not_a_stream",
      message: "The server did not return an event stream.",
    });
    return null;
  }

  const reader = res.body?.getReader();
  if (!reader) {
    handlers.onHttpError({
      status: res.status,
      code: "no_body",
      message: "The server returned no stream body.",
    });
    return null;
  }

  let aborted = false;
  let sawTerminal = false;
  const decoder = new TextDecoder();
  let buffer = "";

  const pump = async () => {
    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let match: RegExpMatchArray | null;
        while ((match = buffer.match(/\r?\n\r?\n/)) !== null) {
          const at = match.index ?? 0;
          const frame = buffer.slice(0, at);
          buffer = buffer.slice(at + match[0].length);
          const parsed = parseFrame(frame);
          if (!parsed) continue;
          handlers.onEvent(parsed);
          if (
            parsed.type === "run.completed" ||
            parsed.type === "run.error" ||
            parsed.type === "run.paused"
          ) {
            sawTerminal = true;
          }
        }
      }
    } catch {
      aborted = true; // reader.cancel() rejects the in-flight read
    } finally {
      try {
        reader.releaseLock();
      } catch {
        /* already released */
      }
      if (!sawTerminal) handlers.onDropped(aborted ? "user" : "drop");
    }
  };

  void pump();

  return {
    abort: () => {
      aborted = true;
      reader.cancel().catch(() => {});
    },
  };
}

function parseFrame(frame: string): AgentEvent | null {
  let eventName = "";
  let dataLine = "";
  for (const rawLine of frame.split("\n")) {
    const line = rawLine.replace(/\r$/, "");
    if (line.startsWith(":")) continue;
    if (line.startsWith("event:")) eventName = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLine = line.slice(5).trim();
  }
  if (!eventName || !dataLine) return null;

  let data: Record<string, unknown>;
  try {
    const parsed: unknown = JSON.parse(dataLine);
    if (!parsed || typeof parsed !== "object") return null;
    data = parsed as Record<string, unknown>;
  } catch {
    return null;
  }
  switch (eventName) {
    case "run.started":
      return {
        type: "run.started",
        turn_id: String(data.turn_id ?? ""),
        llm_mode: data.llm_mode === "live" ? "live" : "fallback",
        model: typeof data.model === "string" ? data.model : null,
        product_name: String(data.product_name ?? ""),
        brand_id: String(data.brand_id ?? ""),
        ratios: Array.isArray(data.ratios) ? (data.ratios as string[]) : [],
        resumed: Boolean(data.resumed),
      };
    case "session.restored":
      return {
        type: "session.restored",
        calls: Array.isArray(data.calls) ? (data.calls as ToolCall[]) : [],
        artifacts: Array.isArray(data.artifacts) ? (data.artifacts as Artifact[]) : [],
      };
    case "thought":
      return { type: "thought", step: Number(data.step ?? 0), text: String(data.text ?? "") };
    case "tool.started":
      return {
        type: "tool.started",
        step: Number(data.step ?? 0),
        call_id: String(data.call_id ?? ""),
        name: String(data.name ?? ""),
        title: String(data.title ?? data.name ?? ""),
        args: data.args && typeof data.args === "object" ? (data.args as Record<string, unknown>) : {},
      };
    case "tool.completed":
      return {
        type: "tool.completed",
        step: Number(data.step ?? 0),
        call_id: String(data.call_id ?? ""),
        name: String(data.name ?? ""),
        summary: String(data.summary ?? ""),
        duration_ms: Number(data.duration_ms ?? 0),
        artifacts: Array.isArray(data.artifacts) ? (data.artifacts as Artifact[]) : undefined,
      };
    case "tool.failed":
      return {
        type: "tool.failed",
        step: Number(data.step ?? 0),
        call_id: String(data.call_id ?? ""),
        name: String(data.name ?? ""),
        error: String(data.error ?? ""),
        duration_ms: Number(data.duration_ms ?? 0),
        retryable: Boolean(data.retryable),
      };
    case "artifact":
      return { type: "artifact", artifact: data.artifact as Artifact };
    case "ui.card":
      return data.card ? ({ type: "ui.card", card: data.card as UiCard }) : null;
    case "assistant.message":
      return { type: "assistant.message", step: Number(data.step ?? 0), text: String(data.text ?? "") };
    case "plan":
      return { type: "plan", plan: data.plan as AgentPlan };
    case "run.paused":
      return {
        type: "run.paused",
        reason: String(data.reason ?? "cancelled"),
        turn_id: String(data.turn_id ?? ""),
        step: Number(data.step ?? 0),
        calls: Array.isArray(data.calls) ? (data.calls as ToolCall[]) : [],
        artifacts: Array.isArray(data.artifacts) ? (data.artifacts as Artifact[]) : [],
        message: String(data.message ?? ""),
      };
    case "run.completed":
      return {
        type: "run.completed",
        turn_id: String(data.turn_id ?? ""),
        summary: String(data.summary ?? ""),
        calls: Array.isArray(data.calls) ? (data.calls as ToolCall[]) : [],
        artifacts: Array.isArray(data.artifacts) ? (data.artifacts as Artifact[]) : [],
        final: (data.final && typeof data.final === "object" ? data.final : {}) as Record<string, unknown>,
      };
    case "run.error":
      return {
        type: "run.error",
        code: String(data.code ?? ""),
        message: String(data.message ?? ""),
        retryable: Boolean(data.retryable),
      };
    case "log.line":
      return {
        type: "log.line",
        level: data.level === "warn" || data.level === "error" ? data.level : "info",
        message: String(data.message ?? ""),
      };
    default:
      return null;
  }
}
