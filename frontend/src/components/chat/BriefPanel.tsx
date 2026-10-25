import React, { useId, useState } from "react";
import { ChevronDown, SlidersHorizontal } from "lucide-react";
import {
  ALL_RATIOS,
  ARCHETYPE_OPTIONS,
  SCENE_FAMILIES,
  SCENE_FRAMINGS,
  type PosterBrief,
} from "./chatTypes";

interface BriefPanelProps {
  value: PosterBrief;
  onChange: (next: PosterBrief) => void;
}

const fieldClass =
  "w-full px-1.5 py-1 rounded-[6px] border border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)] text-[10px] text-[var(--cleo-ink)] placeholder:text-black/35 focus:outline-none focus:border-[var(--cleo-primary)] disabled:opacity-50";
const labelClass = "block text-[9px] font-medium text-black/55 mb-0.5";

/** How many optional inputs differ from today's defaults (for the summary). */
function countActive(brief: PosterBrief): number {
  let n = 0;
  if (brief.ratios.length !== ALL_RATIOS.length) n += 1;
  if (brief.campaign_goal.trim()) n += 1;
  if (brief.audience.trim()) n += 1;
  if (brief.tone_of_voice.trim()) n += 1;
  if (brief.cta_text.trim()) n += 1;
  if (brief.disclaimer_text.trim()) n += 1;
  if (brief.design_archetype) n += 1;
  if (brief.require_logo) n += 1;
  if (brief.scene?.family) n += 1;
  if (brief.discount_percent.trim()) n += 1;
  if (brief.price_text.trim()) n += 1;
  if (brief.price_was.trim()) n += 1;
  if (brief.price_now.trim()) n += 1;
  if (brief.region.trim()) n += 1;
  if (brief.locale.trim()) n += 1;
  return n;
}

/**
 * §2.5 / EP-15 / EP-16 / EP-17 — compact "Brief" panel in the chat column.
 * Every field maps 1:1 onto an optional AgentChatRequest key; leaving the
 * panel untouched reproduces today's request. Collapsed by default so the
 * transcript keeps the space.
 */
export const BriefPanel: React.FC<BriefPanelProps> = ({ value, onChange }) => {
  const [open, setOpen] = useState(false);
  const uid = useId().replace(/:/g, "");
  const id = (name: string) => `brief-${uid}-${name}`;

  const set = <K extends keyof PosterBrief>(key: K, v: PosterBrief[K]) =>
    onChange({ ...value, [key]: v });

  const setText = (key: TextKey, v: string) =>
    onChange({ ...value, [key]: v });

  type TextKey = Exclude<
    keyof PosterBrief,
    "ratios" | "require_logo" | "scene" | "design_archetype"
  >;

  const toggleRatio = (ratio: string) => {
    const has = value.ratios.includes(ratio);
    if (has && value.ratios.length === 1) return; // backend needs ≥1
    set(
      "ratios",
      has
        ? value.ratios.filter((r) => r !== ratio)
        : [...value.ratios, ratio]
    );
  };

  const setSceneFamily = (family: string) => {
    set(
      "scene",
      family
        ? { family, framing: value.scene?.framing || SCENE_FRAMINGS[0].value }
        : null
    );
  };

  const active = countActive(value);

  return (
    <div className="border-b border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)]">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-controls={id("fields")}
        className="w-full px-3 py-2 flex items-center justify-between gap-2 text-left hover:bg-[var(--cleo-hairline-soft)]/60 transition-colors cursor-pointer"
      >
        <span className="flex items-center gap-1.5 min-w-0">
          <SlidersHorizontal className="w-3 h-3 text-black/50 shrink-0" />
          <span className="text-[11px] font-medium text-[var(--cleo-ink)]">
            Brief
          </span>
          <span className="text-[9px] text-black/45 truncate">
            {active === 0 ? "defaults · all formats" : `${active} set`}
          </span>
        </span>
        <ChevronDown
          className={`w-3 h-3 text-black/50 shrink-0 transition-transform ${
            open ? "rotate-180" : ""
          }`}
        />
      </button>

      {open && (
        <div
          id={id("fields")}
          className="px-3 pb-2.5 space-y-2 max-h-[55vh] overflow-y-auto"
        >
          {/* Formats — multi-select; all four is today's request. */}
          <fieldset>
            <legend className={labelClass}>Formats</legend>
            <div className="flex flex-wrap gap-1">
              {ALL_RATIOS.map((ratio) => {
                const on = value.ratios.includes(ratio);
                return (
                  <button
                    key={ratio}
                    type="button"
                    onClick={() => toggleRatio(ratio)}
                    aria-pressed={on}
                    className={`px-2 py-0.5 rounded-[50px] border text-[10px] font-medium transition-colors cursor-pointer ${
                      on
                        ? "bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] border-[var(--cleo-primary)]"
                        : "border-[var(--cleo-hairline)] text-black/60 hover:text-[var(--cleo-ink)]"
                    }`}
                  >
                    {ratio}
                  </button>
                );
              })}
            </div>
          </fieldset>

          <div className="grid grid-cols-2 gap-2">
            <div className="col-span-2">
              <label htmlFor={id("goal")} className={labelClass}>
                Campaign goal
              </label>
              <input
                id={id("goal")}
                type="text"
                value={value.campaign_goal}
                onChange={(e) => setText("campaign_goal", e.target.value)}
                placeholder="e.g. New launch"
                className={fieldClass}
              />
            </div>

            <div>
              <label htmlFor={id("audience")} className={labelClass}>
                Audience
              </label>
              <input
                id={id("audience")}
                type="text"
                value={value.audience}
                onChange={(e) => setText("audience", e.target.value)}
                placeholder="e.g. Home cooks"
                className={fieldClass}
              />
            </div>

            <div>
              <label htmlFor={id("tone")} className={labelClass}>
                Tone of voice
              </label>
              <input
                id={id("tone")}
                type="text"
                value={value.tone_of_voice}
                onChange={(e) => setText("tone_of_voice", e.target.value)}
                placeholder="e.g. Calm"
                className={fieldClass}
              />
            </div>

            <div>
              <label htmlFor={id("cta")} className={labelClass}>
                CTA text (20 max)
              </label>
              <input
                id={id("cta")}
                type="text"
                value={value.cta_text}
                maxLength={20}
                onChange={(e) => setText("cta_text", e.target.value)}
                placeholder="e.g. Shop now"
                className={fieldClass}
              />
            </div>

            <div>
              <label htmlFor={id("archetype")} className={labelClass}>
                Design archetype
              </label>
              <select
                id={id("archetype")}
                value={value.design_archetype}
                onChange={(e) => set("design_archetype", e.target.value)}
                className={fieldClass}
              >
                {ARCHETYPE_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="col-span-2">
              <label htmlFor={id("disclaimer")} className={labelClass}>
                Disclaimer
              </label>
              <textarea
                id={id("disclaimer")}
                value={value.disclaimer_text}
                onChange={(e) => setText("disclaimer_text", e.target.value)}
                placeholder="Per-campaign legal line"
                rows={2}
                className={`${fieldClass} resize-none`}
              />
            </div>
          </div>

          {/* EP-16 price signals */}
          <fieldset className="grid grid-cols-2 gap-2">
            <legend className={labelClass}>Offer &amp; price</legend>
            <div>
              <label htmlFor={id("discount")} className={labelClass}>
                Discount %
              </label>
              <input
                id={id("discount")}
                type="number"
                min={0}
                max={100}
                step={1}
                inputMode="numeric"
                value={value.discount_percent}
                onChange={(e) => setText("discount_percent", e.target.value)}
                placeholder="e.g. 25"
                className={fieldClass}
              />
            </div>

            <div>
              <label htmlFor={id("price-text")} className={labelClass}>
                Price text
              </label>
              <input
                id={id("price-text")}
                type="text"
                value={value.price_text}
                onChange={(e) => setText("price_text", e.target.value)}
                placeholder="e.g. Save 25%"
                className={fieldClass}
              />
            </div>

            <div>
              <label htmlFor={id("price-was")} className={labelClass}>
                Was
              </label>
              <input
                id={id("price-was")}
                type="text"
                value={value.price_was}
                onChange={(e) => setText("price_was", e.target.value)}
                placeholder="e.g. ₹1,999"
                className={fieldClass}
              />
            </div>

            <div>
              <label htmlFor={id("price-now")} className={labelClass}>
                Now
              </label>
              <input
                id={id("price-now")}
                type="text"
                value={value.price_now}
                onChange={(e) => setText("price_now", e.target.value)}
                placeholder="e.g. ₹1,499"
                className={fieldClass}
              />
            </div>

            <div>
              <label htmlFor={id("region")} className={labelClass}>
                Region
              </label>
              <input
                id={id("region")}
                type="text"
                value={value.region}
                onChange={(e) => setText("region", e.target.value)}
                placeholder="e.g. IN"
                className={fieldClass}
              />
            </div>

            <div>
              <label htmlFor={id("locale")} className={labelClass}>
                Locale
              </label>
              <input
                id={id("locale")}
                type="text"
                value={value.locale}
                onChange={(e) => setText("locale", e.target.value)}
                placeholder="e.g. en-IN"
                className={fieldClass}
              />
            </div>
          </fieldset>

          {/* EP-17 staged scene */}
          <fieldset className="grid grid-cols-2 gap-2">
            <legend className={labelClass}>Scene</legend>
            <div>
              <label htmlFor={id("scene-family")} className={labelClass}>
                Family
              </label>
              <select
                id={id("scene-family")}
                value={value.scene?.family || ""}
                onChange={(e) => setSceneFamily(e.target.value)}
                className={fieldClass}
              >
                {SCENE_FAMILIES.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor={id("scene-framing")} className={labelClass}>
                Framing
              </label>
              <select
                id={id("scene-framing")}
                value={value.scene?.framing || SCENE_FRAMINGS[0].value}
                disabled={!value.scene?.family}
                onChange={(e) =>
                  value.scene &&
                  set("scene", { ...value.scene, framing: e.target.value })
                }
                className={fieldClass}
              >
                {SCENE_FRAMINGS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </div>
          </fieldset>

          <label
            htmlFor={id("logo")}
            className="flex items-center gap-1.5 text-[10px] text-[var(--cleo-ink)] cursor-pointer"
          >
            <input
              id={id("logo")}
              type="checkbox"
              checked={value.require_logo}
              onChange={(e) => set("require_logo", e.target.checked)}
              className="w-3 h-3 accent-[var(--cleo-primary)] cursor-pointer"
            />
            Require brand logo
          </label>
        </div>
      )}
    </div>
  );
};
