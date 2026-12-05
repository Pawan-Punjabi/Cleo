import { useEffect, useRef, useState } from "react";
import type { RefObject } from "react";
import { Paperclip, SendHorizontal, Square } from "lucide-react";

interface ComposerProps {
  streaming: boolean;
  offline: boolean;
  canSend: boolean;
  referenceName?: string | null;
  onSend: (text: string) => void;
  onStop: () => void;
  onAttachFiles: (files: File[]) => void;
  actionsRef: RefObject<{ openFilePicker: () => void } | null>;
}

export function Composer({
  streaming,
  offline,
  canSend,
  referenceName,
  onSend,
  onStop,
  onAttachFiles,
  actionsRef,
}: ComposerProps) {
  const [text, setText] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    actionsRef.current = { openFilePicker: () => fileRef.current?.click() };
  }, [actionsRef]);

  const blocked = offline || !canSend;
  const placeholder = offline
    ? "Backend offline — start the API to chat."
    : referenceName
      ? `Refine “${referenceName}” — describe the change…`
      : "Describe the campaign, e.g. “Bold launch push, 25% off, commuters”";

  const submit = () => {
    const value = text.trim();
    if (!value || streaming || blocked) return;
    setText("");
    onSend(value);
  };

  return (
    <div className="border-t border-[var(--cleo-hairline)] bg-[var(--cleo-surface-soft)] px-3 py-2.5">
      <div className="rounded-[12px] border border-[var(--cleo-hairline)] bg-white px-2 py-1.5 focus-within:border-[var(--cleo-primary)] transition-colors">
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
          rows={2}
          placeholder={placeholder}
          disabled={offline}
          className="w-full resize-none bg-transparent outline-none text-[11.5px] leading-relaxed text-[var(--cleo-ink)] placeholder:text-black/40 disabled:opacity-60"
        />
        <div className="flex items-center gap-1.5">
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            multiple
            className="hidden"
            onChange={(e) => {
              const files = Array.from(e.target.files || []);
              if (files.length > 0) onAttachFiles(files);
              e.target.value = "";
            }}
          />
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            disabled={offline || streaming}
            className="p-1.5 rounded-[8px] text-black/45 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-canvas)] transition-colors disabled:opacity-40 cursor-pointer"
            title="Attach product photos"
          >
            <Paperclip className="w-3.5 h-3.5" />
          </button>
          <span className="text-[9px] text-black/35 flex-1">
            {streaming ? "Agent is working…" : "Enter to send · Shift+Enter for a new line"}
          </span>
          {streaming ? (
            <button
              type="button"
              onClick={onStop}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-[8px] bg-[var(--studio-danger)] text-white text-[10.5px] font-medium hover:opacity-90 transition-opacity cursor-pointer"
            >
              <Square className="w-3 h-3" />
              Stop
            </button>
          ) : (
            <button
              type="button"
              onClick={submit}
              disabled={blocked || !text.trim()}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-[8px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] text-[10.5px] font-medium hover:bg-[#1a1a1a] transition-colors disabled:opacity-40 cursor-pointer"
            >
              <SendHorizontal className="w-3 h-3" />
              Send
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
