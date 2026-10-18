import React, { useState } from "react";
import { Download, ExternalLink, ShieldCheck, ShieldAlert } from "lucide-react";
import type { RenderSummary } from "./chatTypes";

interface RenderCardProps {
  render: RenderSummary;
  activeAspect: string;
  activeVariant: string;
  onOpenRatio: (ratio: string) => void;
}

/**
 * §3.2 step 5 — inline Render card: one thumbnail per ratio, approve score,
 * "Open on canvas" and Download. Bytes are fetched from the servable
 * /static/renders/... URLs only (§5.7 — never base64 on the wire).
 */
export const RenderCard: React.FC<RenderCardProps> = ({
  render,
  activeAspect,
  activeVariant,
  onOpenRatio,
}) => {
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  const ratios =
    render.ratios.length > 0
      ? render.ratios
      : Object.keys(render.rendered_image_urls || {});
  const featured =
    ratios.includes(activeAspect) && render.rendered_image_urls[activeAspect]
      ? activeAspect
      : ratios.find((r) => render.rendered_image_urls[r]) || ratios[0];

  const handleDownload = async () => {
    const url = render.rendered_image_urls[featured];
    if (!url || downloading) return;
    setDownloading(true);
    setDownloadError(null);
    try {
      const res = await fetch(url);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objUrl;
      a.download = `CLEO_Poster_${featured.replace(":", "x")}_Variant${activeVariant}.png`;
      a.click();
      URL.revokeObjectURL(objUrl);
    } catch {
      setDownloadError("Download failed — try opening on canvas instead.");
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="mt-2 rounded-[12px] border border-[var(--cleo-hairline)] bg-[var(--cleo-surface-soft)] p-2 space-y-2">
      {/* Approve score + not-approved banner (§7.5) */}
      <div className="flex items-center justify-between">
        <span className="text-[10px] font-semibold text-[var(--cleo-ink)] flex items-center gap-1.5">
          {render.is_approved ? (
            <ShieldCheck className="w-3.5 h-3.5 text-[var(--cleo-success)]" />
          ) : (
            <ShieldAlert className="w-3.5 h-3.5 text-[var(--studio-warning)]" />
          )}
          {render.is_approved
            ? `Approved · ${render.overall_quality_score.toFixed(2)}`
            : `Not approved · ${render.overall_quality_score.toFixed(2)}`}
        </span>
        <span className="text-[9px] font-mono text-black/45">
          {render.iteration_count} pass{render.iteration_count === 1 ? "" : "es"}
        </span>
      </div>

      {!render.is_approved && (
        <p className="text-[10px] text-[var(--studio-warning)] bg-[var(--cleo-block-cream)]/50 border border-[var(--cleo-hairline)] rounded-[6px] px-2 py-1">
          The critic did not approve this run — renders are shown for review.
        </p>
      )}

      {/* One thumbnail per ratio */}
      <div className="grid grid-cols-4 gap-1.5">
        {ratios.map((ratio) => {
          const url = render.rendered_image_urls[ratio];
          const isFeatured = ratio === featured;
          return (
            <button
              key={ratio}
              type="button"
              onClick={() => onOpenRatio(ratio)}
              className={`relative aspect-square rounded-[8px] overflow-hidden border bg-[var(--cleo-canvas)] transition-all cursor-pointer ${
                isFeatured
                  ? "border-[var(--cleo-primary)] ring-1 ring-[var(--cleo-primary)]"
                  : "border-[var(--cleo-hairline)] hover:border-[var(--studio-border-hover)]"
              }`}
              title={`${ratio} — open on canvas`}
              aria-label={`Open ${ratio} render on canvas`}
            >
              {url ? (
                <img
                  src={url}
                  alt={`Render ${ratio}`}
                  className="w-full h-full object-contain"
                />
              ) : (
                <span className="absolute inset-0 flex items-center justify-center text-[9px] text-black/40 font-mono">
                  {ratio}
                </span>
              )}
              <span className="absolute bottom-0.5 left-0.5 text-[8px] font-mono px-1 py-px rounded-[4px] bg-black/70 text-white">
                {ratio}
              </span>
            </button>
          );
        })}
      </div>

      {/* Actions (the A/B variant toggle is removed for now) */}
      <div className="flex items-center justify-end gap-1.5">
        <button
          type="button"
          onClick={() => onOpenRatio(featured)}
            className="px-2.5 py-1 rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] text-[10px] font-medium hover:bg-[#1a1a1a] transition-colors cursor-pointer flex items-center gap-1"
          >
            <ExternalLink className="w-3 h-3" />
            Open on canvas
          </button>
          <button
            type="button"
            onClick={handleDownload}
            disabled={downloading}
            className="px-2.5 py-1 rounded-[50px] border border-[var(--cleo-hairline)] text-[var(--cleo-ink)] text-[10px] font-medium hover:bg-[var(--cleo-hairline-soft)] transition-colors cursor-pointer flex items-center gap-1 disabled:opacity-50"
          >
            <Download className="w-3 h-3" />
            {downloading ? "…" : "Save"}
          </button>
      </div>
      {downloadError && (
        <p role="alert" className="text-[10px] text-[var(--studio-danger)]">
          {downloadError}
        </p>
      )}
    </div>
  );
};
