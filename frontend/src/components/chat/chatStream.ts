/**
 * SSE client for POST /api/agent/chat — EP-14 / CLEO-SSE-Chat-Pipeline/1.
 *
 * §5.1: fetch + ReadableStream reader (browser EventSource cannot POST).
 * Frames are `event: <name>` + `data: <json>` + blank line; `: ping` comment
 * lines are keepalives and never parsed as events. §5.8: pre-stream HTTP
 * errors (422/400/404) surface via onHttpError; a dropped socket before the
 * terminal event surfaces via onStreamDropped (client treats it retryable).
 */

import type { ChatStreamEvent } from "./chatTypes";

export interface ChatStreamHandlers {
  onEvent: (event: ChatStreamEvent) => void;
  onHttpError: (err: { status: number; code: string; message: string }) => void;
  onStreamDropped: (reason: "user" | "drop") => void;
}

export interface ChatStreamHandle {
  abort: () => void;
}

/** §5.8 fixed run.error codes + pre-stream codes -> human messages. */
export const STREAM_ERROR_MESSAGES: Record<string, string> = {
  agent_failed: "A pipeline agent failed after retries.",
  llm_failed: "The model call failed and no fallback was available.",
  stream_interrupted: "The stream was interrupted before the run finished.",
  product_required: "Add a product photo or URL first.",
  brand_not_found: "That brand kit wasn't found.",
};

export function streamErrorMessage(code: string): string {
  return STREAM_ERROR_MESSAGES[code] || "Something went wrong. Please try again.";
}

/** §6.3 request body — AdGenerationRequest fields + chat/session fields. */
export interface ChatRequestBody {
  session_id: string; // "chat_" + 8 hex, client-generated (A3 echo)
  chat_history?: { role: string; content: string }[];
  message: string; // the campaign brief (required)
  product_name: string;
  palette_data: Record<string, unknown>;
  product_bbox: Record<string, unknown>;
  offer_objective?: string;
  product_description?: string;
  raw_image_paths?: string[];
  clean_image_paths?: string[];
  active_variant?: string; // default "A"
  brand_id?: string; // default "" = unbranded
  ratios?: string[]; // default all four
  // EP-16 optional offer/price signals (badge engine).
  campaign_goal?: string;
  discount_percent?: number;
  price_text?: string;
  price_was?: string;
  price_now?: string;
  region?: string;
  locale?: string;
  // EP-15 optional structured brief inputs (empty/absent = today's behavior).
  audience?: string;
  tone_of_voice?: string;
  cta_text?: string; // the backend clamps to 20 chars
  design_archetype?: string; // one of the four REQ-4.3 snake keys
  disclaimer_text?: string;
  require_logo?: boolean;
  // EP-17 optional staged scene; omit entirely for today's grounded cut-out.
  scene?: { family: string; framing: string } | null;
  // Image Generation & Google Flow reference controls
  image_model?: string;
  staging_archetype?: string;
  image_prompt?: string;
  use_ai_image?: boolean;
  // EP-18 reference-poster editing: scope the run to a generated poster's
  // format + stabilize its prompt. Additive; AgentChatRequest accepts these.
  aspect_ratio?: string;
}

/** "chat_" + 8 hex, client-generated per §6.3. */
export function newSessionId(): string {
  const bytes = new Uint8Array(4);
  crypto.getRandomValues(bytes);
  return (
    "chat_" +
    Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("")
  );
}

interface RawSseError {
  status: number;
  code: string;
  message: string;
}

/** Parse a pre-stream HTTP error body per §5.8 (422 detail | 400/404 {code,message}). */
async function readHttpError(res: Response): Promise<RawSseError> {
  const data: any = await res.json().catch(() => null);
  const detail = data?.detail;
  let code = "";
  let message = "";
  if (typeof detail === "string") {
    message = detail;
  } else if (detail && typeof detail === "object") {
    code = String(detail.code || "");
    message = String(detail.message || detail.msg || "");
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
            ? "brand_not_found"
            : "http_error";
  }
  if (!message) message = `Request failed with status ${res.status}.`;
  return { status: res.status, code, message };
}

/**
 * Open the SSE stream. Resolves null when the stream never opened (pre-stream
 * HTTP error — handlers.onHttpError fires). Resolves a handle once the stream
 * is open; the handle aborts the client reader (Stop button, §7.4).
 */
export async function openChatStream(
  body: ChatRequestBody,
  handlers: ChatStreamHandlers
): Promise<ChatStreamHandle | null> {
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
      message: "Could not reach the server. Check that the backend is running.",
    });
    return null;
  }

  if (!res.ok) {
    const parsed = await readHttpError(res);
    handlers.onHttpError(parsed);
    return null;
  }

  const contentType = res.headers.get("content-type") || "";
  if (!contentType.includes("text/event-stream")) {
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

        // Frames are separated by a blank line (§5.1). Accept both LF and CRLF
        // delimiters (FE-03) so a CRLF-emitting server still parses.
        let match: RegExpMatchArray | null;
        while ((match = buffer.match(/\r?\n\r?\n/)) !== null) {
          const at = match.index ?? 0;
          const frame = buffer.slice(0, at);
          buffer = buffer.slice(at + match[0].length);
          const parsed = parseFrame(frame);
          if (parsed) {
            handlers.onEvent(parsed);
            if (
              parsed.type === "run.completed" ||
              parsed.type === "run.error"
            ) {
              sawTerminal = true;
            }
          }
        }
      }
    } catch {
      // reader.cancel() rejects the in-flight read — expected on Stop.
      aborted = true;
    } finally {
      try {
        reader.releaseLock();
      } catch {
        /* already released */
      }
      if (!sawTerminal) {
        // §6.5: no partial run.completed on cancellation/drop.
        handlers.onStreamDropped(aborted ? "user" : "drop");
      }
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

/** Parse one SSE frame: `event: <name>` + `data: <json>`; `:` lines are comments. */
function parseFrame(frame: string): ChatStreamEvent | null {
  let eventName = "";
  let dataLine = "";
  for (const rawLine of frame.split("\n")) {
    const line = rawLine.replace(/\r$/, "");
    if (line.startsWith(":")) continue; // §5.1 keepalive comment (`: ping`)
    if (line.startsWith("event:")) eventName = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLine = line.slice(5).trim();
  }
  if (!eventName || !dataLine) return null;

  let data: any;
  try {
    data = JSON.parse(dataLine);
  } catch {
    return null;
  }

  switch (eventName) {
    case "run.started":
      return {
        type: "run.started",
        seq: data.seq,
        run_id: data.run_id,
        ts: data.ts,
        llm_mode: data.llm_mode,
        model: data.model ?? null,
        active_variant: data.active_variant,
        product_name: data.product_name,
        brand_id: data.brand_id ?? "",
        ratios: Array.isArray(data.ratios) ? data.ratios : [],
        session_id: data.session_id ?? "",
      };
    case "agent.started":
      return {
        type: "agent.started",
        seq: data.seq,
        run_id: data.run_id,
        ts: data.ts,
        agent: data.agent,
        iteration: data.iteration,
        agent_label: data.agent_label,
      };
    case "llm.delta":
      return {
        type: "llm.delta",
        seq: data.seq,
        run_id: data.run_id,
        ts: data.ts,
        agent: data.agent,
        delta: data.delta,
      };
    case "agent.completed":
      return {
        type: "agent.completed",
        seq: data.seq,
        run_id: data.run_id,
        ts: data.ts,
        agent: data.agent,
        iteration: data.iteration,
        summary: data.summary ?? {},
        message: data.message ?? "",
      };
    case "self.correction":
      return {
        type: "self.correction",
        seq: data.seq,
        run_id: data.run_id,
        ts: data.ts,
        iteration: data.iteration,
        score: data.score,
        applied: Array.isArray(data.applied) ? data.applied : [],
        layout_overrides: data.layout_overrides ?? {},
        will_rebuild: Boolean(data.will_rebuild),
      };
    case "log.line":
      return {
        type: "log.line",
        seq: data.seq,
        run_id: data.run_id,
        ts: data.ts,
        level: data.level,
        message: data.message,
      };
    case "run.completed":
      return {
        type: "run.completed",
        seq: data.seq,
        run_id: data.run_id,
        ts: data.ts,
        is_approved: Boolean(data.is_approved),
        overall_score: data.overall_score ?? 0,
        iteration_count: data.iteration_count ?? 1,
        final: data.final ?? {},
      };
    case "run.error":
      return {
        type: "run.error",
        seq: data.seq,
        run_id: data.run_id,
        ts: data.ts,
        code: data.code,
        message: data.message,
        agent: data.agent ?? null,
        retryable: Boolean(data.retryable),
      };
    // --- plan-first chat router (additive; spec plan-first-chat-router §7) ---
    case "plan.updated":
      return {
        type: "plan.updated",
        seq: data.seq,
        run_id: data.run_id,
        ts: data.ts,
        plan: data.plan ?? {},
        awaits: data.awaits ?? null,
      };
    case "step.updated":
      return {
        type: "step.updated",
        seq: data.seq,
        run_id: data.run_id,
        ts: data.ts,
        step_id: data.step_id,
        agent: data.agent,
        status: data.status,
      };
    case "agent.message":
      return {
        type: "agent.message",
        seq: data.seq,
        run_id: data.run_id,
        ts: data.ts,
        agent: data.agent,
        display_name: data.display_name ?? data.agent,
        text: data.text ?? "",
        recipient: data.recipient,
      };

    default:
      return null; // §4: unknown names stay ignored (additive events tolerated)
  }
}
