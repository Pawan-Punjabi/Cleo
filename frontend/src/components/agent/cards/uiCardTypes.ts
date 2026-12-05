/**
 * Generative UI card types — mirror of backend/app/agent/ui_cards.py.
 * The UI composer streams validated card specs over the `ui.card` SSE event;
 * unknown types never reach here (the backend drops them pre-stream).
 */

export interface CardAction {
  type: "apply_palette" | "use_variant" | "edit_artifact" | "open_url" | "send_message";
  label?: string;
  payload?: Record<string, unknown>;
}

export type CardStatus = "streaming" | "done";

export interface GalleryImage {
  url: string;
  caption?: string;
  source_url?: string;
}

export type UiCardDataMap = {
  text: { text?: string };
  image_gallery: { images?: GalleryImage[]; note?: string };
  poster_card: { url?: string; ratio?: string; name?: string; caption?: string };
  stat_row: { stats?: { label: string; value: string; hint?: string }[] };
  progress_list: { items?: { label: string; status: string; hint?: string }[] };
  palette: { swatches?: { hex: string; label?: string }[]; note?: string };
  table: { columns?: string[]; rows?: string[][] };
  score_checklist: {
    score?: number;
    verdict?: string;
    checks?: { label: string; pass: boolean; detail?: string }[];
  };
  persona: { name?: string; subtitle?: string; traits?: string[]; quote?: string };
  notice: { level?: string; text?: string };
};

export type UiCard = {
  [K in keyof UiCardDataMap]: {
    id: string;
    type: K;
    agent: string;
    title: string;
    status: CardStatus;
    data: UiCardDataMap[K];
    actions?: CardAction[];
  };
}[keyof UiCardDataMap];
