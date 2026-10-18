import React, { useEffect, useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  CheckCircle2,
  LoaderCircle,
  Wrench,
  Terminal,
} from "lucide-react";
import {
  deriveStepRows,
  type ChatStreamEvent,
  type StepRow,
} from "./chatTypes";

export type RunPhase = "streaming" | "complete" | "error";

interface StepTimelineProps {
  events: ChatStreamEvent[];
  phase: RunPhase;
  llmMode: "live" | "fallback" | null;
  runSummary: {
    is_approved: boolean;
    overall_score: number;
    iteration_count: number;
  } | null;
}

/** Render a §5.4 summary value compactly (objects -> JSON, scalars as-is). */
function SummaryValue({ value }: { value: unknown }): string {
  if (value == null) return "—";
  if (typeof value === "object") {
    try {
      return JSON.stringify(value);
    } catch {
      return String(value);
    }
  }
  return String(value);
}

const RowDetail: React.FC<{ row: StepRow }> = ({ row }) => {
  // FE-04 — a repair must not hide the critic's §5.4 summary: render both the
  // repair chip/applied list and the summary block instead of returning early.
  const summary = row.summary ?? {};
  const hasSummary = Object.keys(summary).length > 0;
  if (!row.repair && !hasSummary) return null;

  return (
    <div className="mt-1.5 space-y-1">
      {row.repair && (
        <>
          <div className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[6px] bg-[var(--cleo-block-coral)]/40 border border-[var(--cleo-block-coral)] text-[10px] text-[var(--cleo-ink)]">
            <Wrench className="w-3 h-3" />
            <span>
              Score {row.repair.score.toFixed(2)} → repairing
              {row.repair.will_rebuild ? "" : " (final pass)"}
            </span>
          </div>
          {row.repair.applied.length > 0 && (
            <ul className="space-y-0.5">
              {row.repair.applied.map((a, i) => (
                <li key={i} className="text-[10px] text-black/60 font-mono">
                  · {a}
                </li>
              ))}
            </ul>
          )}
        </>
      )}

      {hasSummary &&
        Object.entries(summary).map(([k, v]) => (
          <div key={k} className="flex items-start gap-1.5">
            <span className="text-[10px] font-mono text-black/45 shrink-0 min-w-[110px]">
              {k}
            </span>
            <span className="text-[10px] text-[var(--cleo-ink)] break-all">
              <SummaryValue value={v} />
            </span>
          </div>
        ))}
    </div>
  );
};

/**
 * §7.1 step timeline — one row per agent.started/agent.completed pair, driven by
 * the §5 event vocabulary. §7.2 collapse behaviour: while running the active
 * step is expanded and completed rows auto-collapse to a summary line; on
 * completion the whole timeline collapses to one header line; on error the
 * failing step stays expanded and nothing auto-collapses.
 */
export const StepTimeline: React.FC<StepTimelineProps> = ({
  events,
  phase,
  llmMode,
  runSummary,
}) => {
  const rows = useMemo(() => deriveStepRows(events), [events]);
  const [open, setOpen] = useState(true);
  const [expandedRows, setExpandedRows] = useState<Set<string>>(new Set());

  // §7.2: on completion the whole timeline collapses to one header line.
  // On error it stays open (the active/failing row remains expanded).
  useEffect(() => {
    if (phase === "complete") setOpen(false);
  }, [phase]);

  const toggleRow = (key: string) =>
    setExpandedRows((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  if (rows.length === 0) return null;

  const headerLabel =
    phase === "complete" && runSummary
      ? runSummary.is_approved
        ? `Pipeline complete · ${runSummary.iteration_count} iteration${
            runSummary.iteration_count === 1 ? "" : "s"
          } · approved ${runSummary.overall_score.toFixed(2)}`
        : `Pipeline complete · ${runSummary.iteration_count} iteration${
            runSummary.iteration_count === 1 ? "" : "s"
          } · not approved`
      : "Pipeline";

  // §7.2: on completion the whole timeline collapses to one header line.
  if (phase === "complete" && !open) {
    return (
      <div>
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="flex items-center gap-1.5 text-[11px] font-medium text-[var(--cleo-ink)] hover:underline cursor-pointer"
          aria-expanded={open}
        >
          <ChevronRight className="w-3.5 h-3.5" />
          <span>{headerLabel}</span>
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-1">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-1.5 text-[11px] font-semibold text-[var(--cleo-ink)] cursor-pointer"
        aria-expanded={open}
      >
        {open ? (
          <ChevronDown className="w-3.5 h-3.5" />
        ) : (
          <ChevronRight className="w-3.5 h-3.5" />
        )}
        <span>{headerLabel}</span>
        {llmMode === "fallback" && (
          <span className="text-[9px] px-1.5 py-0.5 rounded-[6px] bg-[var(--cleo-block-cream)]/60 text-black/60 font-mono border border-[var(--cleo-hairline)]">
            Deterministic mode
          </span>
        )}
      </button>

      {open && (
        <div className="space-y-1 pl-1">
          {rows.map((row) => {
            const isActive = row.status === "active";
            const isExpanded = isActive || expandedRows.has(row.key);
            return (
              <div
                key={row.key}
                className={`rounded-[8px] border px-2 py-1.5 ${
                  isActive
                    ? "border-[var(--cleo-hairline)] bg-[var(--cleo-surface-soft)]"
                    : "border-transparent"
                }`}
              >
                <button
                  type="button"
                  onClick={() => toggleRow(row.key)}
                  className="w-full flex items-center gap-1.5 text-left cursor-pointer"
                  aria-expanded={isExpanded}
                >
                  {isActive ? (
                    <LoaderCircle className="w-3.5 h-3.5 text-[var(--cleo-primary)] animate-spin shrink-0" />
                  ) : row.repair ? (
                    <Wrench className="w-3.5 h-3.5 text-[var(--studio-warning)] shrink-0" />
                  ) : (
                    <CheckCircle2 className="w-3.5 h-3.5 text-[var(--cleo-success)] shrink-0" />
                  )}
                  <span className="text-[11px] font-medium text-[var(--cleo-ink)]">
                    {row.label}
                    {row.iteration > 1 && (
                      <span className="ml-1 text-[9px] font-mono text-black/45">
                        pass {row.iteration}
                      </span>
                    )}
                  </span>
                </button>

                {isExpanded && (
                  <div className="mt-1 pl-5">
                    {/* §7.3 token streaming: MI prose live, AD raw-JSON pulse only */}
                    {row.liveText && (
                      <p className="text-[11px] text-[var(--cleo-ink)] leading-relaxed">
                        {row.liveText}
                        {isActive && (
                          <span className="inline-block w-1.5 h-3 bg-[var(--cleo-primary)] align-middle ml-0.5 animate-pulse" />
                        )}
                      </p>
                    )}
                    {row.typing && isActive && (
                      <p className="text-[11px] text-black/45 font-mono">
                        typing…
                        <span className="animate-pulse">▌</span>
                      </p>
                    )}
                    {row.message && (
                      <p className="text-[11px] text-black/60">{row.message}</p>
                    )}
                    {row.logs && row.logs.length > 0 && (
                      <div className="mt-1 space-y-0.5">
                        {row.logs.map((log, i) => (
                          <div
                            key={i}
                            className={`flex items-start gap-1 text-[10px] font-mono ${
                              log.level === "error"
                                ? "text-[var(--studio-danger)]"
                                : log.level === "warn"
                                  ? "text-[var(--studio-warning)]"
                                  : "text-black/45"
                            }`}
                          >
                            <Terminal className="w-3 h-3 mt-px shrink-0" />
                            <span>{log.message}</span>
                          </div>
                        ))}
                      </div>
                    )}
                    <RowDetail row={row} />
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
