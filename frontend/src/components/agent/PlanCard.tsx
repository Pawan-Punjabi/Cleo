import { Check, LoaderCircle } from "lucide-react";
import type { AgentPlan } from "./agentTypes";

export function PlanCard({ plan }: { plan: AgentPlan }) {
  const steps = plan.steps || [];
  if (steps.length === 0) return null;
  const done = steps.filter((s) => s.status === "done").length;

  return (
    <div className="rounded-[10px] border border-[var(--cleo-hairline)] bg-[var(--cleo-block-lilac)]/20 px-2.5 py-2 space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <p className="text-[10px] font-mono uppercase tracking-[0.6px] text-black/50">Plan</p>
        <span className="text-[9px] font-mono text-black/40">
          {done}/{steps.length}
        </span>
      </div>
      {plan.goal && (
        <p className="text-[10.5px] text-[var(--cleo-ink)]/80 leading-relaxed truncate" title={plan.goal}>
          {plan.goal}
        </p>
      )}
      <ol className="space-y-1">
        {steps.map((step) => (
          <li key={step.id} className="flex items-center gap-1.5">
            {step.status === "done" ? (
              <Check className="w-3 h-3 text-[#1ea64a] shrink-0" />
            ) : step.status === "running" ? (
              <LoaderCircle className="w-3 h-3 animate-spin text-[var(--cleo-primary)] shrink-0" />
            ) : (
              <span className="w-3 h-3 shrink-0 flex items-center justify-center">
                <span className="w-1.5 h-1.5 rounded-full bg-black/25" />
              </span>
            )}
            <span
              className={`text-[10.5px] leading-snug ${
                step.status === "pending" ? "text-black/55" : "text-[var(--cleo-ink)]"
              }`}
            >
              {step.title}
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}
