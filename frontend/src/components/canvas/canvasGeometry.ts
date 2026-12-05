export interface CanvasItem {
  id: string;
  type: 'image' | 'note' | 'artboard';
  x: number;
  y: number;
  width: number;
  height: number;
  url?: string;
  name?: string;
  file?: File;
  text?: string;
  color?: string;
}

export interface PlacedArtboard {
  id: string;
  name: string;
  ratio: string;
  url: string;
  prompt?: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface WorldBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

export const WORLD_ORIGIN = { x: 120, y: 60 };
export const GUTTER = 80;
export const ROW_MAX_WIDTH = 2600;
export const BOARD_BASE_H = 420;
export const DRAFT_CARD_W = 520;
export const DRAFT_CARD_H = 560;

export const ASPECT_RESOLUTIONS: Record<string, { w: number; h: number; name: string }> = {
  '1:1': { w: 1080, h: 1080, name: 'Square (1:1)' },
  '4:3': { w: 1440, h: 1080, name: 'Landscape (4:3)' },
  '3:4': { w: 1080, h: 1440, name: 'Portrait (3:4)' },
  '16:9': { w: 1920, h: 1080, name: 'Display Banner (16:9)' },
  '9:16': { w: 1080, h: 1920, name: 'Vertical Story (9:16)' },
  '4:5': { w: 1080, h: 1350, name: 'Social Feed (4:5)' },
  '2:3': { w: 1080, h: 1620, name: 'Print Poster (2:3)' },
  '11:17': { w: 1100, h: 1700, name: 'Tabloid Print (11:17)' },
  'A4': { w: 2480, h: 3508, name: 'Print Poster (A4)' },
};

/** Frozen on-canvas display box for a ratio tag like "3:4" / "A4". */
export function artboardDisplaySize(ratio: string): { w: number; h: number } {
  let base: { w: number; h: number } | undefined = ASPECT_RESOLUTIONS[ratio];
  if (!base && ratio.includes(':')) {
    const [a, b] = ratio.split(':').map(Number);
    if (a > 0 && b > 0) base = { w: a, h: b };
  }
  const { w: bw, h: bh } = base || { w: 1080, h: 1080 };
  const ar = bw / bh;
  const w = Math.min(560, Math.max(260, Math.round(BOARD_BASE_H * ar)));
  return { w, h: Math.round(w / ar) };
}

export function overlapsAny(candidate: WorldBox, occupied: WorldBox[], gutter = GUTTER): boolean {
  return occupied.some(
    (b) =>
      candidate.x < b.x + b.w + gutter &&
      candidate.x + candidate.w + gutter > b.x &&
      candidate.y < b.y + b.h + gutter &&
      candidate.y + candidate.h + gutter > b.y
  );
}

/** First non-overlapping spot scanning rows top-to-bottom, wrapping at ROW_MAX_WIDTH. */
export function findFreeSpot(size: { w: number; h: number }, occupied: WorldBox[]): { x: number; y: number } {
  const rows = new Set<number>([WORLD_ORIGIN.y]);
  let maxBottom = WORLD_ORIGIN.y + size.h;
  for (const b of occupied) {
    rows.add(b.y);
    rows.add(b.y + b.h + GUTTER);
    maxBottom = Math.max(maxBottom, b.y + b.h);
  }
  rows.add(maxBottom + GUTTER);

  for (const y of [...rows].sort((a, b) => a - b)) {
    const xs = new Set<number>([WORLD_ORIGIN.x]);
    for (const b of occupied) xs.add(b.x + b.w + GUTTER);
    for (const x of [...xs].sort((a, b) => a - b)) {
      if (x + size.w > WORLD_ORIGIN.x + ROW_MAX_WIDTH) continue;
      if (!overlapsAny({ x, y, w: size.w, h: size.h }, occupied)) {
        return { x, y };
      }
    }
  }
  return { x: WORLD_ORIGIN.x, y: maxBottom + GUTTER };
}
