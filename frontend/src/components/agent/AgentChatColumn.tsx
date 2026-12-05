import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Play, RotateCcw, X } from "lucide-react";
import { ArtifactCard } from "./ArtifactCard";
import { BearAvatar } from "./BearAvatar";
import { Composer } from "./Composer";
import { PlanCard } from "./PlanCard";
import { ReasoningTrace } from "./ReasoningTrace";
import { ToolCallCard } from "./ToolCallCard";
import { UiCardView } from "./cards/UiCardView";
import type { CardAction, UiCard } from "./cards/uiCardTypes";
import {
  agentErrorMessage,
  newSessionId,
  openAgentStream,
  type AgentEvent,
  type AgentRequestBody,
  type AgentStreamHandle,
} from "./agentStream";
import { resolveImagePaths, type IngestData } from "../../types/studio";
import type {
  AgentPhase,
  AgentPlan,
  AgentRunMeta,
  Artifact,
  ChatItem,
  PosterEntry,
  ToolCall,
} from "./agentTypes";

interface AgentChatColumnProps {
  ingestData: IngestData | null;
  brandId: string;
  activeAspect: string;
  onSelectAspect: (aspect: string) => void;
  activeVariant: string;
  apiOnline: boolean;
  onIngestComplete: (data: IngestData) => void;
  onRenderReady: (urls: Record<string, string>) => void;
  onRunComplete: (
    final: Record<string, unknown>,
    runId?: string,
    imagePrompt?: string
  ) => void;
  imageModel?: string;
  stagingArchetype?: string;
  posters?: PosterEntry[];
  referencePosterId?: string | null;
  onSelectPoster?: (id: string) => void;
  stripPosters?: PosterEntry[];
  onPinToStrip?: (id: string) => void;
  onUnpinFromStrip?: (id: string) => void;
}

const newId = () =>
  crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;

function hasUsableImage(ingestData: IngestData | null): boolean {
  const nonEmpty = (v?: string[]) => Array.isArray(v) && v.length > 0;
  return Boolean(
    ingestData?.clean_image_url ||
      nonEmpty(ingestData?.clean_image_urls) ||
      nonEmpty(ingestData?.raw_image_paths) ||
      ingestData?.raw_image_path ||
      nonEmpty(ingestData?.raw_image_urls) ||
      nonEmpty(ingestData?.clean_image_paths)
  );
}

export function AgentChatColumn({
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
  stripPosters,
  onPinToStrip,
  onUnpinFromStrip,
}: AgentChatColumnProps) {
  const [items, setItems] = useState<ChatItem[]>([]);
  const [phase, setPhase] = useState<AgentPhase>("idle");
  const [meta, setMeta] = useState<AgentRunMeta | null>(null);
  const [plan, setPlan] = useState<AgentPlan | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pausedTurn, setPausedTurn] = useState<string | null>(null);
  const [retryable, setRetryable] = useState(false);

  const sessionIdRef = useRef(newSessionId());
  const handleRef = useRef<AgentStreamHandle | null>(null);
  const sendingRef = useRef(false);
  const turnIdRef = useRef<string | null>(null);
  const lastTextRef = useRef("");
  const reasoningIdRef = useRef<string | null>(null);
  const urlsRef = useRef<Record<string, string>>({});
  const composerActionsRef = useRef<{ openFilePicker: () => void } | null>(null);
  const transcriptRef = useRef<HTMLDivElement>(null);

  const streaming = phase === "streaming";
  const canSend = apiOnline && (hasUsableImage(ingestData) || Boolean(referencePosterId));
  const refPoster = posters?.find((p) => p.id === referencePosterId);

  useEffect(() => {
    const el = transcriptRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [items]);

  const appendNotice = (level: "info" | "warn" | "error", text: string) =>
    setItems((prev) => [...prev, { kind: "notice", id: newId(), level, text }]);

  const patchCall = (callId: string, patch: Partial<ToolCall>) =>
    setItems((prev) =>
      prev.map((item) =>
        item.kind === "tool" && item.call.call_id === callId
          ? { ...item, call: { ...item.call, ...patch } }
          : item
      )
    );

  const addArtifact = (artifact: Artifact) => {
    if (!artifact?.id || !artifact.url) return;
    setItems((prev) => {
      const exists = prev.some(
        (item) => item.kind === "artifact" && item.artifact.id === artifact.id
      );
      if (exists) {
        return prev.map((item) =>
          item.kind === "artifact" && item.artifact.id === artifact.id
            ? { ...item, artifact: { ...item.artifact, ...artifact } }
            : item
        );
      }
      return [...prev, { kind: "artifact", id: `artifact-${artifact.id}`, artifact }];
    });
    urlsRef.current = { ...urlsRef.current, [artifact.ratio]: artifact.url };
    onRenderReady({ ...urlsRef.current });
  };

  const onEvent = (ev: AgentEvent) => {
    switch (ev.type) {
      case "run.started":
        turnIdRef.current = ev.turn_id;
        reasoningIdRef.current = null;
        setMeta({
          run_id: "",
          turn_id: ev.turn_id,
          llm_mode: ev.llm_mode,
          model: ev.model,
          ratios: ev.ratios,
          resumed: ev.resumed,
        });
        setPhase("streaming");
        setPlan(null);
        if (ev.resumed) appendNotice("info", "Resumed the saved turn from its checkpoint.");
        break;

      case "session.restored":
        setItems((prev) => {
          const next = [...prev];
          for (const call of ev.calls) {
            if (next.some((i) => i.kind === "tool" && i.call.call_id === call.call_id)) continue;
            next.push({
              kind: "tool",
              id: `call-${call.call_id || newId()}`,
              call: {
                ...call,
                title: call.title || call.name,
                status: call.status === "failed" ? "failed" : "ok",
              },
            });
          }
          for (const artifact of ev.artifacts) {
            if (next.some((i) => i.kind === "artifact" && i.artifact.id === artifact.id)) continue;
            next.push({ kind: "artifact", id: `artifact-${artifact.id}`, artifact });
          }
          return next;
        });
        break;

      case "thought": {
        if (!ev.text.trim()) break;
        const id = reasoningIdRef.current || (reasoningIdRef.current = newId());
        setItems((prev) => {
          const index = prev.findIndex((item) => item.kind === "reasoning" && item.id === id);
          if (index < 0) return [...prev, { kind: "reasoning", id, thoughts: [ev.text] }];
          const next = [...prev];
          const current = next[index];
          if (current.kind === "reasoning") {
            next[index] = { ...current, thoughts: [...current.thoughts, ev.text] };
          }
          return next;
        });
        break;
      }

      case "tool.started":
        setItems((prev) => [
          ...prev,
          {
            kind: "tool",
            id: `call-${ev.call_id || newId()}`,
            call: {
              call_id: ev.call_id,
              step: ev.step,
              name: ev.name,
              title: ev.title,
              args: ev.args,
              status: "running",
            },
          },
        ]);
        break;

      case "tool.completed":
        patchCall(ev.call_id, {
          status: "ok",
          summary: ev.summary,
          duration_ms: ev.duration_ms,
          artifacts: ev.artifacts,
        });
        for (const artifact of ev.artifacts || []) addArtifact(artifact);
        break;

      case "tool.failed":
        patchCall(ev.call_id, {
          status: "failed",
          error: ev.error,
          duration_ms: ev.duration_ms,
          retryable: ev.retryable,
        });
        break;

      case "artifact":
        addArtifact(ev.artifact);
        break;

      case "ui.card": {
        const card: UiCard = ev.card;
        if (!card?.id || !card.type) break;
        setItems((prev) => {
          const index = prev.findIndex((i) => i.kind === "card" && i.card.id === card.id);
          if (index < 0) return [...prev, { kind: "card", id: `card-${card.id}`, card }];
          const next = [...prev];
          const current = next[index];
          if (current.kind === "card") next[index] = { ...current, card };
          return next;
        });
        break;
      }

      case "assistant.message":
        setItems((prev) => [
          ...prev,
          { kind: "assistant", id: newId(), text: ev.text },
        ]);
        break;

      case "plan":
        setPlan(ev.plan);
        break;

      case "run.paused":
        sendingRef.current = false;
        setPhase("paused");
        setPausedTurn(ev.turn_id || turnIdRef.current);
        setRetryable(false);
        appendNotice("info", ev.message || "Stopped. Resume to continue from the checkpoint.");
        break;

      case "run.completed": {
        sendingRef.current = false;
        setPhase("idle");
        setPausedTurn(null);
        setPlan(null);
        const final = ev.final || {};
        for (const artifact of ev.artifacts || []) addArtifact(artifact);
        const urls = (final.rendered_image_urls as Record<string, string>) || {};
        if (Object.keys(urls).length > 0) {
          urlsRef.current = { ...urlsRef.current, ...urls };
          onRenderReady({ ...urlsRef.current });
        }
        const specs = [final.variant_a_spec, final.variant_b_spec] as
          | Array<Record<string, unknown> | undefined>
          | undefined;
        const chosen =
          specs?.find((spec) => spec && typeof spec.image_prompt === "string") || null;
        onRunComplete(
          final,
          String(final.run_id || ""),
          String((chosen?.image_prompt as string) || "")
        );
        break;
      }

      case "run.error":
        sendingRef.current = false;
        setPhase("error");
        setRetryable(ev.retryable);
        appendNotice("error", agentErrorMessage(ev.code) + ` ${ev.message}`.trim());
        break;

      case "log.line":
        if (ev.level !== "info") appendNotice(ev.level === "error" ? "error" : "warn", ev.message);
        break;
    }
  };

  const buildBody = (text: string, mode: "new" | "resume"): AgentRequestBody => {
    const history = items
      .filter((item): item is Extract<ChatItem, { kind: "user" | "assistant" }> =>
        item.kind === "user" || item.kind === "assistant"
      )
      .map((item) => ({
        role: item.kind === "user" ? "user" : "assistant",
        text: item.text,
      }));

    return {
      session_id: sessionIdRef.current,
      chat_history: history,
      message: mode === "resume" ? "" : text,
      product_name: ingestData?.product_name || "",
      palette_data: ingestData?.palette_data || {},
      product_bbox: ingestData?.product_bbox || {},
      offer_objective: ingestData?.offer_objective || "",
      product_description: ingestData?.product_description || "",
      raw_image_paths: resolveImagePaths([
        { paths: ingestData?.raw_image_paths, single: ingestData?.raw_image_path },
      ]),
      clean_image_paths: resolveImagePaths([
        { paths: ingestData?.clean_image_paths, single: ingestData?.clean_image_path },
      ]),
      active_variant: activeVariant,
      brand_id: brandId || "",
      image_model: imageModel,
      staging_archetype: stagingArchetype,
      use_ai_image: true,
      ...(refPoster
        ? {
            ratios: [refPoster.ratio],
            reference_artifact_id: refPoster.id,
            reference_ratio: refPoster.ratio,
          }
        : {}),
      ...(mode === "resume" && turnIdRef.current
        ? { resume_turn_id: turnIdRef.current }
        : {}),
    };
  };

  const startTurn = async (text: string, mode: "new" | "resume") => {
    if (sendingRef.current) return;
    if (!apiOnline) {
      setNotice("The backend is offline. Start the API and try again.");
      return;
    }
    if (!canSend) {
      setNotice(
        ingestData
          ? "That import didn’t return a usable product image — attach another photo."
          : "Add a product photo first (attach below or use the left panel)."
      );
      return;
    }

    sendingRef.current = true;
    setPhase("streaming");
    setNotice(null);
    setRetryable(false);
    setPausedTurn(null);
    reasoningIdRef.current = null;
    lastTextRef.current = mode === "resume" ? lastTextRef.current : text;

    if (mode === "new") {
      urlsRef.current = {};
      setPlan(null);
      setItems((prev) => [...prev, { kind: "user", id: newId(), text }]);
    }

    const handle = await openAgentStream(buildBody(text, mode), {
      onEvent,
      onHttpError: (err) => {
        sendingRef.current = false;
        if (err.code === "turn_running") {
          // The previous worker is still unwinding; keep the turn resumable so
          // the user can press Resume again once it has saved its checkpoint.
          setPhase("paused");
          setPausedTurn(turnIdRef.current);
          appendNotice("info", err.message);
        } else {
          setPhase("error");
          setRetryable(true);
          appendNotice("error", agentErrorMessage(err.code) || err.message);
        }
      },
      onDropped: (reason) => {
        sendingRef.current = false;
        if (reason === "user") {
          setPhase("paused");
          setPausedTurn(turnIdRef.current);
          appendNotice(
            "info",
            "Stopped. Resume to continue from the saved checkpoint, or start over."
          );
        } else {
          setPhase("error");
          setRetryable(true);
          appendNotice("error", "The stream dropped before the turn finished.");
        }
      },
    });

    if (handle) {
      handleRef.current = handle;
    } else {
      sendingRef.current = false;
    }
  };

  const handleSend = (text: string) => void startTurn(text, "new");

  const handleCardAction = async (_card: UiCard, action: CardAction) => {
    const payload = action.payload || {};
    const asString = (v: unknown) => (typeof v === "string" ? v : "");
    if (action.type === "open_url") {
      const url = asString(payload.url);
      if (url) {
        window.open(url, "_blank", "noopener,noreferrer");
        return;
      }
    }
    if (action.type === "send_message") {
      const text = asString(payload.text);
      if (text) {
        handleSend(text);
        return;
      }
    }
    // Queue the directive for the next fresh turn (backend persists it).
    try {
      const res = await fetch("/api/agent/steer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionIdRef.current, action }),
      });
      if (!res.ok) {
        appendNotice("warn", "Could not save that action — try again.");
        return;
      }
    } catch {
      appendNotice("error", "Could not reach the server. Check that the backend is running.");
      return;
    }
    if (action.type === "edit_artifact" && canSend && !sendingRef.current) {
      appendNotice("info", "Queued — re-rendering with the audit fix…");
      turnIdRef.current = null;
      void startTurn("Apply the fix from the audit card.", "new");
    } else {
      appendNotice("info", `Applied "${action.label}" — mention it or send any message to see it take effect.`);
    }
  };

  const handleStop = () => {
    const id = turnIdRef.current;
    if (id) {
      // Aborting the reader alone can leave the upstream turn running behind a
      // proxy; signal the same endpoint so the worker pauses at its next step.
      void fetch("/api/agent/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionIdRef.current,
          message: "",
          cancel_turn_id: id,
        }),
        keepalive: true,
      }).catch(() => {});
    }
    handleRef.current?.abort();
  };

  const handleResume = () => {
    if (!pausedTurn) return;
    turnIdRef.current = pausedTurn;
    void startTurn("", "resume");
  };

  const handleRetry = () => {
    const text = lastTextRef.current;
    if (!text) return;
    turnIdRef.current = null;
    setItems((prev) => [...prev, { kind: "notice", id: newId(), level: "info", text: "Retrying…" }]);
    void startTurn(text, "new");
  };

  const handleAttachFiles = async (files: File[]) => {
    const formData = new FormData();
    // /api/ingest-product requires a non-empty product_name; derive one from the
    // filename when the sidebar hasn't supplied a brief yet.
    const fallbackName = files[0]?.name.replace(/\.[^.]+$/, "") || "Untitled product";
    formData.append("product_name", ingestData?.product_name || fallbackName);
    formData.append("offer_objective", ingestData?.offer_objective || "");
    formData.append("product_description", ingestData?.product_description || "");
    files.forEach((f) => formData.append("files", f));
    formData.append("file", files[0]);
    try {
      const res = await fetch("/api/ingest-product", { method: "POST", body: formData });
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

  const modeBadge = meta
    ? meta.llm_mode === "live"
      ? "live"
      : "fallback"
    : apiOnline
      ? "ready"
      : "offline";

  return (
    <aside className="w-[400px] min-w-[340px] max-w-[440px] h-full flex flex-col border-l border-[var(--cleo-hairline)] bg-[var(--cleo-surface)]">
      {/* header */}
      <div className="px-3 py-2.5 border-b border-[var(--cleo-hairline)] flex items-center gap-2">
        <BearAvatar color="blue" size={26} />
        <div className="min-w-0 flex-1">
          <h3 className="text-[12px] font-semibold text-[var(--cleo-ink)] leading-tight">
            Studio Agent
          </h3>
          <p className="text-[9px] font-mono text-black/45 truncate">
            tools · reasoning · artifacts
          </p>
        </div>
        <span
          className={`text-[9px] font-mono px-1.5 py-0.5 rounded-[4px] uppercase tracking-[0.5px] ${
            meta?.llm_mode === "live"
              ? "bg-[#1ea64a]/15 text-[#1ea64a]"
              : modeBadge === "offline"
                ? "bg-[var(--studio-danger)]/10 text-[var(--studio-danger)]"
                : "bg-black/5 text-black/50"
          }`}
        >
          {modeBadge}
        </span>
      </div>

      {/* poster reference strip */}
      <div className="px-3 py-2 border-b border-[var(--cleo-hairline-soft)] space-y-1.5">
        <div className="flex items-center gap-1.5">
          <span className="text-[9px] font-mono uppercase tracking-[0.6px] text-black/45 flex-1">
            Reference
          </span>
          <select
            value={referencePosterId ?? ""}
            onChange={(e) => {
              if (e.target.value) onPinToStrip?.(e.target.value);
            }}
            className="max-w-[210px] text-[10px] bg-white border border-[var(--cleo-hairline)] rounded-[6px] px-1.5 py-1 text-[var(--cleo-ink)] outline-none focus:border-[var(--cleo-primary)] cursor-pointer"
          >
            <option value="">No poster selected</option>
            {(posters || []).map((poster) => (
              <option key={poster.id} value={poster.id}>
                {poster.name} ({poster.ratio})
              </option>
            ))}
          </select>
        </div>
        {stripPosters && stripPosters.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {stripPosters.map((poster) => (
              <span
                key={poster.id}
                className={`inline-flex items-center gap-1 pl-1 pr-0.5 py-0.5 rounded-[50px] border text-[10px] ${
                  poster.id === referencePosterId
                    ? "border-[var(--cleo-primary)] bg-[var(--cleo-block-lilac)]/30"
                    : "border-[var(--cleo-hairline)] bg-white"
                }`}
              >
                <img
                  src={poster.url}
                  alt={poster.name}
                  className="w-4 h-4 rounded-full object-cover"
                />
                <span className="truncate max-w-[110px] text-[var(--cleo-ink)]">
                  {poster.name}
                </span>
                <button
                  type="button"
                  onClick={() => onUnpinFromStrip?.(poster.id)}
                  className="p-0.5 rounded-full hover:bg-black/5 text-black/40 cursor-pointer"
                  title="Unpin"
                >
                  <X className="w-3 h-3" />
                </button>
              </span>
            ))}
          </div>
        )}
      </div>

      {/* transcript */}
      <div ref={transcriptRef} className="flex-1 overflow-y-auto px-3 py-3 space-y-2">
        {items.length === 0 && (
          <div className="rounded-[12px] border border-[var(--cleo-hairline)] bg-[var(--cleo-surface-soft)] p-3 space-y-2">
            <div className="flex items-center gap-1.5 text-[var(--cleo-ink)]">
              <BearAvatar color="blue" size={24} />
              <p className="text-[12px] font-semibold">Ask for a campaign</p>
            </div>
            <p className="text-[11px] text-black/60 leading-relaxed">
              The agent plans, researches the audience, directs the creative, renders
              the ratios, audits quality — and re-renders when the audit wants fixes.
              Every step is visible.
            </p>
            <div className="flex flex-wrap gap-1.5">
              {[
                "Bold launch push, 25% off, urban commuters",
                "Minimal luxury ad for a gift set",
                "Make it bolder and higher contrast",
              ].map((suggestion) => (
                <button
                  key={suggestion}
                  type="button"
                  onClick={() => handleSend(suggestion)}
                  disabled={!canSend}
                  className="px-2.5 py-1 rounded-[50px] border border-[var(--cleo-hairline)] bg-white text-[10px] text-black/70 hover:text-[var(--cleo-ink)] hover:border-[var(--cleo-primary)] transition-all cursor-pointer disabled:opacity-40"
                >
                  {suggestion}
                </button>
              ))}
            </div>
          </div>
        )}

        {plan && (
          <div className="sticky top-0 z-10 pb-0.5">
            <PlanCard plan={plan} />
          </div>
        )}

        {items.map((item) => {
          switch (item.kind) {
            case "user":
              return (
                <div key={item.id} className="flex items-end justify-end gap-1.5">
                  <div className="max-w-[calc(100%-34px)] rounded-[12px] rounded-br-[4px] border border-[#ffe4a3] bg-[#fff7e0] px-3 py-2">
                    <p className="text-[11px] leading-relaxed whitespace-pre-wrap text-[var(--cleo-ink)]">
                      {item.text}
                    </p>
                  </div>
                  <BearAvatar color="yellow" size={26} />
                </div>
              );
            case "assistant":
              return (
                <div key={item.id} className="flex items-start gap-1.5">
                  <BearAvatar color="blue" size={26} />
                  <div className="max-w-[calc(100%-34px)] rounded-[12px] rounded-bl-[4px] border border-[#dbe3ff] bg-[#f4f7ff] px-3 py-2">
                    <p className="text-[11px] leading-relaxed whitespace-pre-wrap text-[var(--cleo-ink)]">
                      {item.text}
                    </p>
                  </div>
                </div>
              );
            case "reasoning":
              return (
                <ReasoningTrace
                  key={item.id}
                  thoughts={item.thoughts}
                  live={streaming}
                />
              );
            case "tool":
              return <ToolCallCard key={item.id} call={item.call} />;
            case "artifact":
              return (
                <ArtifactCard
                  key={item.id}
                  artifact={item.artifact}
                  active={item.artifact.ratio === activeAspect}
                  onOpenRatio={onSelectAspect}
                />
              );
            case "card":
              return (
                <UiCardView
                  key={item.id}
                  card={item.card}
                  onAction={handleCardAction}
                />
              );
            case "notice":
              return (
                <div
                  key={item.id}
                  role={item.level === "error" ? "alert" : undefined}
                  className={`flex items-start gap-1.5 rounded-[8px] px-2 py-1.5 text-[10.5px] leading-relaxed ${
                    item.level === "error"
                      ? "bg-[var(--studio-danger)]/10 text-[var(--studio-danger)]"
                      : item.level === "warn"
                        ? "bg-[var(--cleo-block-coral)]/30 text-[var(--cleo-ink)]"
                        : "bg-[var(--cleo-hairline-soft)]/60 text-black/60"
                  }`}
                >
                  {item.level !== "info" && (
                    <AlertTriangle className="w-3 h-3 mt-0.5 shrink-0" />
                  )}
                  <span>{item.text}</span>
                </div>
              );
          }
        })}

        {phase === "paused" && pausedTurn && (
          <div className="rounded-[10px] border border-[var(--cleo-primary)]/30 bg-[var(--cleo-block-lilac)]/20 p-2.5 space-y-1.5">
            <p className="text-[10.5px] text-[var(--cleo-ink)]">
              Turn paused. Completed steps are saved — resume picks up where it stopped.
            </p>
            <div className="flex gap-1.5">
              <button
                type="button"
                onClick={handleResume}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] text-[10px] font-medium hover:bg-[#1a1a1a] transition-colors cursor-pointer"
              >
                <Play className="w-3 h-3" />
                Resume
              </button>
              <button
                type="button"
                onClick={handleRetry}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[50px] border border-[var(--cleo-hairline)] text-[10px] text-black/60 hover:text-[var(--cleo-ink)] transition-colors cursor-pointer"
              >
                <RotateCcw className="w-3 h-3" />
                Start over
              </button>
            </div>
          </div>
        )}

        {phase === "error" && retryable && (
          <button
            type="button"
            onClick={handleRetry}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] text-[10px] font-medium hover:bg-[#1a1a1a] transition-colors cursor-pointer"
          >
            <RotateCcw className="w-3 h-3" />
            Retry
          </button>
        )}

        {notice && (
          <div className="rounded-[10px] border border-[var(--cleo-block-coral)] bg-[var(--cleo-block-coral)]/30 p-2.5 space-y-2">
            <p className="text-[11px] text-[var(--cleo-ink)]">{notice}</p>
            {!hasUsableImage(ingestData) && (
              <button
                type="button"
                onClick={() => composerActionsRef.current?.openFilePicker()}
                className="px-2 py-1 rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] text-[10px] font-medium hover:bg-[#1a1a1a] transition-colors cursor-pointer"
              >
                Attach photos
              </button>
            )}
          </div>
        )}
      </div>

      <Composer
        streaming={streaming}
        offline={!apiOnline}
        canSend={canSend}
        referenceName={refPoster?.name ?? null}
        onSend={handleSend}
        onStop={handleStop}
        onAttachFiles={handleAttachFiles}
        actionsRef={composerActionsRef}
      />
    </aside>
  );
};
