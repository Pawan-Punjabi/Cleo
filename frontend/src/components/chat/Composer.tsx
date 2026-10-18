import React, { useRef, useState } from "react";
import { ImagePlus, Link2, Send, Square } from "lucide-react";

export interface ComposerActions {
  openFilePicker: () => void;
  openUrlInput: () => void;
  focusTextarea: () => void;
}

interface ComposerProps {
  streaming: boolean;
  offline: boolean;
  onSend: (text: string) => void;
  onAttachFiles: (files: File[]) => void;
  onImportUrl: (url: string) => void;
  onStop: () => void;
  attention?: boolean;
  actionsRef?: React.MutableRefObject<ComposerActions | null>;
}

/**
 * §3.4 composer — textarea + send, image attach (multi) and paste-URL, both
 * forwarding to the pre-existing ingest routes (no new endpoint). Enter sends,
 * Shift+Enter newline. Disabled while streaming; Stop aborts the stream (§7.4).
 * `attention` highlights the photo/URL icons when the column needs a product.
 */
export const Composer: React.FC<ComposerProps> = ({
  streaming,
  offline,
  onSend,
  onAttachFiles,
  onImportUrl,
  onStop,
  attention = false,
  actionsRef,
}) => {
  const [text, setText] = useState("");
  const [urlOpen, setUrlOpen] = useState(false);
  const [url, setUrl] = useState("");
  const fileInputRef = useRef<HTMLInputElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  React.useEffect(() => {
    if (!actionsRef) return;
    actionsRef.current = {
      openFilePicker: () => fileInputRef.current?.click(),
      openUrlInput: () => setUrlOpen(true),
      focusTextarea: () => textareaRef.current?.focus(),
    };
    return () => {
      actionsRef.current = null;
    };
  }, [actionsRef]);

  const disabled = streaming || offline;
  // When the column is waiting on a product, draw the eye to the ingest icons.
  const attentionCls = attention
    ? "ring-2 ring-[var(--studio-warning)] bg-[var(--studio-warning)]/10"
    : "";

  const submit = () => {
    const trimmed = text.trim();
    if (!trimmed || disabled) return;
    onSend(trimmed);
    setText("");
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  };

  const handleFiles = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      onAttachFiles(Array.from(e.target.files));
      e.target.value = "";
    }
  };

  const submitUrl = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = url.trim();
    if (!trimmed) return;
    onImportUrl(trimmed);
    setUrl("");
    setUrlOpen(false);
  };

  return (
    <div className="border-t border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)] p-2.5 space-y-2">
      {offline && (
        <div
          role="alert"
          className="text-[10px] text-[var(--studio-warning)] bg-[var(--cleo-block-cream)]/50 border border-[var(--cleo-hairline)] rounded-[6px] px-2 py-1"
        >
          Studio offline — the composer is disabled until the backend is reachable.
        </div>
      )}

      {urlOpen && (
        <form onSubmit={submitUrl} className="flex items-center gap-1.5">
          <input
            type="url"
            inputMode="url"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://store.example.com/products/…"
            className="flex-1 min-w-0 px-2.5 py-1.5 rounded-[8px] studio-input"
            aria-label="Product URL to import"
            autoFocus
          />
          <button
            type="submit"
            className="px-2.5 py-1.5 rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] text-[10px] font-medium hover:bg-[#1a1a1a] transition-colors cursor-pointer shrink-0"
          >
            Import
          </button>
        </form>
      )}

      <div className="flex items-end gap-1.5">
        <input
          ref={fileInputRef}
          type="file"
          multiple
          accept="image/*"
          onChange={handleFiles}
          className="hidden"
          aria-label="Attach product photos"
        />
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          disabled={disabled}
          className={`p-2 rounded-[8px] text-black/50 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${attentionCls}`}
          title="Attach product photos"
          aria-label="Attach product photos"
        >
          <ImagePlus className="w-4 h-4" />
        </button>
        <button
          type="button"
          onClick={() => setUrlOpen((o) => !o)}
          disabled={disabled}
          className={`p-2 rounded-[8px] transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${attentionCls} ${
            urlOpen
              ? "text-[var(--cleo-primary)] bg-[var(--cleo-hairline-soft)]"
              : "text-black/50 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)]"
          }`}
          title="Paste a product URL"
          aria-label="Paste a product URL"
          aria-expanded={urlOpen}
        >
          <Link2 className="w-4 h-4" />
        </button>

        <textarea
          ref={textareaRef}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={disabled}
          rows={2}
          placeholder={
            streaming
              ? "Pipeline running…"
              : "Describe your campaign brief…"
          }
          className="flex-1 min-w-0 px-2.5 py-1.5 rounded-[8px] studio-input resize-none disabled:opacity-50"
          aria-label="Chat message"
        />

        {streaming ? (
          <button
            type="button"
            onClick={onStop}
            className="p-2 rounded-[8px] bg-[var(--studio-danger)] text-white hover:opacity-90 transition-opacity cursor-pointer shrink-0"
            title="Stop the run"
            aria-label="Stop the run"
          >
            <Square className="w-4 h-4" />
          </button>
        ) : (
          <button
            type="button"
            onClick={submit}
            disabled={disabled || !text.trim()}
            className="p-2 rounded-[8px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] hover:bg-[#1a1a1a] transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed shrink-0"
            title="Send (Enter)"
            aria-label="Send message"
          >
            <Send className="w-4 h-4" />
          </button>
        )}
      </div>

      <p className="text-[9px] text-black/40 text-center">
        Uses sidebar assets · product, palette & brand kit
      </p>
    </div>
  );
};
