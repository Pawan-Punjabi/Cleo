import React from "react";
import { ImagePlus } from "lucide-react";
import { ALL_RATIOS } from "./chatTypes";

interface ContextBarProps {
  ingestData: any;
  brandId: string;
  activeAspect: string;
  onSelectAspect: (aspect: string) => void;
  onAddProduct: () => void;
}

/**
 * §3.3 context bar — read-only-with-edit strip mirroring ingestData + brandId
 * + activeAspect. No second source of truth: product/palette edits delegate to
 * the sidebar's existing handlers (via onAddProduct -> composer attach).
 */
export const ContextBar: React.FC<ContextBarProps> = ({
  ingestData,
  brandId,
  activeAspect,
  onSelectAspect,
  onAddProduct,
}) => {
  const palette = ingestData?.palette_data || {};
  const swatches: string[] = Array.isArray(palette.palette)
    ? palette.palette
    : [palette.dominant_hex, palette.accent_hex].filter(Boolean);
  const thumb =
    ingestData?.clean_image_url ||
    (Array.isArray(ingestData?.clean_image_urls) && ingestData.clean_image_urls.length > 0
      ? ingestData.clean_image_urls[0]
      : null);
  const productName = ingestData?.product_name || "";

  return (
    <div className="px-3 py-2.5 border-b border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)] space-y-2">
      {/* Product */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          {thumb ? (
            <img
              src={thumb}
              alt={productName || "Product"}
              className="w-6 h-6 rounded-[6px] object-contain bg-[var(--cleo-hairline-soft)] border border-[var(--cleo-hairline)] shrink-0"
            />
          ) : (
            <div className="w-6 h-6 rounded-[6px] bg-[var(--cleo-hairline-soft)] border border-dashed border-[var(--cleo-hairline)] flex items-center justify-center shrink-0">
              <ImagePlus className="w-3 h-3 text-black/40" />
            </div>
          )}
          <span className="text-[11px] font-medium text-[var(--cleo-ink)] truncate">
            {productName || "No product yet"}
          </span>
        </div>
        {!productName && (
          <button
            type="button"
            onClick={onAddProduct}
            className="text-[10px] font-medium px-2 py-1 rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] hover:bg-[#1a1a1a] transition-colors cursor-pointer shrink-0"
          >
            Add product
          </button>
        )}
      </div>

      {/* Palette + brand chip */}
      {swatches.length > 0 && (
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center space-x-1">
            {swatches.map((hex: string, i: number) => (
              <span
                key={i}
                className="flex-1 h-4 rounded-[5px] border border-black/10"
                style={{ backgroundColor: hex }}
                title={hex}
              />
            ))}
          </div>
          {brandId && (
            <span className="text-[9px] px-1.5 py-0.5 rounded-[6px] bg-[var(--cleo-block-lilac)]/40 text-[var(--cleo-ink)] font-mono border border-[var(--cleo-hairline)] shrink-0">
              {brandId}
            </span>
          )}
        </div>
      )}

      {/* Ratio segmented control */}
      <div className="flex items-center p-0.5 rounded-[50px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)]">
        {ALL_RATIOS.map((ratio) => (
          <button
            key={ratio}
            type="button"
            onClick={() => onSelectAspect(ratio)}
            aria-pressed={activeAspect === ratio}
            className={`flex-1 px-1 py-1 rounded-[50px] text-[10px] font-medium transition-colors cursor-pointer ${
              activeAspect === ratio
                ? "bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)]"
                : "text-black/60 hover:text-[var(--cleo-ink)]"
            }`}
          >
            {ratio}
          </button>
        ))}
      </div>
    </div>
  );
};
