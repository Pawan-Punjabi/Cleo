/**
 * Renderer for the generative UI card kit.
 *
 * One shell (bear avatar per agent, tinted border, title, action pills) and a
 * body per component type. Cards are model-composed but schema-validated, so
 * every body can assume well-formed data.
 */

import { useState, type ReactNode } from "react";
import {
  CheckCircle2,
  Circle,
  ExternalLink,
  ImageOff,
  Loader2,
  XCircle,
} from "lucide-react";
import { BearAvatar } from "../BearAvatar";
import { bearForAgent } from "../bearUtils";
import type { CardAction, UiCard } from "./uiCardTypes";

const AGENT_LABELS: Record<string, string> = {
  market_intelligence: "Market Research",
  art_director: "Art Director",
  canvas_builder: "Canvas Builder",
  compliance: "Compliance",
  agent: "Studio Agent",
};

function agentLabel(agent: string): string {
  return AGENT_LABELS[(agent || "").toLowerCase()] ||
    agent.replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()) ||
    "Studio Agent";
}

function CardImage({
  src,
  alt,
  className = "",
}: {
  src: string;
  alt: string;
  className?: string;
}) {
  const [failed, setFailed] = useState(false);
  if (failed) {
    return (
      <div
        className={`flex flex-col items-center justify-center gap-1 bg-black/[0.04] text-black/35 ${className}`}
      >
        <ImageOff className="w-4 h-4" />
        <span className="text-[8px] font-mono">unavailable</span>
      </div>
    );
  }
  return (
    <img
      src={src}
      alt={alt}
      loading="lazy"
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
      className={className}
      draggable={false}
    />
  );
}

/* ------------------------------------------------------------------ */
/* bodies                                                              */
/* ------------------------------------------------------------------ */

function TextBody({ text }: { text: string }) {
  return (
    <p className="text-[11px] leading-relaxed whitespace-pre-wrap text-[var(--cleo-ink)]">
      {text}
    </p>
  );
}

function GalleryBody({ images, note }: { images: GalleryImage[]; note?: string }) {
  return (
    <div className="space-y-1.5">
      <div className="flex gap-2 overflow-x-auto pb-1 -mx-1 px-1">
        {images.map((img, i) => (
          <figure key={`${img.url}-${i}`} className="shrink-0 w-[92px]">
            <a
              href={img.source_url || img.url}
              target="_blank"
              rel="noreferrer"
              className="block rounded-[10px] overflow-hidden border border-[var(--cleo-hairline)] bg-white"
            >
              <CardImage
                src={img.url}
                alt={img.caption || `Reference ${i + 1}`}
                className="w-[92px] h-[120px] object-cover block"
              />
            </a>
            {img.caption && (
              <figcaption className="mt-0.5 text-[8.5px] leading-tight text-black/55 line-clamp-2">
                {img.caption}
              </figcaption>
            )}
          </figure>
        ))}
      </div>
      {note && <p className="text-[9.5px] italic text-black/50">{note}</p>}
    </div>
  );
}

function PosterBody({
  url,
  ratio,
  name,
  caption,
}: {
  url: string;
  ratio?: string;
  name?: string;
  caption?: string;
}) {
  return (
    <figure className="space-y-1.5">
      <div className="rounded-[12px] overflow-hidden border border-[var(--cleo-hairline)] bg-white inline-block">
        <CardImage
          src={url}
          alt={name || "Poster"}
          className="max-h-[190px] max-w-full object-contain block"
        />
      </div>
      <figcaption className="text-[9.5px] text-black/55">
        {name && <span className="font-medium text-[var(--cleo-ink)]">{name}</span>}
        {name && ratio && " · "}
        {ratio}
        {caption && <span className="block italic mt-0.5">{caption}</span>}
      </figcaption>
    </figure>
  );
}

function StatRowBody({ stats }: { stats: { label: string; value: string; hint?: string }[] }) {
  return (
    <div className="grid grid-cols-3 gap-1.5">
      {stats.map((stat, i) => (
        <div
          key={`${stat.label}-${i}`}
          className="rounded-[10px] bg-white/70 border border-[var(--cleo-hairline)] px-2 py-1.5 text-center"
          title={stat.hint}
        >
          <p className="text-[13px] font-bold leading-tight text-[var(--cleo-ink)] truncate">
            {stat.value}
          </p>
          <p className="text-[8.5px] font-mono uppercase tracking-[0.4px] text-black/45 truncate">
            {stat.label}
          </p>
        </div>
      ))}
    </div>
  );
}

const PROGRESS_ICON: Record<string, ReactNode> = {
  pending: <Circle className="w-3 h-3 text-black/30" />,
  running: <Loader2 className="w-3 h-3 text-[var(--cleo-primary)] animate-spin" />,
  done: <CheckCircle2 className="w-3 h-3 text-[#1ea64a]" />,
  failed: <XCircle className="w-3 h-3 text-[var(--studio-danger)]" />,
};

function ProgressListBody({
  items,
}: {
  items: { label: string; status: string; hint?: string }[];
}) {
  return (
    <ul className="space-y-1">
      {items.map((item, i) => (
        <li key={`${item.label}-${i}`} className="flex items-center gap-1.5" title={item.hint}>
          {PROGRESS_ICON[item.status] || PROGRESS_ICON.pending}
          <span
            className={`text-[10.5px] ${
              item.status === "done"
                ? "text-black/60"
                : item.status === "failed"
                  ? "text-[var(--studio-danger)]"
                  : "text-[var(--cleo-ink)]"
            }`}
          >
            {item.label}
          </span>
        </li>
      ))}
    </ul>
  );
}

function PaletteBody({
  swatches,
  note,
  onSwatchClick,
}: {
  swatches: { hex: string; label?: string }[];
  note?: string;
  onSwatchClick?: (hex: string) => void;
}) {
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap gap-1.5">
        {swatches.map((swatch) => (
          <button
            key={swatch.hex}
            type="button"
            onClick={() => onSwatchClick?.(swatch.hex)}
            title={swatch.label ? `${swatch.label} (${swatch.hex})` : swatch.hex}
            className="w-8 h-8 rounded-[9px] border border-black/15 shadow-inner transition-transform hover:scale-110 cursor-pointer"
            style={{ backgroundColor: swatch.hex }}
          />
        ))}
      </div>
      {(note || onSwatchClick) && (
        <p className="text-[9px] text-black/45">
          {note}
          {note && onSwatchClick ? " · " : ""}
          {onSwatchClick ? "click a swatch to apply it" : ""}
        </p>
      )}
    </div>
  );
}

function TableBody({ columns, rows }: { columns: string[]; rows: string[][] }) {
  return (
    <div className="overflow-x-auto rounded-[10px] border border-[var(--cleo-hairline)] bg-white/70">
      <table className="w-full text-[9.5px]">
        <thead>
          <tr className="border-b border-[var(--cleo-hairline)]">
            {columns.map((col, i) => (
              <th
                key={`${col}-${i}`}
                className="px-2 py-1.5 text-left font-semibold text-black/60 whitespace-nowrap"
              >
                {col}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, ri) => (
            <tr key={ri} className={ri % 2 ? "bg-black/[0.025]" : ""}>
              {row.map((cell, ci) => (
                <td
                  key={ci}
                  className="px-2 py-1.5 align-top text-[var(--cleo-ink)] whitespace-pre-wrap"
                >
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ScoreChecklistBody({
  score,
  verdict,
  checks,
}: {
  score?: number;
  verdict?: string;
  checks: { label: string; pass: boolean; detail?: string }[];
}) {
  return (
    <div className="space-y-2">
      {(score !== undefined || verdict) && (
        <div className="flex items-center gap-2.5">
          {score !== undefined && (
            <div
              className={`w-11 h-11 rounded-full border-2 flex items-center justify-center shrink-0 ${
                score >= 70
                  ? "border-[#1ea64a]/50 text-[#1ea64a]"
                  : score >= 40
                    ? "border-[#e8a13c]/50 text-[#b45309]"
                    : "border-[var(--studio-danger)]/50 text-[var(--studio-danger)]"
              }`}
            >
              <span className="text-[13px] font-bold">{Math.round(score)}</span>
            </div>
          )}
          {verdict && <p className="text-[10.5px] leading-snug text-[var(--cleo-ink)]">{verdict}</p>}
        </div>
      )}
      <ul className="space-y-0.5">
        {checks.map((check, i) => (
          <li key={`${check.label}-${i}`} className="flex items-start gap-1.5" title={check.detail}>
            {check.pass ? (
              <CheckCircle2 className="w-3 h-3 mt-0.5 text-[#1ea64a] shrink-0" />
            ) : (
              <XCircle className="w-3 h-3 mt-0.5 text-[var(--studio-danger)] shrink-0" />
            )}
            <span className="text-[10.5px] text-[var(--cleo-ink)]">
              {check.label}
              {check.detail && <span className="text-black/45"> — {check.detail}</span>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function PersonaBody({
  name,
  subtitle,
  traits,
  quote,
}: {
  name: string;
  subtitle?: string;
  traits?: string[];
  quote?: string;
}) {
  return (
    <div className="space-y-1.5">
      <div>
        <p className="text-[12px] font-bold text-[var(--cleo-ink)]">{name}</p>
        {subtitle && <p className="text-[9.5px] text-black/55">{subtitle}</p>}
      </div>
      {traits && traits.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {traits.map((trait, i) => (
            <span
              key={`${trait}-${i}`}
              className="px-1.5 py-0.5 rounded-[50px] bg-white/80 border border-[var(--cleo-hairline)] text-[9px] text-black/65"
            >
              {trait}
            </span>
          ))}
        </div>
      )}
      {quote && (
        <p className="text-[10px] italic text-black/60 border-l-2 border-black/10 pl-2">
          “{quote}”
        </p>
      )}
    </div>
  );
}

function NoticeBody({ level, text }: { level: string; text: string }) {
  return (
    <p
      className={`text-[10.5px] leading-relaxed ${
        level === "error"
          ? "text-[var(--studio-danger)]"
          : level === "warn"
            ? "text-[#b45309]"
            : "text-black/60"
      }`}
    >
      {text}
    </p>
  );
}

/* ------------------------------------------------------------------ */
/* shell                                                               */
/* ------------------------------------------------------------------ */

export function UiCardView({
  card,
  onAction,
}: {
  card: UiCard;
  onAction?: (card: UiCard, action: CardAction) => void;
}) {
  const color = bearForAgent(card.agent);
  const actions = card.actions || [];

  const body = (() => {
    switch (card.type) {
      case "text":
        return <TextBody text={String(card.data.text || "")} />;
      case "image_gallery":
        return <GalleryBody images={card.data.images || []} note={card.data.note} />;
      case "poster_card":
        return (
          <PosterBody
            url={String(card.data.url || "")}
            ratio={card.data.ratio}
            name={card.data.name}
            caption={card.data.caption}
          />
        );
      case "stat_row":
        return <StatRowBody stats={card.data.stats || []} />;
      case "progress_list":
        return <ProgressListBody items={card.data.items || []} />;
      case "palette":
        return (
          <PaletteBody
            swatches={card.data.swatches || []}
            note={card.data.note}
            onSwatchClick={
              actions.some((a) => a.type === "apply_palette")
                ? (hex) =>
                    onAction?.(card, {
                      type: "apply_palette",
                      label: `Apply ${hex}`,
                      payload: { hex: [hex] },
                    })
                : undefined
            }
          />
        );
      case "table":
        return <TableBody columns={card.data.columns || []} rows={card.data.rows || []} />;
      case "score_checklist":
        return (
          <ScoreChecklistBody
            score={card.data.score}
            verdict={card.data.verdict}
            checks={card.data.checks || []}
          />
        );
      case "persona":
        return (
          <PersonaBody
            name={String(card.data.name || "")}
            subtitle={card.data.subtitle}
            traits={card.data.traits}
            quote={card.data.quote}
          />
        );
      case "notice":
        return (
          <NoticeBody level={String(card.data.level || "info")} text={String(card.data.text || "")} />
        );
      default:
        return null;
    }
  })();

  if (card.type === "notice") {
    const level = card.data.level;
    return (
      <div
        className={`rounded-[10px] px-2.5 py-2 border ${
          level === "error"
            ? "border-[var(--studio-danger)]/30 bg-[var(--studio-danger)]/10"
            : level === "warn"
              ? "border-[#e8a13c]/40 bg-[#e8a13c]/10"
              : "border-[var(--cleo-hairline)] bg-[var(--cleo-hairline-soft)]/60"
        } ${card.status === "streaming" ? "animate-pulse" : ""}`}
      >
        {body}
      </div>
    );
  }

  return (
    <div
      className={`rounded-[14px] border bg-white/80 shadow-[0_2px_10px_rgba(0,30,80,0.05)] ${
        color === "pink"
          ? "border-[#ffd3df]"
          : color === "yellow"
            ? "border-[#ffe3a3]"
            : color === "green"
              ? "border-[#c9ebd2]"
              : "border-[#c9d4ff]"
      } ${card.status === "streaming" ? "animate-pulse" : ""}`}
    >
      <div className="px-2.5 pt-2 pb-1 flex items-center gap-1.5">
        <BearAvatar color={color} size={18} />
        {card.title ? (
          <p className="text-[10.5px] font-semibold text-[var(--cleo-ink)] truncate">{card.title}</p>
        ) : (
          <p className="text-[10.5px] font-semibold text-[var(--cleo-ink)]">
            {agentLabel(card.agent)}
          </p>
        )}
        <span className="ml-auto text-[8px] font-mono uppercase tracking-[0.5px] text-black/35 shrink-0">
          {agentLabel(card.agent)}
        </span>
      </div>
      <div className="px-2.5 pb-2">{body}</div>
      {actions.length > 0 && (
        <div className="px-2.5 pb-2 flex flex-wrap gap-1.5">
          {actions.map((action, i) => (
            <button
              key={`${action.type}-${i}`}
              type="button"
              onClick={() => onAction?.(card, action)}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-[50px] border border-[var(--cleo-primary)]/40 bg-[var(--cleo-block-lilac)]/30 text-[9.5px] font-medium text-[var(--cleo-ink)] hover:bg-[var(--cleo-block-lilac)]/60 transition-colors cursor-pointer"
            >
              {action.type === "open_url" && <ExternalLink className="w-2.5 h-2.5" />}
              {action.label ||
                action.type.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
