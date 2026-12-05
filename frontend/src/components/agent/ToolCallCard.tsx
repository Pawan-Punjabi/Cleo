import {
  CheckCircle2,
  Compass,
  Crop,
  Image as ImageIcon,
  ListChecks,
  LoaderCircle,
  PenTool,
  Search,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { BearAvatar } from "./BearAvatar";
import { BEARS, bearForTool } from "./bearUtils";
import type { ToolCall } from "./agentTypes";

function ToolIcon({ name }: { name: string }) {
  const cls = "w-3.5 h-3.5 shrink-0";
  switch (name) {
    case "plan_campaign":
      return <ListChecks className={cls} />;
    case "run_market_intelligence":
      return <Compass className={cls} />;
    case "run_art_director":
      return <PenTool className={cls} />;
    case "render_posters":
      return <ImageIcon className={cls} />;
    case "audit_posters":
      return <ShieldCheck className={cls} />;
    case "edit_artifact":
      return <Crop className={cls} />;
    case "list_artifacts":
      return <Search className={cls} />;
    default:
      return <Compass className={cls} />;
  }
}

function ArgsLine({ args }: { args: Record<string, unknown> }) {
  const entries = Object.entries(args).filter(([, v]) => v !== "" && v != null);
  if (entries.length === 0) return null;
  const text = entries
    .map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`)
    .join(" · ");
  return (
    <p className="text-[10px] font-mono text-black/45 truncate" title={text}>
      {text}
    </p>
  );
}

export function ToolCallCard({ call }: { call: ToolCall }) {
  const running = call.status === "running";
  const failed = call.status === "failed";
  const color = bearForTool(call.name);
  const bear = BEARS[color];
  const statusClass = failed
    ? "border-[var(--cleo-block-coral)]/70 bg-[var(--cleo-block-coral)]/15"
    : bear.tint;

  return (
    <div className={`rounded-[10px] border ${statusClass} px-2.5 py-2 space-y-1`}>
      <div className="flex items-center gap-1.5 min-w-0">
        <BearAvatar color={color} size={22} />
        <span className="text-[var(--cleo-primary)]">
          <ToolIcon name={call.name} />
        </span>
        <p className="text-[11px] font-medium text-[var(--cleo-ink)] truncate flex-1">
          {call.title || call.name}
        </p>
        {running ? (
          <LoaderCircle className="w-3.5 h-3.5 animate-spin text-[var(--cleo-primary)] shrink-0" />
        ) : failed ? (
          <XCircle className="w-3.5 h-3.5 text-[var(--studio-danger)] shrink-0" />
        ) : (
          <CheckCircle2 className="w-3.5 h-3.5 text-[#1ea64a] shrink-0" />
        )}
      </div>

      <ArgsLine args={call.args} />

      {call.summary && (
        <p className="text-[10.5px] text-black/65 leading-relaxed">{call.summary}</p>
      )}
      {failed && call.error && (
        <p className="text-[10.5px] text-[var(--studio-danger)] leading-relaxed">{call.error}</p>
      )}

      <div className="flex items-center gap-2 text-[9px] font-mono text-black/40">
        <span>step {call.step}</span>
        {typeof call.duration_ms === "number" && call.duration_ms > 0 && (
          <span>{(call.duration_ms / 1000).toFixed(1)}s</span>
        )}
        {call.artifacts && call.artifacts.length > 0 && (
          <span>{call.artifacts.length} poster(s)</span>
        )}
        {failed && call.retryable === false && <span>not retryable</span>}
      </div>
    </div>
  );
}
