import React, { useEffect, useRef, useState } from "react";
import { ImagePlus, Plus, Search, X } from "lucide-react";
import type { PosterEntry } from "./chatTypes";

interface ContextBarProps {
  ingestData: any;
  brandId: string;
  /** EP-18 — every poster the app has generated (all canvas artboards). */
  posters: PosterEntry[];
  /** EP-18 v2 — chips the user pinned via "Add poster"; never auto-filled. */
  stripPosters: PosterEntry[];
  /** Active editing reference (null = none selected; agents get a fresh run). */
  referencePosterId: string | null;
  onSelectPoster: (id: string) => void;
  onRenamePoster: (id: string, name: string) => void;
  onPinToStrip: (id: string) => void;
  onUnpinFromStrip: (id: string) => void;
}

const emptyThumbClass =
  "bg-[var(--cleo-hairline-soft)] border border-dashed border-[var(--cleo-hairline)]";

/**
 * §3.3 context strip.
 *
 * EP-18 v2: generated posters never auto-appear here — the strip shows only
 * chips the user pinned from the "Add poster" modal (a centred picker with a
 * name search listing every poster on the canvas). A selected chip stays the
 * agents' editing reference; its name stays inline-editable. Palette strokes
 * are gone (unused).
 */
export const ContextBar: React.FC<ContextBarProps> = ({
  ingestData: _ingestData,
  brandId: _brandId,
  posters,
  stripPosters,
  referencePosterId,
  onSelectPoster,
  onRenamePoster,
  onPinToStrip,
  onUnpinFromStrip,
}) => {
  const [pickerOpen, setPickerOpen] = useState(false);
  const [search, setSearch] = useState("");
  const modalRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  // Inline rename state — one chip editable at a time.
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!editingId) return;
    inputRef.current?.focus();
    inputRef.current?.select();
  }, [editingId]);

  useEffect(() => {
    if (!pickerOpen) return;
    searchRef.current?.focus();
    const close = (e: MouseEvent) => {
      if (modalRef.current && !modalRef.current.contains(e.target as Node)) {
        setPickerOpen(false);
      }
    };
    document.addEventListener("mousedown", close);
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setPickerOpen(false);
    };
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [pickerOpen]);

  const commitRename = () => {
    if (editingId) onRenamePoster(editingId, draft);
    setEditingId(null);
  };

  const query = search.trim().toLowerCase();
  const visible = query
    ? posters.filter((p) => p.name.toLowerCase().includes(query) || p.ratio.toLowerCase().includes(query))
    : posters;

  /** Modal card action: pin (and reference) or re-select if already pinned. */
  const pickFromModal = (id: string) => {
    if (stripPosters.some((p) => p.id === id)) {
      onSelectPoster(id);
    } else {
      onPinToStrip(id); // also sets it as the active reference
    }
    setPickerOpen(false);
  };

  return (
    <div className="px-3 py-2.5 border-b border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)] space-y-2">
      {/* Poster reference strip header */}
      <div className="flex items-center justify-between gap-2">
        <span className="text-[9px] font-mono uppercase tracking-[0.6px] text-black/45">
          Poster reference
        </span>
        <button
          type="button"
          disabled={posters.length === 0}
          onClick={() => {
            setSearch("");
            setPickerOpen(true);
          }}
          title={
            posters.length === 0
              ? "Generate a poster first — it will appear on the canvas"
              : "Pick a canvas poster to pin here as the agents' editing reference"
          }
          className="text-[10px] font-medium px-2 py-1 rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] hover:bg-[#1a1a1a] transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed disabled:hover:bg-[var(--cleo-primary)] flex items-center gap-1"
        >
          <Plus className="w-3 h-3" />
          Add poster
        </button>
      </div>

      {/* Poster chips / empty state */}
      {stripPosters.length === 0 ? (
        <div className="flex items-center gap-2 px-2 py-2 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)]">
          <div className={`w-7 h-7 rounded-[6px] ${emptyThumbClass} flex items-center justify-center shrink-0`}>
            <ImagePlus className="w-3.5 h-3.5 text-black/40" />
          </div>
          <span className="text-[10px] text-black/55 leading-snug">
            {posters.length === 0
              ? "No posters yet — generate one in the studio, then pin it here so the agents refine it."
              : "Nothing pinned — “Add poster” opens every poster on your canvas to pick from."}
          </span>
        </div>
      ) : (
        <div className="flex gap-1.5 overflow-x-auto pb-0.5">
          {stripPosters.map((p) => {
            const selected = p.id === referencePosterId;
            return (
              <div
                key={p.id}
                role="button"
                tabIndex={0}
                onClick={() => editingId !== p.id && onSelectPoster(p.id)}
                onKeyDown={(e) => {
                  if (editingId !== p.id && (e.key === "Enter" || e.key === " ")) {
                    e.preventDefault();
                    onSelectPoster(p.id);
                  }
                }}
                className={`relative flex items-center gap-1.5 pr-2 pl-1 py-1 rounded-[8px] border shrink-0 transition-colors cursor-pointer max-w-[150px] ${
                  selected
                    ? "border-[var(--cleo-primary)] bg-[var(--cleo-block-lilac)]/40 ring-1 ring-[var(--cleo-primary)]"
                    : "border-[var(--cleo-hairline)] bg-[var(--cleo-surface-soft)] hover:border-black/30"
                }`}
                title={selected ? "Editing reference — click to deselect" : "Click to edit this poster"}
              >
                <img
                  src={p.url}
                  alt={p.name}
                  className="w-7 h-7 rounded-[6px] object-cover bg-[var(--cleo-hairline-soft)] border border-[var(--cleo-hairline)] shrink-0"
                />
                <div className="min-w-0">
                  {editingId === p.id ? (
                    <input
                      ref={inputRef}
                      value={draft}
                      onChange={(e) => setDraft(e.target.value)}
                      onBlur={commitRename}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") commitRename();
                        if (e.key === "Escape") setEditingId(null);
                      }}
                      onClick={(e) => e.stopPropagation()}
                      className="w-full text-[10px] font-medium text-[var(--cleo-ink)] bg-[var(--cleo-canvas)] border border-[var(--cleo-primary)] rounded-[4px] px-1 py-0.5 focus:outline-none"
                    />
                  ) : (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setEditingId(p.id);
                        setDraft(p.name);
                      }}
                      className="block text-[10px] font-medium text-[var(--cleo-ink)] truncate hover:underline cursor-pointer"
                      title="Click to rename"
                    >
                      {p.name}
                    </button>
                  )}
                  <span
                    className={`block text-[8px] font-mono leading-none mt-0.5 ${
                      selected ? "text-[var(--cleo-primary)]" : "text-black/45"
                    }`}
                  >
                    {p.ratio}
                    {selected ? " · ref" : ""}
                  </span>
                </div>
                {/* Unpin chip (stays on the canvas) */}
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onUnpinFromStrip(p.id);
                  }}
                  title="Remove from strip (poster stays on canvas)"
                  className="absolute -top-1.5 -right-1.5 w-4 h-4 rounded-full bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)] shadow-sm flex items-center justify-center text-black/45 hover:text-[var(--studio-danger)] opacity-0 group-hover:opacity-100 hover:opacity-100 transition-opacity cursor-pointer"
                >
                  <X className="w-2.5 h-2.5" />
                </button>
              </div>
            );
          })}
        </div>
      )}

      {/* EP-18 v2 — centred picker modal: every canvas poster + name search */}
      {pickerOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/35 backdrop-blur-[2px]">
          <div
            ref={modalRef}
            className="w-[440px] max-w-[92vw] max-h-[72vh] rounded-[16px] border border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)] shadow-xl flex flex-col"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Header */}
            <div className="flex items-center justify-between px-4 pt-3 pb-2">
              <span className="text-[12px] font-semibold text-[var(--cleo-ink)]">
                Add poster
              </span>
              <button
                type="button"
                onClick={() => setPickerOpen(false)}
                className="p-1 rounded-[6px] text-black/50 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-colors cursor-pointer"
                title="Close"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>

            {/* Search by name */}
            <div className="px-4 pb-2">
              <div className="flex items-center gap-1.5 px-2 py-1.5 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] focus-within:border-[var(--cleo-primary)] transition-colors">
                <Search className="w-3.5 h-3.5 text-black/40 shrink-0" />
                <input
                  ref={searchRef}
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search posters by name…"
                  className="w-full bg-transparent text-[11px] text-[var(--cleo-ink)] placeholder:text-black/35 focus:outline-none"
                />
                {search && (
                  <button
                    type="button"
                    onClick={() => setSearch("")}
                    className="text-black/40 hover:text-[var(--cleo-ink)] cursor-pointer shrink-0"
                    title="Clear search"
                  >
                    <X className="w-3 h-3" />
                  </button>
                )}
              </div>
            </div>

            {/* Poster grid */}
            <div className="flex-1 min-h-0 overflow-y-auto px-4 pb-4">
              {visible.length === 0 ? (
                <p className="text-[11px] text-black/50 text-center py-8">
                  No poster named “{search}” on the canvas.
                </p>
              ) : (
                <div className="grid grid-cols-3 gap-2">
                  {visible.map((p) => {
                    const pinned = stripPosters.some((s) => s.id === p.id);
                    const isRef = p.id === referencePosterId;
                    return (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => pickFromModal(p.id)}
                        title={pinned ? (isRef ? "Pinned · active reference" : "Pinned — click to select") : "Pin to strip + select"}
                        className={`relative group rounded-[10px] border p-1.5 text-left transition-colors cursor-pointer ${
                          isRef
                            ? "border-[var(--cleo-primary)] bg-[var(--cleo-block-lilac)]/40"
                            : pinned
                              ? "border-[var(--cleo-hairline)] bg-[var(--cleo-surface-soft)] hover:border-black/30"
                              : "border-[var(--cleo-hairline)] bg-[var(--cleo-surface-soft)] hover:border-[var(--cleo-primary)]"
                        }`}
                      >
                        <img
                          src={p.url}
                          alt={p.name}
                          className="w-full h-20 rounded-[7px] object-cover bg-[var(--cleo-hairline-soft)] border border-[var(--cleo-hairline)]"
                        />
                        <span className="block mt-1 text-[9px] font-medium text-[var(--cleo-ink)] truncate">
                          {p.name}
                        </span>
                        <span className="block text-[8px] font-mono text-black/45">{p.ratio}</span>
                        {isRef && (
                          <span className="absolute top-2 right-2 px-1 py-0.5 rounded-[4px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] text-[7px] font-mono shadow-sm">
                            ref
                          </span>
                        )}
                        {!pinned && (
                          <span className="absolute top-2 right-2 w-4 h-4 rounded-full bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] items-center justify-center shadow-sm opacity-0 group-hover:opacity-100 transition-opacity pointer-events-none">
                            <Plus className="w-2.5 h-2.5" />
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
