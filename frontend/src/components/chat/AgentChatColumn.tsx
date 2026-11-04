import React, { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, ImagePlus, MessageSquare, RotateCcw } from "lucide-react";
import { ContextBar } from "./ContextBar";
import { StepTimeline, type RunPhase } from "./StepTimeline";
import { RenderCard } from "./RenderCard";
import { Composer } from "./Composer";
import { PlanCard, BotBubble } from "./PlanCard";
import {
  newSessionId,
  openChatStream,
  streamErrorMessage,
  type ChatRequestBody,
} from "./chatStream";
import {
  agentDurationsMs,
  type AgentMessageEvent,
  type ChatMessage,
  type PlanUpdatedEvent,
  type PosterEntry,
  type RenderSummary,
} from "./chatTypes";

interface AgentChatColumnProps {
  ingestData: any;
  brandId: string;
  activeAspect: string;
  onSelectAspect: (aspect: string) => void;
  activeVariant: string;
  apiOnline: boolean;
  onIngestComplete: (data: any) => void;
  onRenderReady: (urls: Record<string, string>) => void;
  onRunComplete: (final: Record<string, unknown>, runId?: string, imagePrompt?: string) => void;
  imageModel?: string;
  stagingArchetype?: string;
  // EP-18 — poster reference registry (owned by App.tsx).
  posters?: PosterEntry[];
  referencePosterId?: string | null;
  onSelectPoster?: (id: string) => void;
  onRenamePoster?: (id: string, name: string) => void;
  // EP-18 v2 — chips pinned by the user via "Add poster" (never auto).
  stripPosters?: PosterEntry[];
  onPinToStrip?: (id: string) => void;
  onUnpinFromStrip?: (id: string) => void;
}

interface RunMeta {
  llm_mode: "live" | "fallback";
  model: string | null;
  ratios: string[];
  brand_id: string;
  session_id: string;
}

interface ComposerActions {
  openFilePicker: () => void;
  openUrlInput: () => void;
  focusTextarea: () => void;
}

const MIN_WIDTH = 340;
const MAX_WIDTH = 420;

const newMessageId = () =>
  (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`);

/**
 * §3.6 "No product": a usable image must exist before a turn can run.
 *
 * Both ingest routes must satisfy this:
 * - POST /api/ingest-product (photo)  -> raw_image_paths / clean_image_paths,
 *   plus clean_image_url(s) and raw_image_path (routes.py:166-183).
 * - POST /api/ingest-url      (URL)   -> raw_image_urls + clean_image_paths
 *   ONLY (routes.py:393-405); it returns no raw_image_paths and no
 *   clean_image_url(s). Accepting raw_image_urls/clean_image_paths here is
 *   what lets a successful URL import clear the send gate.
 */
function hasUsableImage(ingestData: any): boolean {
  const nonEmpty = (v: any) => Array.isArray(v) && v.length > 0;
  return Boolean(
    ingestData?.clean_image_url ||
      nonEmpty(ingestData?.clean_image_urls) ||
      nonEmpty(ingestData?.raw_image_paths) ||
      ingestData?.raw_image_path ||
      nonEmpty(ingestData?.raw_image_urls) ||
      nonEmpty(ingestData?.clean_image_paths)
  );
}

/**
 * EP-14 Agent Chat Column — ChatGPT/Gemini-style streaming chat that runs the
 * whole 4-agent pipeline per turn (§3.2). Consumes the locked §5 protocol
 * exactly as mapped in §7; hands the run result up to App.tsx via
 * onRenderReady / onRunComplete (§10). Owns only its own transcript state.
 */
export const AgentChatColumn: React.FC<AgentChatColumnProps> = ({
  ingestData,
  brandId,
  activeAspect,
  onSelectAspect,
  activeVariant,
  apiOnline,
  onIngestComplete,
  onRenderReady,
  onRunComplete,
  imageModel = "google/flow",
  stagingArchetype = "auto",
  posters,
  referencePosterId,
  onSelectPoster,
  onRenamePoster,
  stripPosters,
  onPinToStrip,
  onUnpinFromStrip,
}) => {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [runMeta, setRunMeta] = useState<RunMeta | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [collapsed, setCollapsed] = useState(false);
  const [width, setWidth] = useState(380);

  const sessionIdRef = useRef<string>(newSessionId());
  const abortRef = useRef<{ abort: () => void } | null>(null);
  const lastSentTextRef = useRef<string>("");
  const composerActionsRef = useRef<ComposerActions | null>(null);
  const transcriptRef = useRef<HTMLDivElement>(null);
  const resizeRef = useRef<{ startX: number; startWidth: number } | null>(null);
  // FE-01: synchronous "one POST per turn" guard. Assistant-message state
  // (`streaming`) is not armed until the stream opens, so a second send during
  // the fetch window would open a concurrent stream. Set before `await`,
  // cleared on terminal/drop/pre-stream error.
  const sendingRef = useRef(false);
  // FE-02: `run.started.ratios` (A2) is captured into state, but the same
  // onEvent closure reads it back before React commits — so keep it in a ref
  // that `run.completed` can read as the current run's value.
  const runMetaRef = useRef<RunMeta | null>(null);

  const streaming = messages.some((m) => m.status === "streaming");
  const refPoster = posters?.find((p) => p.id === referencePosterId);
  const hasPosterRef = Boolean(referencePosterId && refPoster);

  // Auto-scroll the transcript as events arrive.
  useEffect(() => {
    const el = transcriptRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages]);

  const patchActiveAssistant = (
    patch: (msg: ChatMessage) => ChatMessage
  ) => {
    setMessages((prev) => {
      const idx = [...prev]
        .map((m, i) => ({ m, i }))
        .reverse()
        .find(({ m }) => m.role === "assistant")?.i;
      if (idx === undefined) return prev;
      const next = [...prev];
      next[idx] = patch(next[idx]);
      return next;
    });
  };

  // §3.4 composer attach — forwards to the pre-existing ingest route.
  const handleAttachFiles = async (files: File[]) => {
    const formData = new FormData();
    formData.append("product_name", ingestData?.product_name || "");
    formData.append("offer_objective", ingestData?.offer_objective || "");
    formData.append("product_description", ingestData?.product_description || "");
    files.forEach((f) => formData.append("files", f));
    formData.append("file", files[0]);
    try {
      const res = await fetch("/api/ingest-product", {
        method: "POST",
        body: formData,
      });
      const data = await res.json().catch(() => null);
      if (!res.ok || !data) {
        setNotice("Import failed — please try again.");
        return;
      }
      setNotice(null);
      onIngestComplete(data);
    } catch {
      setNotice("Could not reach the server. Check that the backend is running.");
    }
  };

  // §3.4 paste-URL — forwards to the pre-existing ingest route.
  const handleImportUrl = async (url: string) => {
    try {
      const res = await fetch("/api/ingest-url", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ product_url: url }),
      });
      const data = await res.json().catch(() => null);
      if (!res.ok || !data) {
        setNotice("Could not import that URL — try uploading a product photo instead.");
        return;
      }
      setNotice(null);
      onIngestComplete(data);
    } catch {
      setNotice("Could not reach the server. Check that the backend is running.");
    }
  };

  const handleSend = async (text: string) => {
    if (streaming || sendingRef.current) return;

    if (!hasPosterRef) {
      setNotice("Chat is only available after referring a poster. Please select or pin a poster reference above.");
      return;
    }

    // §3.6 "No product" — turn is not sent; inline system bubble instead.
    // The notice (rendered below) carries Attach-photos / Paste-URL buttons
    // that call straight into the composer actions, so this is a visible,
    // actionable affordance — never a silent no-op.
    if (!hasUsableImage(ingestData) && !refPoster) {
      setNotice(
        ingestData
          ? "That import didn’t return a usable product image — try another photo or URL."
          : "Add a product photo or URL first."
      );
      return;
    }

    // FE-01 — arm the synchronous guard before the fetch; the assistant bubble
    // that arms the UI-level `streaming` check is not created until it opens.
    sendingRef.current = true;
    lastSentTextRef.current = text;
    setNotice(null);

    const userMsg: ChatMessage = {
      id: newMessageId(),
      role: "user",
      ts: new Date().toISOString(),
      content: text,
      status: "complete",
    };
    setMessages((prev) => [...prev, userMsg]);

    // §6.3 request body — AdGenerationRequest fields + chat/session fields.
    // URL-ingest (routes.py:401-402) supplies `clean_image_paths` (an absolute
    // local path) and only a URL for the raw side; `clean_image_paths` is
    // forwarded below, which is the usable image the backend consumes
    // (routes_agent.py:126-131, canvas_builder.py:29-30). raw_image_urls is a
    // servable URL, not a filesystem path, so it is deliberately NOT put into
    // raw_image_paths — the graph never reads raw_image_path (verified: no
    // consumer outside state.py). Photo-ingest still sends both as before.
    const body: ChatRequestBody = {
      session_id: sessionIdRef.current,
      chat_history: messages.map(m => ({ role: m.role === "user" ? "user" : "assistant", content: m.content })).filter(m => m.content.trim() !== ""),
      message: text,
      product_name: ingestData.product_name || "",
      palette_data: ingestData.palette_data || {},
      product_bbox: ingestData.product_bbox || {},
      offer_objective: ingestData.offer_objective || "",
      product_description: ingestData.product_description || "",
      raw_image_paths:
        ingestData.raw_image_paths ||
        (ingestData.raw_image_path ? [ingestData.raw_image_path] : []),
      clean_image_paths:
        ingestData.clean_image_paths ||
        (ingestData.clean_image_path ? [ingestData.clean_image_path] : []),
      active_variant: activeVariant,
      brand_id: brandId || "",
      image_model: imageModel,
      staging_archetype: stagingArchetype,
      use_ai_image: true,
    };

    // EP-18 — reference-poster scoping. When a generated poster is selected,
    // the follow-up run re-renders ONLY that poster's ratio (format scoping).
    // Planning-router decision (2026-10-27): the prompt is NEVER seeded from
    // the poster's previous prompt — agents write a BRAND-NEW prompt from the
    // user's chat request; the note only names the target poster.
    if (refPoster) {
      body.aspect_ratio = refPoster.ratio;
      body.ratios = [refPoster.ratio];
      body.message = `${text}\n\n[Reference: re-rendering poster "${refPoster.name}" (ratio ${refPoster.ratio}). Write a brand-new poster prompt from the request above — do not reuse any earlier prompt.]`;
    }

    const handle = await openChatStream(body, {
      onEvent: (ev) => {
        if (ev.type === "run.started") {
          const meta: RunMeta = {
            llm_mode: ev.llm_mode,
            model: ev.model,
            ratios: ev.ratios,
            brand_id: ev.brand_id,
            session_id: ev.session_id,
          };
          runMetaRef.current = meta;
          setRunMeta(meta);
        }
        patchActiveAssistant((m) => ({
          ...m,
          events: [...(m.events || []), ev],
        }));

        if (
          ev.type === "agent.completed" &&
          ev.agent === "canvas_builder" &&
          ev.summary.rendered_image_urls &&
          Object.keys(ev.summary.rendered_image_urls).length > 0
        ) {
          // REQ-14.4 AC2 — hand renders up as soon as they arrive.
          onRenderReady(ev.summary.rendered_image_urls as Record<string, string>);
        }

        if (ev.type === "run.completed") {
          const urls =
            (ev.final.rendered_image_urls as Record<string, string>) || {};
          const hasRenders = Object.keys(urls).length > 0;
          const currentRatios = runMetaRef.current?.ratios;
          const ratios =
            currentRatios && currentRatios.length > 0
              ? currentRatios
              : Object.keys(urls);

          // Only attach a render card if posters were actually rendered from an approved generation run
          const render: RenderSummary | undefined = hasRenders
            ? {
                run_id: ev.run_id,
                ratios,
                active_ratio:
                  activeAspect && urls[activeAspect] ? activeAspect : ratios[0],
                rendered_image_urls: urls,
                overall_quality_score: Number(
                  ev.final.overall_quality_score ?? ev.overall_score
                ),
                is_approved: ev.is_approved,
                iteration_count: ev.iteration_count,
              }
            : undefined;

          patchActiveAssistant((m) => {
            const next = { ...m, status: "complete" as const };
            if (render) {
              next.render = render;
            } else {
              delete next.render;
            }
            return next;
          });
          sendingRef.current = false; // FE-01 — run settled (terminal)

          // EP-18 — the registry records the FRESH prompt this run generated
          // (never an earlier iteration's prompt): read it back off the
          // active variant's spec in the final payload.
          const anyFinal = ev.final as {
            active_variant?: string;
            image_prompt?: string;
            variant_a_spec?: { image_prompt?: string };
            variant_b_spec?: { image_prompt?: string };
          };
          const spec =
            String(anyFinal.active_variant || "A").toUpperCase() === "B"
              ? anyFinal.variant_b_spec
              : anyFinal.variant_a_spec;
          onRunComplete(ev.final, ev.run_id, spec?.image_prompt || anyFinal.image_prompt || "");
        }

        if (ev.type === "run.error") {
          sendingRef.current = false; // FE-01 — run settled (terminal)
          patchActiveAssistant((m) => ({
            ...m,
            status: "error",
            error: {
              code: ev.code,
              message: streamErrorMessage(ev.code),
              retryable: ev.retryable,
            },
          }));
        }
      },
      onHttpError: (err) => {
        // §7.5 — system bubble only; no assistant run bubble; composer enabled.
        setNotice(streamErrorMessage(err.code));
      },
      onStreamDropped: (reason) => {
        sendingRef.current = false; // FE-01 — stream ended without a terminal
        // §3.6/§7.4 — partial events preserved; retryable.
        patchActiveAssistant((m) => ({
          ...m,
          status: "error",
          error: {
            code: reason === "user" ? "stopped" : "stream_interrupted",
            message:
              reason === "user"
                ? "Run stopped."
                : streamErrorMessage("stream_interrupted"),
            retryable: true,
          },
        }));
      },
    });

    if (!handle) {
      sendingRef.current = false; // FE-01 — stream never opened
      return; // pre-stream HTTP error — notice already set
    }
    abortRef.current = handle;

    // Stream opened — create the assistant bubble (§7.4).
    const assistantMsg: ChatMessage = {
      id: newMessageId(),
      role: "assistant",
      ts: new Date().toISOString(),
      content: "",
      status: "streaming",
      events: [],
    };
    setMessages((prev) => [...prev, assistantMsg]);
  };

  // §7.4 Stop — aborts the client reader; partial events are preserved.
  const handleStop = () => {
    abortRef.current?.abort();
    abortRef.current = null;
  };

  const handleRetry = () => {
    if (lastSentTextRef.current) handleSend(lastSentTextRef.current);
  };

  // §3.1 user-resizable width (340–420 px) via the left-edge drag handle.
  const handleResizeMouseDown = (e: React.MouseEvent) => {
    e.preventDefault();
    resizeRef.current = { startX: e.clientX, startWidth: width };
    const onMove = (ev: MouseEvent) => {
      if (!resizeRef.current) return;
      const next = resizeRef.current.startWidth + (resizeRef.current.startX - ev.clientX);
      setWidth(Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, next)));
    };
    const onUp = () => {
      resizeRef.current = null;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  // §3.1 collapsed rail — 40 px with an unread pip while a run streams.
  if (collapsed) {
    return (
      <div className="w-10 bg-[var(--cleo-canvas)] border-l border-[var(--cleo-hairline)] flex flex-col items-center py-3 z-20">
        <button
          type="button"
          onClick={() => setCollapsed(false)}
          className="p-1.5 rounded-full text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Expand chat"
          aria-label="Expand chat column"
        >
          <ChevronLeft className="w-4 h-4" />
        </button>
        <div className="w-4 h-[1px] bg-[var(--cleo-hairline)] my-2" />
        <MessageSquare className="w-4 h-4 text-black/50" />
        {streaming && (
          <span
            className="mt-1.5 w-2 h-2 rounded-full bg-[var(--cleo-accent-magenta)] animate-pulse"
            title="Pipeline running"
          />
        )}
      </div>
    );
  }

  return (
    <aside
      style={{ width }}
      className="bg-[var(--cleo-canvas)] border-l border-[var(--cleo-hairline)] flex flex-col h-full overflow-hidden z-20 relative"
      aria-label="Agent chat column"
    >
      {/* Resize handle (§3.1) */}
      <div
        onMouseDown={handleResizeMouseDown}
        className="absolute left-0 top-0 bottom-0 w-1 cursor-col-resize hover:bg-[var(--cleo-hairline)] z-30"
        title={`Resize (currently ${width}px)`}
        aria-label="Resize chat column"
        role="separator"
        aria-orientation="vertical"
      />

      {/* Column header */}
      <div className="h-10 border-b border-[var(--cleo-hairline)] px-3 flex items-center justify-between bg-[var(--cleo-canvas)]">
        <div className="flex items-center gap-1.5">
          <span className="text-[11px] font-semibold text-[var(--cleo-ink)]">
            Chat
          </span>
          <span
            className={`w-1.5 h-1.5 rounded-full ${
              streaming
                ? "bg-[var(--cleo-accent-magenta)] animate-pulse"
                : "bg-black/20"
            }`}
            title={streaming ? "Pipeline running" : "Idle"}
          />
        </div>
        <button
          type="button"
          onClick={() => setCollapsed(true)}
          className="p-1 rounded-full text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Collapse chat"
          aria-label="Collapse chat column"
        >
          <ChevronRight className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* §3.3 context bar — EP-18 v2 poster reference strip */}
      <ContextBar
        ingestData={ingestData}
        brandId={brandId}
        posters={posters || []}
        stripPosters={stripPosters || []}
        referencePosterId={referencePosterId || null}
        onSelectPoster={(id) => onSelectPoster?.(id)}
        onRenamePoster={(id, name) => onRenamePoster?.(id, name)}
        onPinToStrip={(id) => onPinToStrip?.(id)}
        onUnpinFromStrip={(id) => onUnpinFromStrip?.(id)}
      />

      {/* Transcript */}
      <div
        ref={transcriptRef}
        className="flex-1 overflow-y-auto px-3 py-3 space-y-3"
        aria-live="polite"
      >
        {/* If no poster is referred, chat is unavailable */}
        {!hasPosterRef ? (
          <div className="space-y-3">
            <div className="rounded-[12px] border border-[var(--cleo-hairline)] bg-[var(--cleo-surface-soft)] p-4 text-center space-y-3 shadow-xs">
              <div className="w-10 h-10 mx-auto rounded-full bg-[var(--cleo-hairline-soft)] border border-[var(--cleo-hairline)] flex items-center justify-center text-[var(--cleo-ink)]">
                <ImagePlus className="w-5 h-5 text-black/60" />
              </div>
              <div className="space-y-1">
                <h4 className="text-[12px] font-semibold text-[var(--cleo-ink)]">
                  Poster Reference Required
                </h4>
                <p className="text-[11px] text-black/60 leading-relaxed">
                  Chat is only available after referring a poster. Select or pin a poster reference above to collaborate with the multi-agent team.
                </p>
              </div>

              {posters && posters.length > 0 ? (
                <div className="pt-2 text-left border-t border-[var(--cleo-hairline)]">
                  <span className="text-[9px] font-mono uppercase tracking-[0.5px] text-black/45 block mb-2 font-medium">
                    Select a poster to refer:
                  </span>
                  <div className="flex flex-col gap-1.5 max-h-[190px] overflow-y-auto pr-0.5">
                    {posters.map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => {
                          if (onPinToStrip) {
                            onPinToStrip(p.id);
                          } else {
                            onSelectPoster?.(p.id);
                          }
                        }}
                        className="flex items-center gap-2 p-1.5 rounded-[8px] border border-[var(--cleo-hairline)] bg-white hover:border-[var(--cleo-primary)] hover:bg-[var(--cleo-canvas)] transition-all cursor-pointer text-left group"
                      >
                        <img
                          src={p.url}
                          alt={p.name}
                          className="w-8 h-8 rounded-[4px] object-cover shrink-0 border border-black/5"
                        />
                        <div className="min-w-0 flex-1">
                          <p className="text-[11px] font-medium text-[var(--cleo-ink)] truncate group-hover:text-[var(--cleo-primary)]">
                            {p.name}
                          </p>
                          <span className="text-[9px] font-mono text-black/45">{p.ratio}</span>
                        </div>
                        <span className="text-[10px] font-medium text-[var(--cleo-primary)] opacity-0 group-hover:opacity-100 transition-opacity shrink-0 mr-1">
                          Refer &rarr;
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <p className="text-[10px] text-black/50 italic bg-[var(--cleo-hairline-soft)]/50 rounded-[6px] py-1.5 px-2">
                  No posters generated yet. Generate an ad poster on the canvas first.
                </p>
              )}
            </div>
          </div>
        ) : (
          /* When a poster is referred and no messages yet, show active reference card */
          messages.length === 0 && !notice && (
            <div className="rounded-[12px] border border-[var(--cleo-primary)]/25 bg-[var(--cleo-block-lilac)]/20 p-3 space-y-2.5">
              <div className="flex items-center gap-2.5">
                {refPoster?.url && (
                  <img
                    src={refPoster.url}
                    alt={refPoster.name}
                    className="w-10 h-10 rounded-[6px] object-cover border border-[var(--cleo-primary)]/20 shrink-0"
                  />
                )}
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5">
                    <span className="text-[9px] font-mono uppercase tracking-[0.6px] px-1.5 py-0.5 rounded-[4px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] font-medium">
                      Active Reference
                    </span>
                    <span className="text-[9px] font-mono text-black/55">{refPoster?.ratio}</span>
                  </div>
                  <h4 className="text-[12px] font-semibold text-[var(--cleo-ink)] truncate mt-0.5">
                    {refPoster?.name || "Referred Poster"}
                  </h4>
                </div>
              </div>
              <p className="text-[11px] text-[var(--cleo-ink)]/80 leading-relaxed">
                Chat is ready for this poster. Tell the agents what adjustments to make—refine copy, tweak typography, alter colors, or test layout variations.
              </p>
              <div className="flex flex-wrap gap-1.5 pt-0.5">
                {[
                  "Make headline punchier",
                  "Increase visual contrast",
                  "Refine copy tone",
                  "Re-imagine background",
                ].map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    onClick={() => void handleSend(suggestion)}
                    className="px-2.5 py-1 rounded-[50px] border border-[var(--cleo-hairline)] bg-white/80 hover:bg-white text-[10px] text-black/70 hover:text-[var(--cleo-ink)] hover:border-[var(--cleo-primary)] transition-all cursor-pointer shadow-xs"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          )
        )}

        {notice && (
          <div
            role="alert"
            className="rounded-[10px] border border-[var(--cleo-block-coral)] bg-[var(--cleo-block-coral)]/30 p-2.5 space-y-2"
          >
            <p className="text-[11px] text-[var(--cleo-ink)]">{notice}</p>
            {!hasUsableImage(ingestData) && (
              <div className="flex gap-1.5">
                <button
                  type="button"
                  onClick={() => composerActionsRef.current?.openFilePicker()}
                  className="px-2 py-1 rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] text-[10px] font-medium hover:bg-[#1a1a1a] transition-colors cursor-pointer"
                >
                  Attach photos
                </button>
                <button
                  type="button"
                  onClick={() => composerActionsRef.current?.openUrlInput()}
                  className="px-2 py-1 rounded-[50px] border border-[var(--cleo-hairline)] text-[10px] text-black/60 hover:text-[var(--cleo-ink)] transition-colors cursor-pointer"
                >
                  Paste URL
                </button>
              </div>
            )}
          </div>
        )}

        {messages.map((msg) => {
          if (msg.role === "user") {
            return (
              <div key={msg.id} className="flex justify-end">
                <div className="max-w-[85%] rounded-[12px] rounded-br-[4px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] px-3 py-2">
                  <p className="text-[11px] leading-relaxed whitespace-pre-wrap">
                    {msg.content}
                  </p>
                </div>
              </div>
            );
          }

          if (msg.role === "system") {
            return (
              <div
                key={msg.id}
                className="rounded-[10px] border border-[var(--cleo-hairline)] bg-[var(--cleo-surface-soft)] p-2.5"
              >
                <p className="text-[11px] text-black/60">{msg.content}</p>
              </div>
            );
          }

          // assistant bubble — §7.1 timeline + §3.2 step 5 render card.
          // Phase is per-bubble so an older completed run does not re-open
          // when a later turn starts.
          const msgPhase: RunPhase =
            msg.status === "complete"
              ? "complete"
              : msg.status === "error"
                ? "error"
                : "streaming";

          // Plan-first chat — derive the plan card + bot bubbles from the
          // ordered events; the latest plan.updated wins (propose AND amend).
          const planEvents =
            (msg.events as PlanUpdatedEvent[] | undefined)?.filter(
              (e) => e && (e as PlanUpdatedEvent).type === "plan.updated"
            ) ?? [];
          const planCard =
            planEvents.length > 0
              ? planEvents[planEvents.length - 1]
              : null;
          const bubbles =
            (msg.events as AgentMessageEvent[] | undefined)?.filter(
              (e) => e && (e as AgentMessageEvent).type === "agent.message"
            ) ?? [];
          const durations = agentDurationsMs(msg.events);

          return (
            <div
              key={msg.id}
              className="rounded-[12px] rounded-bl-[4px] border border-[var(--cleo-hairline)] bg-[var(--cleo-surface-soft)] px-3 py-2.5 space-y-2"
            >
              {bubbles.map((b, i) => (
                <BotBubble
                  key={`${b.seq}-${i}`}
                  agent={b.agent}
                  displayName={b.display_name}
                  text={b.text}
                  recipient={b.recipient}
                  durationMs={b.agent === "planner" ? undefined : durations[`${b.agent}:1`]}
                />
              ))}


              {planCard && (
                <PlanCard
                  plan={planCard.plan}
                  awaits={planCard.awaits}
                  streaming={msg.status === "streaming"}
                  onApprove={() => void handleSend("approved, go ahead")}
                  onRequestChanges={() => {
                    composerActionsRef.current?.focusTextarea();
                  }}
                />
              )}

              {msg.events && msg.events.length > 0 && msg.render && (
                <StepTimeline
                  events={msg.events}
                  phase={msgPhase}
                  llmMode={runMeta?.llm_mode ?? null}
                  runSummary={{
                    is_approved: msg.render.is_approved,
                    overall_score: msg.render.overall_quality_score,
                    iteration_count: msg.render.iteration_count,
                  }}
                />
              )}

              {msg.render && Object.keys(msg.render.rendered_image_urls || {}).length > 0 && (
                <RenderCard
                  render={msg.render}
                  activeAspect={activeAspect}
                  activeVariant={activeVariant}
                  onOpenRatio={(ratio) => onSelectAspect(ratio)}
                />
              )}


              {msg.error && (
                <div className="mt-2 space-y-1.5">
                  <p className="text-[11px] text-[var(--studio-danger)]">
                    {msg.error.message}
                  </p>
                  {msg.error.retryable && (
                    <button
                      type="button"
                      onClick={handleRetry}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] text-[10px] font-medium hover:bg-[#1a1a1a] transition-colors cursor-pointer"
                    >
                      <RotateCcw className="w-3 h-3" />
                      Retry
                    </button>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* §3.4 composer */}
      <Composer
        streaming={streaming}
        offline={!apiOnline}
        posterReferred={hasPosterRef}
        placeholder={
          hasPosterRef && refPoster
            ? `Refining "${refPoster.name}" (${refPoster.ratio}) — describe changes...`
            : undefined
        }
        onSend={handleSend}
        onAttachFiles={handleAttachFiles}
        onImportUrl={handleImportUrl}
        onStop={handleStop}
        attention={Boolean(notice)}
        actionsRef={composerActionsRef}
      />
    </aside>
  );
};
