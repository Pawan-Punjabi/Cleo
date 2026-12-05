import { useState } from "react";
import { Brain, ChevronDown, ChevronRight } from "lucide-react";

export function ReasoningTrace({ thoughts, live }: { thoughts: string[]; live: boolean }) {
  const [open, setOpen] = useState(true);
  if (thoughts.length === 0) return null;

  return (
    <div className="rounded-[10px] border border-dashed border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)]/60 px-2.5 py-1.5">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-1.5 w-full text-left cursor-pointer"
      >
        <Brain className="w-3.5 h-3.5 text-[var(--cleo-primary)] shrink-0" />
        <span className="text-[10px] font-mono uppercase tracking-[0.6px] text-black/50 flex-1">
          Reasoning · {thoughts.length}
        </span>
        {live && (
          <span className="w-1.5 h-1.5 rounded-full bg-[var(--cleo-primary)] animate-pulse" />
        )}
        {open ? (
          <ChevronDown className="w-3.5 h-3.5 text-black/40" />
        ) : (
          <ChevronRight className="w-3.5 h-3.5 text-black/40" />
        )}
      </button>
      {open && (
        <ul className="mt-1.5 space-y-1 pl-5">
          {thoughts.map((thought, i) => (
            <li key={i} className="text-[10.5px] text-black/60 leading-relaxed">
              {thought}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
