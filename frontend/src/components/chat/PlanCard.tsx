/**
 * Plan-first chat UI (spec plan-first-chat-router §7/§8.3, amendment v1.1).
 *
 * Contained rendering for the three additive events:
 * - PlanCard — the co-planning card: goal, steps with live status dots, and
 *   the Approve / Request-changes accelerators that send ordinary chat
 *   messages (no new request kind).
 * - BotBubble — one agent.message rendered bot-branded; carries an optional
 *   "Worked for Ns" wall-time badge derived from agent.started/completed.
 */

import React from "react";
import { CheckCircle2, Circle, CircleDashed, Loader2, XCircle } from "lucide-react";
import {
  botBrand,
  type PlanDoc,
  type PlanStep,
  type PlanStepStatus,
} from "./chatTypes";

const STEP_DOT: Record<PlanStepStatus, React.ReactNode> = {
  pending: <CircleDashed className="w-3 h-3 text-black/25" />,
  approved: <Circle className="w-3 h-3 text-[var(--cleo-accent-magenta)]" />,
  running: <Loader2 className="w-3 h-3 text-[var(--cleo-accent-magenta)] animate-spin" />,
  done: <CheckCircle2 className="w-3 h-3 text-[var(--cleo-success)]" />,
  failed: <XCircle className="w-3 h-3 text-[var(--studio-danger)]" />,
};

interface PlanCardProps {
  plan: PlanDoc;
  awaits?: string | null;
  streaming?: boolean;
  onApprove: () => void;
  onRequestChanges: () => void;
}

export const PlanCard: React.FC<PlanCardProps> = ({
  plan,
  awaits,
  streaming = false,
  onApprove,
  onRequestChanges,
}) => {
  const steps: PlanStep[] = Array.isArray(plan.steps) ? plan.steps : [];

  return (
    <div className="rounded-[12px] border border-[var(--cleo-hairline)] bg-white p-2.5 space-y-2">
      {/* header */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 min-w-0">
          <span className="text-[11px] font-semibold text-[var(--cleo-ink)] truncate">
            Campaign Plan
            {plan.version ? ` · v${plan.version}` : ""}
          </span>
          {awaits === "approval" && (
            <span className="shrink-0 px-1.5 py-0.5 rounded-[50px] bg-[var(--cleo-block-cream)] text-[9px] font-medium text-[var(--cleo-ink)]">
              Awaiting approval
            </span>
          )}
        </div>
      </div>

      {/* goal / offer line */}
      {(plan.offer || plan.goal || plan.product) && (
        <p className="text-[10px] text-black/50 leading-relaxed line-clamp-2">
          {[plan.product, plan.offer || plan.goal].filter(Boolean).join(" — ")}
        </p>
      )}

      {/* steps */}
      <div className="space-y-1">
        {steps.map((step) => {
          const bot = botBrand(step.agent);
          return (
            <div
              key={step.id}
              className="flex items-start gap-1.5 rounded-[8px] px-1.5 py-1"
              style={{ backgroundColor: bot.block }}
            >
              <span className="mt-0.5 shrink-0">{STEP_DOT[step.status] ?? STEP_DOT.pending}</span>
              <div className="min-w-0">
                <p
                  className={`text-[10px] font-semibold leading-tight ${bot.ink_on_block === "white" ? "text-white" : "text-[var(--cleo-ink)]"}`}
                >
                  {step.id} · {bot.name}
                </p>
                <p
                  className={`text-[10px] leading-snug opacity-70 ${bot.ink_on_block === "white" ? "text-white" : "text-[var(--cleo-ink)]"}`}
                >
                  {step.instruction}
                </p>
              </div>
            </div>
          );
        })}
      </div>

      {/* accelerators — ordinary chat messages, no new request kind */}
      {awaits === "approval" && (
        <div className="flex gap-1.5 pt-0.5">
          <button
            type="button"
            disabled={streaming}
            onClick={onApprove}
            className="px-2.5 py-1 rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] text-[10px] font-medium hover:bg-[#1a1a1a] transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
          >
            Approve all steps
          </button>
          <button
            type="button"
            disabled={streaming}
            onClick={onRequestChanges}
            className="px-2.5 py-1 rounded-[50px] border border-[var(--cleo-hairline)] text-[10px] text-black/60 hover:text-[var(--cleo-ink)] hover:border-[var(--cleo-primary)] transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
          >
            Request changes
          </button>
        </div>
      )}
    </div>
  );
};

interface BotBubbleProps {
  agent: string;
  displayName: string;
  text: string;
  durationMs?: number;
  recipient?: string;
}

function formatRecipient(rec: string): string {
  const map: Record<string, string> = {
    user: "you",
    all: "everyone",
    market_intel: "MarketIntel",
    market_intelligence: "MarketIntel",
    art_director: "ArtDirector",
    canvas_builder: "CanvasBuilder",
    compliance_critic: "Critic",
    planner: "Planner",
  };
  return map[rec] || rec;
}

function renderMentionedText(text: string, white: boolean): React.ReactNode {
  const parts = text.split(/(@[a-zA-Z0-9_]+)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("@")) {
      return (
        <span
          key={idx}
          className={`inline-block px-1 py-0.5 mx-0.5 rounded font-semibold text-[10px] tracking-normal ${
            white
              ? "bg-white/25 text-white"
              : "bg-black/10 text-[var(--cleo-ink)]"
          }`}
        >
          {part}
        </span>
      );
    }
    return part;
  });
}

export const BotBubble: React.FC<BotBubbleProps> = ({
  agent,
  displayName,
  text,
  durationMs,
  recipient,
}) => {
  const bot = botBrand(agent);
  const white = bot.ink_on_block === "white";
  return (
    <div
      className="rounded-[12px] rounded-bl-[4px] px-3 py-2 space-y-0.5"
      style={{ backgroundColor: bot.block }}
    >
      <div className="flex items-center justify-between gap-1.5">
        <p
          className={`flex items-center gap-1.5 text-[9px] font-semibold uppercase tracking-wide ${
            white ? "text-white/70" : "text-black/45"
          }`}
        >
          <span>{displayName || bot.name}</span>
          {recipient && (
            <span
              className={`inline-flex items-center gap-0.5 font-medium normal-case tracking-normal px-1.5 py-0.2 rounded-full text-[8.5px] ${
                white ? "bg-white/20 text-white" : "bg-black/10 text-black/60"
              }`}
            >
              ➔ @{formatRecipient(recipient)}
            </span>
          )}
          {durationMs !== undefined && (
            <span
              className={`font-normal normal-case tracking-normal ${
                white ? "text-white/50" : "text-black/35"
              }`}
            >
              · worked for {(durationMs / 1000).toFixed(durationMs < 9500 ? 1 : 0)}s
            </span>
          )}
        </p>
      </div>
      <p
        className={`text-[11px] leading-relaxed whitespace-pre-wrap ${
          white ? "text-white" : "text-[var(--cleo-ink)]"
        }`}
      >
        {renderMentionedText(text, white)}
      </p>
    </div>
  );
};

