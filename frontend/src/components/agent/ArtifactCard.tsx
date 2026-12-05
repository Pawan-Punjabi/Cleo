import { Download } from "lucide-react";
import type { Artifact } from "./agentTypes";

export function ArtifactCard({
  artifact,
  active,
  onOpenRatio,
}: {
  artifact: Artifact;
  active: boolean;
  onOpenRatio: (ratio: string) => void;
}) {
  const filename = `CLEO_Poster_${artifact.ratio.replace(":", "x")}.png`;

  return (
    <div
      className={`rounded-[10px] overflow-hidden border bg-white ${
        active ? "border-[var(--cleo-primary)]" : "border-[var(--cleo-hairline)]"
      }`}
    >
      <button
        type="button"
        onClick={() => onOpenRatio(artifact.ratio)}
        className="block w-full text-left cursor-pointer group"
        title="Show this ratio on the canvas"
      >
        <img
          src={artifact.url}
          alt={artifact.name || `Poster ${artifact.ratio}`}
          className="w-full aspect-[4/3] object-contain bg-[var(--cleo-canvas)]"
          loading="lazy"
        />
      </button>
      <div className="flex items-center gap-1.5 px-2 py-1.5">
        <span className="text-[9px] font-mono px-1.5 py-0.5 rounded-[4px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)]">
          {artifact.ratio}
        </span>
        <p className="text-[10.5px] font-medium text-[var(--cleo-ink)] truncate flex-1">
          {artifact.name || filename}
        </p>
        <a
          href={artifact.url}
          download={filename}
          className="text-black/45 hover:text-[var(--cleo-primary)] transition-colors shrink-0"
          title="Download"
        >
          <Download className="w-3.5 h-3.5" />
        </a>
      </div>
    </div>
  );
}
