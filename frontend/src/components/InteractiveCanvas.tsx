import React, { useState, useRef, useEffect, useCallback } from 'react';
import {
  MousePointer2,
  Hand,
  ZoomIn,
  ZoomOut,
  Upload,
  StickyNote,
  Trash2,
  Maximize2,
  Sparkles,
  Move,
  Target
} from 'lucide-react';
import type { PosterEntry } from './chat/chatTypes';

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

interface InteractiveCanvasProps {
  /**
   * Every generated poster (from /api/generate-ad AND the chat run path),
   * deduped by `${runId}::${ratio}` in App.tsx. Each entry becomes an
   * immutable artboard on the canvas — left-panel edits never mutate it.
   */
  artboards: PosterEntry[];
  activeAspect: string;
  ingestData?: any;
  onCanvasImagesChange?: (files: File[]) => void;
  onGenerateAd?: () => void;
  adGenerating?: boolean;
  /** Rename a poster's artboard label (updates the shared registry). */
  onRenameBoard?: (id: string, name: string) => void;
  referencePosterId?: string | null;
  onSelectPoster?: (id: string) => void;
}

/** An artboard pinned at its canvas position with frozen display geometry. */
interface PlacedArtboard {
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

// ── World-geometry constants ────────────────────────────────────────────────
const WORLD_ORIGIN = { x: 120, y: 60 };
const GUTTER = 80;           // breathing room between artboards
const ROW_MAX_WIDTH = 2600;  // wrap to a new row beyond this
const BOARD_BASE_H = 420;    // nominal display height (world px)
const DRAFT_CARD_W = 520;    // Draft brief card footprint ( obstacle for
const DRAFT_CARD_H = 560;    // placement — new posters must not cover it )

const ASPECT_WORLD_SIZES: Record<string, { w: number; h: number }> = {
  '1:1': { w: 1080, h: 1080 },
  '4:3': { w: 1440, h: 1080 },
  '3:4': { w: 1080, h: 1440 },
  '16:9': { w: 1920, h: 1080 },
  '9:16': { w: 1080, h: 1920 },
  '4:5': { w: 1080, h: 1350 },
  '2:3': { w: 1080, h: 1620 },
  '11:17': { w: 1100, h: 1700 },
  'A4': { w: 2480, h: 3508 },
};

/** Frozen on-canvas display box for a ratio tag like "3:4" / "A4". */
function artboardDisplaySize(ratio: string): { w: number; h: number } {
  const base = ASPECT_WORLD_SIZES[ratio] ||
    (ratio.includes(':')
      ? (() => {
          const [a, b] = ratio.split(':').map((n) => parseFloat(n));
          return a > 0 && b > 0 ? { w: a, h: b } : null;
        })()
      : null) ||
    { w: 1080, h: 1080 };
  const ar = base.w / base.h;
  let w = Math.round(BOARD_BASE_H * ar);
  if (w < 260) w = 260;   // narrow boards keep a sensible footprint
  if (w > 560) w = 560;   // wide boards don't sprawl
  return { w, h: Math.round(w / ar) };
}

/**
 * First free spot scanning rows top-to-bottom: extend the current row
 * rightward until ROW_MAX_WIDTH, then wrap to the next free row.
 *
 * `placed` is really "occupied boxes" — other artboards AND the Draft brief
 * card AND any images/notes dropped on the canvas. New artboards must never
 * cover any of them; positions the user dragged manually are respected as-is.
 */
function findFreeSpot(
  size: { w: number; h: number },
  occupied: { x: number; y: number; w: number; h: number }[]
): { x: number; y: number } {
  const rows = new Set<number>([WORLD_ORIGIN.y]);
  let maxBottom = WORLD_ORIGIN.y + size.h;
  for (const b of occupied) {
    rows.add(b.y);
    // Every occupied box also contributes the row directly beneath it —
    // lets boards tuck in under tall/dropped obstacles instead of jumping
    // past the whole grid.
    rows.add(b.y + b.h + GUTTER);
    maxBottom = Math.max(maxBottom, b.y + b.h);
  }
  rows.add(maxBottom + GUTTER);

  for (const y of [...rows].sort((a, b) => a - b)) {
    const xs = new Set<number>([WORLD_ORIGIN.x]);
    // Candidate x from every occupied box's right edge (the clash test
    // below rejects any candidate that would still overlap, so offering
    // extras only improves packing density — never correctness).
    for (const b of occupied) {
      xs.add(b.x + b.w + GUTTER);
    }
    for (const x of [...xs].sort((a, b) => a - b)) {
      if (x + size.w > WORLD_ORIGIN.x + ROW_MAX_WIDTH) continue; // wrap
      const clash = occupied.some(
        (b) =>
          x < b.x + b.w + GUTTER &&
          x + size.w + GUTTER > b.x &&
          y < b.y + b.h + GUTTER &&
          y + size.h + GUTTER > b.y
      );
      if (!clash) return { x, y };
    }
  }
  return { x: WORLD_ORIGIN.x, y: maxBottom + GUTTER }; // always safe
}

export const InteractiveCanvas: React.FC<InteractiveCanvasProps> = ({
  artboards,
  activeAspect,
  ingestData,
  onCanvasImagesChange,
  onGenerateAd,
  adGenerating,
  onRenameBoard,
  referencePosterId,
  onSelectPoster,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Inline artboard-name editing — one board editable at a time.
  const [editingBoardId, setEditingBoardId] = useState<string | null>(null);
  const [boardNameDraft, setBoardNameDraft] = useState<string>("");
  const boardNameInputRef = useRef<HTMLInputElement>(null);

  // Pan & Zoom Engine State
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [zoomLevel, setZoomLevel] = useState<number>(100);
  const [activeTool, setActiveTool] = useState<'select' | 'hand'>('select');
  const [isSpacePressed, setIsSpacePressed] = useState<boolean>(false);
  const [isPanning, setIsPanning] = useState<boolean>(false);
  const [panStart, setPanStart] = useState<{ x: number; y: number }>({ x: 0, y: 0 });

  // Dynamic Canvas Objects (dropped images, sticky notes)
  const [canvasItems, setCanvasItems] = useState<CanvasItem[]>([]);
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null);
  const [draggedItemId, setDraggedItemId] = useState<string | null>(null);
  const [dragOffset, setDragOffset] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [isDragOverCanvas, setIsDragOverCanvas] = useState<boolean>(false);

  // Immutable generated-art boards + their canvas positions.
  const [placedBoards, setPlacedBoards] = useState<PlacedArtboard[]>([]);
  const [dismissedBoardIds, setDismissedBoardIds] = useState<Set<string>>(new Set());
  const [draggedBoardId, setDraggedBoardId] = useState<string | null>(null);
  const [boardDragOffset, setBoardDragOffset] = useState<{ x: number; y: number }>({ x: 0, y: 0 });

  // The pre-generation draft card (reactive to ingest by design — it is the
  // BRIEF, not a poster). Generous position near the world origin.
  const [draftPos, setDraftPos] = useState<{ x: number; y: number } | null>(null);

  const aspectResolutions: Record<string, { w: number; h: number; name: string }> = {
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

  const res = aspectResolutions[activeAspect] || { w: 1080, h: 1080, name: 'Artboard' };

  // ── Artboard sync: registry → placed boards ───────────────────────────────
  // Positions of already-placed boards are preserved (the user may have
  // dragged them); new entries pick a free spot; removed entries drop out
  // unless deliberately dismissed from the canvas.
  useEffect(() => {
    setPlacedBoards((prev) => {
      const live = new Map<string, PlacedArtboard>();
      for (const p of prev) {
        if (!dismissedBoardIds.has(p.id)) live.set(p.id, p);
      }
      let changed = false;
      const next: PlacedArtboard[] = [];
      // Occupied geometry beyond artboards: the Draft brief card (reactive
      // to ingest) and every image/note dropped on the canvas. New posters
      // must never cover either.
      const obstacles: { x: number; y: number; w: number; h: number }[] = [];
      if (ingestData && draftPos) {
        obstacles.push({ x: draftPos.x, y: draftPos.y, w: DRAFT_CARD_W, h: DRAFT_CARD_H });
      }
      for (const item of canvasItems) {
        obstacles.push({ x: item.x, y: item.y, w: item.width, h: item.height });
      }
      for (const a of artboards) {
        if (!a.url || dismissedBoardIds.has(a.id)) continue;
        const existing = live.get(a.id);
        if (existing) {
          live.delete(a.id);
          if (
            existing.url !== a.url ||
            existing.name !== a.name ||
            (existing.prompt || '') !== (a.image_prompt || '')
          ) {
            next.push({
              ...existing,
              url: a.url,
              name: a.name,
              prompt: a.image_prompt || ''
            });
            changed = true;
          } else {
            next.push(existing);
          }
        } else {
          const size = artboardDisplaySize(a.ratio);
          const spot = findFreeSpot(size, [...obstacles, ...next, ...live.values()]);
          next.push({
            id: a.id,
            name: a.name,
            ratio: a.ratio,
            url: a.url,
            prompt: a.image_prompt || '',
            x: spot.x,
            y: spot.y,
            w: size.w,
            h: size.h
          });
          changed = true;
        }
      }
      if (live.size > 0) changed = true; // registry entry disappeared
      return changed ? next : prev;
    });
    // dismissedBoardIds intentionally excluded: a dismiss must not re-pop old
    // positions on subsequent syncs. Obstacle states (draftPos/canvasItems)
    // ARE included: their fixes keep the occupancy map current for the next
    // arriving poster.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [artboards, draftPos, canvasItems, ingestData]);

  // Draft card starts near the viewport center of the world — but if boards/
  // dropped items already occupy that area (e.g. a remount into a populated
  // canvas), it parks in the first free spot instead of covering them.
  useEffect(() => {
    if (!draftPos && containerRef.current) {
      const rect = containerRef.current.getBoundingClientRect();
      const wanted = {
        x: Math.max(40, rect.width / 2 - 480),
        y: Math.max(30, rect.height / 2 - 480)
      };
      const occupied = [
        ...placedBoards.map(b => ({ x: b.x, y: b.y, w: b.w, h: b.h })),
        ...canvasItems.map(i => ({ x: i.x, y: i.y, w: i.width, h: i.height }))
      ];
      const covered = occupied.some(
        (b) =>
          wanted.x < b.x + b.w + GUTTER &&
          wanted.x + DRAFT_CARD_W + GUTTER > b.x &&
          wanted.y < b.y + b.h + GUTTER &&
          wanted.y + DRAFT_CARD_H + GUTTER > b.y
      );
      const spot = covered ? findFreeSpot({ w: DRAFT_CARD_W, h: DRAFT_CARD_H }, occupied) : wanted;
      setDraftPos(spot);
    }
  }, [draftPos]);

  // Artboard inline-rename focus handling.
  const commitBoardRename = useCallback(() => {
    if (editingBoardId) {
      const trimmed = boardNameDraft.trim();
      if (trimmed && trimmed !== placedBoards.find((b) => b.id === editingBoardId)?.name) {
        onRenameBoard?.(editingBoardId, trimmed);
      }
    }
    setEditingBoardId(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editingBoardId, boardNameDraft, onRenameBoard]);

  useEffect(() => {
    if (!editingBoardId) return;
    boardNameInputRef.current?.focus();
    boardNameInputRef.current?.select();
  }, [editingBoardId]);

  // Keep refs in sync for the native wheel listener without re-attaching
  const panRef = useRef(pan);
  panRef.current = pan;
  const zoomRef = useRef(zoomLevel);
  zoomRef.current = zoomLevel;

  // Auto-scroll the view to a freshly generated artboard so it is always
  // visible the moment its run completes.
  const knownBoardIdsRef = useRef<Set<string>>(new Set());
  const centerOnBoard = useCallback((board: PlacedArtboard) => {
    if (!containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    setPan({
      x: rect.width / 2 - (board.x + board.w / 2),
      y: rect.height / 2 - (board.y + board.h / 2)
    });
  }, []);

  useEffect(() => {
    if (placedBoards.length === 0) return;
    const newest = placedBoards.filter((b) => !knownBoardIdsRef.current.has(b.id));
    for (const b of placedBoards) knownBoardIdsRef.current.add(b.id);
    if (newest.length > 0) centerOnBoard(newest[newest.length - 1]);
  }, [placedBoards, centerOnBoard]);

  // Keyboard navigation & spacebar panning
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;

      if (e.code === 'Space' && !e.repeat) {
        setIsSpacePressed(true);
      } else if (e.key === 'v' || e.key === 'V') {
        setActiveTool('select');
      } else if (e.key === 'h' || e.key === 'H') {
        setActiveTool('hand');
      } else if (e.key === '+' || e.key === '=') {
        if (e.ctrlKey || e.metaKey) e.preventDefault();
        setZoomLevel(z => Math.min(250, z + 15));
      } else if (e.key === '-' || e.key === '_') {
        if (e.ctrlKey || e.metaKey) e.preventDefault();
        setZoomLevel(z => Math.max(25, z - 15));
      } else if (e.key === '0') {
        if (e.ctrlKey || e.metaKey) e.preventDefault();
        setZoomLevel(100);
      } else if (e.key === 'Delete' || e.key === 'Backspace') {
        if (selectedItemId && selectedItemId !== 'draft') {
          if (placedBoards.some((b) => b.id === selectedItemId)) {
            setDismissedBoardIds((prev) => new Set(prev).add(selectedItemId));
            setPlacedBoards((prev) => prev.filter((b) => b.id !== selectedItemId));
          } else {
            setCanvasItems(prev => prev.filter(item => item.id !== selectedItemId));
          }
          setSelectedItemId(null);
        }
      }
    };

    const handleKeyUp = (e: KeyboardEvent) => {
      if (e.code === 'Space') {
        setIsSpacePressed(false);
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    window.addEventListener('keyup', handleKeyUp);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      window.removeEventListener('keyup', handleKeyUp);
    };
  }, [selectedItemId, placedBoards]);

  // Convert Screen coordinates to Canvas World coordinates
  const screenToWorld = useCallback((clientX: number, clientY: number) => {
    if (!containerRef.current) return { x: 0, y: 0 };
    const rect = containerRef.current.getBoundingClientRect();
    const scale = zoomLevel / 100;
    return {
      x: (clientX - rect.left - pan.x) / scale,
      y: (clientY - rect.top - pan.y) / scale
    };
  }, [pan, zoomLevel]);

  // Native Non-Passive Wheel Listener:
  // Crucial: stops the browser from zooming the entire application window when pointer is over the canvas!
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const onWheel = (e: WheelEvent) => {
      // Prevent browser default page zoom and body scrolling
      e.preventDefault();
      e.stopPropagation();

      const currentZoom = zoomRef.current;
      const currentPan = panRef.current;
      const rect = container.getBoundingClientRect();
      const mouseX = e.clientX - rect.left;
      const mouseY = e.clientY - rect.top;

      if (e.ctrlKey || e.metaKey) {
        // Zoom canvas centered on mouse pointer
        const zoomDelta = -e.deltaY;
        const zoomFactor = zoomDelta > 0 ? 1.08 : 0.92;
        const newZoom = Math.max(25, Math.min(250, Math.round(currentZoom * zoomFactor)));

        if (newZoom !== currentZoom) {
          const currentScale = currentZoom / 100;
          const newScale = newZoom / 100;

          // Keep mouse cursor focused at the same world coordinates
          const newPanX = mouseX - (mouseX - currentPan.x) * (newScale / currentScale);
          const newPanY = mouseY - (mouseY - currentPan.y) * (newScale / currentScale);

          setZoomLevel(newZoom);
          setPan({ x: newPanX, y: newPanY });
        }
      } else if (e.shiftKey) {
        // Shift + Wheel scrolls horizontally
        setPan(p => ({
          ...p,
          x: p.x - e.deltaY * 0.8
        }));
      } else {
        // Regular wheel pans canvas
        setPan(p => ({
          x: p.x - e.deltaX * 0.8,
          y: p.y - e.deltaY * 0.8
        }));
      }
    };

    const onGesture = (e: Event) => {
      e.preventDefault();
    };

    container.addEventListener('wheel', onWheel, { passive: false });
    container.addEventListener('gesturestart', onGesture, { passive: false });
    container.addEventListener('gesturechange', onGesture, { passive: false });
    container.addEventListener('gestureend', onGesture, { passive: false });

    return () => {
      container.removeEventListener('wheel', onWheel);
      container.removeEventListener('gesturestart', onGesture);
      container.removeEventListener('gesturechange', onGesture);
      container.removeEventListener('gestureend', onGesture);
    };
  }, []);

  // Canvas Mouse Down
  const handleMouseDown = (e: React.MouseEvent) => {
    if (isSpacePressed || activeTool === 'hand' || e.button === 1) {
      setIsPanning(true);
      setPanStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
      return;
    }

    // Clicking canvas background deselects
    if (e.target === containerRef.current) {
      setSelectedItemId(null);
    }
  };

  // High-performance window-level drag tracking using requestAnimationFrame
  useEffect(() => {
    let animationFrameId: number | null = null;

    const handleWindowMouseMove = (e: MouseEvent) => {
      if (isPanning) {
        setPan({
          x: e.clientX - panStart.x,
          y: e.clientY - panStart.y
        });
        return;
      }

      if (!draggedItemId && !draggedBoardId) return;

      if (animationFrameId) return;

      animationFrameId = requestAnimationFrame(() => {
        animationFrameId = null;
        const scale = zoomRef.current / 100;
        const container = containerRef.current;
        if (!container) return;
        const rect = container.getBoundingClientRect();
        const currentPan = panRef.current;

        const worldX = (e.clientX - rect.left - currentPan.x) / scale;
        const worldY = (e.clientY - rect.top - currentPan.y) / scale;

        if (draggedItemId) {
          setCanvasItems(prev => prev.map(item => {
            if (item.id === draggedItemId) {
              return {
                ...item,
                x: Math.round(worldX - dragOffset.x),
                y: Math.round(worldY - dragOffset.y)
              };
            }
            return item;
          }));
        } else if (draggedBoardId === 'draft') {
          setDraftPos({
            x: Math.round(worldX - boardDragOffset.x),
            y: Math.round(worldY - boardDragOffset.y)
          });
        } else if (draggedBoardId) {
          setPlacedBoards(prev => prev.map(b => {
            if (b.id === draggedBoardId) {
              return {
                ...b,
                x: Math.round(worldX - boardDragOffset.x),
                y: Math.round(worldY - boardDragOffset.y)
              };
            }
            return b;
          }));
        }
      });
    };

    const handleWindowMouseUp = () => {
      setIsPanning(false);
      setDraggedItemId(null);
      setDraggedBoardId(null);
      if (animationFrameId) {
        cancelAnimationFrame(animationFrameId);
        animationFrameId = null;
      }
    };

    if (draggedItemId || draggedBoardId || isPanning) {
      window.addEventListener('mousemove', handleWindowMouseMove);
      window.addEventListener('mouseup', handleWindowMouseUp);
    }

    return () => {
      window.removeEventListener('mousemove', handleWindowMouseMove);
      window.removeEventListener('mouseup', handleWindowMouseUp);
      if (animationFrameId) {
        cancelAnimationFrame(animationFrameId);
      }
    };
  }, [draggedItemId, draggedBoardId, isPanning, dragOffset, boardDragOffset, panStart]);

  // Handle native file drop directly onto canvas
  const handleFileDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragOverCanvas(false);

    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      const files = Array.from(e.dataTransfer.files).filter(f => f.type.startsWith('image/'));
      files.forEach((file, idx) => {
        addImageFileToCanvas(file, e.clientX + (idx * 24), e.clientY + (idx * 24));
      });
    }
  };

  const addImageFileToCanvas = (file: File, clientX: number, clientY: number) => {
    const worldPos = screenToWorld(clientX, clientY);
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      // Calculate realistic display dimensions while preserving natural aspect ratio
      const maxDim = 360;
      let w = img.naturalWidth || img.width;
      let h = img.naturalHeight || img.height;
      if (w > maxDim || h > maxDim) {
        const ratio = Math.min(maxDim / w, maxDim / h);
        w = Math.round(w * ratio);
        h = Math.round(h * ratio);
      }

      const newItem: CanvasItem = {
        id: `img_${Date.now()}_${Math.random().toString(36).substr(2, 4)}`,
        type: 'image',
        x: Math.round(worldPos.x - w / 2),
        y: Math.round(worldPos.y - h / 2),
        width: w,
        height: h,
        url,
        name: file.name,
        file
      };

      setCanvasItems(prev => [...prev, newItem]);
      setSelectedItemId(newItem.id);
    };
    img.src = url;
  };

  // Synchronize all canvas images with parent for multi-image poster payload
  useEffect(() => {
    if (onCanvasImagesChange) {
      const files = canvasItems
        .filter(item => item.type === 'image' && Boolean(item.file))
        .map(item => item.file as File);
      onCanvasImagesChange(files);
    }
  }, [canvasItems, onCanvasImagesChange]);

  // Add Sticky Note
  const handleAddNote = () => {
    const worldCenter = screenToWorld(
      containerRef.current ? containerRef.current.clientWidth / 2 : 400,
      containerRef.current ? containerRef.current.clientHeight / 2 : 300
    );

    const colors = ['#dceeb1', '#c5b0f4', '#f4ecd6', '#c8e6cd', '#efd4d4'];
    const randomColor = colors[Math.floor(Math.random() * colors.length)];

    const newNote: CanvasItem = {
      id: `note_${Date.now()}`,
      type: 'note',
      x: Math.round(worldCenter.x - 100),
      y: Math.round(worldCenter.y - 80),
      width: 200,
      height: 160,
      text: 'Campaign Hook Idea: High-converting hero visual with bold headline.',
      color: randomColor
    };

    setCanvasItems(prev => [...prev, newNote]);
    setSelectedItemId(newNote.id);
  };

  // Start dragging a canvas item
  const handleItemMouseDown = (e: React.MouseEvent, item: CanvasItem) => {
    e.stopPropagation();
    if (isSpacePressed || activeTool === 'hand' || e.button === 1) return;

    setSelectedItemId(item.id);
    setDraggedItemId(item.id);
    const worldPos = screenToWorld(e.clientX, e.clientY);
    setDragOffset({
      x: worldPos.x - item.x,
      y: worldPos.y - item.y
    });
  };

  // Start dragging an artboard (or the draft card via id === 'draft')
  const handleBoardMouseDown = (
    e: React.MouseEvent,
    boardId: string,
    pos: { x: number; y: number }
  ) => {
    e.stopPropagation();
    if (isSpacePressed || activeTool === 'hand' || e.button === 1) return;

    setSelectedItemId(boardId);
    setDraggedBoardId(boardId);
    const worldPos = screenToWorld(e.clientX, e.clientY);
    setBoardDragOffset({
      x: worldPos.x - pos.x,
      y: worldPos.y - pos.y
    });
  };

  // Remove an artboard from the canvas (registry entry stays for chat use).
  const handleDismissBoard = (id: string) => {
    setDismissedBoardIds(prev => new Set(prev).add(id));
    setPlacedBoards(prev => prev.filter(b => b.id !== id));
    if (selectedItemId === id) setSelectedItemId(null);
  };

  // Delete item (canvas items only)
  const handleDeleteItem = (id: string) => {
    setCanvasItems(prev => prev.filter(item => item.id !== id));
    if (selectedItemId === id) setSelectedItemId(null);
  };

  // Reset View = Fit ALL artboards, the draft card & canvas items in view
  const handleResetView = () => {
    const boxes: { x: number; y: number; w: number; h: number }[] = [
      ...placedBoards.map(b => ({ x: b.x, y: b.y, w: b.w, h: b.h })),
      ...canvasItems.map(item => ({ x: item.x, y: item.y, w: item.width, h: item.height }))
    ];
    if (ingestData && draftPos) {
      boxes.push({ x: draftPos.x, y: draftPos.y, w: DRAFT_CARD_W, h: DRAFT_CARD_H });
    }
    if (!containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();

    if (boxes.length === 0) {
      setZoomLevel(100);
      setPan({ x: 0, y: 0 });
      return;
    }

    const minX = Math.min(...boxes.map(b => b.x));
    const minY = Math.min(...boxes.map(b => b.y));
    const maxX = Math.max(...boxes.map(b => b.x + b.w));
    const maxY = Math.max(...boxes.map(b => b.y + b.h));

    const padding = 60;
    const contentW = maxX - minX + padding * 2;
    const contentH = maxY - minY + padding * 2;

    const fitZoom = Math.min(250, Math.max(25, Math.round(
      Math.min(rect.width / contentW, rect.height / contentH) * 100
    )));
    const scale = fitZoom / 100;

    setZoomLevel(fitZoom);
    setPan({
      x: rect.width / 2 - (minX + (maxX - minX) / 2) * scale,
      y: rect.height / 2 - (minY + (maxY - minY) / 2) * scale
    });
  };

  return (
    <div
      ref={containerRef}
      onMouseDown={handleMouseDown}
      onDragOver={(e) => { e.preventDefault(); setIsDragOverCanvas(true); }}
      onDragLeave={() => setIsDragOverCanvas(false)}
      onDrop={handleFileDrop}
      className={`flex-1 relative overflow-hidden outline-none ${
        isSpacePressed || activeTool === 'hand'
          ? (isPanning ? 'cursor-grabbing' : 'cursor-grab')
          : 'cursor-default'
      }`}
      style={{
        backgroundColor: 'var(--cleo-canvas)',
        backgroundImage: 'radial-gradient(rgba(0, 0, 0, 0.08) 1px, transparent 1px)',
        backgroundPosition: `${pan.x}px ${pan.y}px`,
        backgroundSize: `${24 * (zoomLevel / 100)}px ${24 * (zoomLevel / 100)}px`,
        touchAction: 'none',
        overscrollBehavior: 'contain'
      }}
    >
      {/* Drag Over Overlay Alert */}
      {isDragOverCanvas && (
        <div className="absolute inset-0 z-50 bg-[var(--cleo-primary)]/[0.06] border-2 border-dashed border-[var(--cleo-primary)] backdrop-blur-[2px] flex flex-col items-center justify-center pointer-events-none transition-all">
          <div className="p-5 rounded-[24px] bg-[var(--cleo-canvas)]/95 border border-[var(--cleo-hairline)] shadow-sm flex flex-col items-center space-y-2">
            <Upload className="w-7 h-7 text-[var(--cleo-ink)]" />
            <h3 className="text-sm font-semibold text-[var(--cleo-ink)]">Drop Photo Anywhere on Canvas</h3>
            <p className="text-xs text-black/60">
              Places asset directly into your dynamic workspace.
            </p>
          </div>
        </div>
      )}

      {/* Top Floating Canvas HUD */}
      <div className="absolute top-3 left-3 right-3 flex items-center justify-between z-30 pointer-events-none">
        {/* Workspace Tag — reflects the DRAFT format only; every placed
            artboard carries its own frozen ratio label. */}
        <div className="flex items-center space-x-1.5 pointer-events-auto">
          <div className="flex items-center space-x-1.5 px-2.5 py-1 rounded-[50px] bg-[var(--cleo-canvas)]/95 border border-[var(--cleo-hairline)] backdrop-blur-md text-[11px] font-mono text-black/60 shadow-sm">
            <span className="text-[var(--cleo-ink)] font-bold">#</span>
            <span className="text-[var(--cleo-ink)] font-medium">{res.name}</span>
            <span className="text-black/45">({res.w} × {res.h})</span>
          </div>

          {placedBoards.length > 0 && (
            <div className="px-2 py-1 rounded-[50px] text-[10px] font-mono bg-[var(--cleo-surface-soft)] text-[var(--cleo-success)] border border-[var(--cleo-hairline)] shadow-sm">
              {placedBoards.length} Poster{placedBoards.length > 1 ? 's' : ''} on canvas
            </div>
          )}
        </div>
      </div>

      {/* World Transform Container */}
      <div
        className="absolute inset-0 origin-top-left pointer-events-none"
        style={{
          transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoomLevel / 100})`
        }}
      >
        {/* 1. GENERATED POSTER ARTBOARDS — immutable artifacts. Each run is
            its own frame; left-panel edits never re-aim what's inside. */}
        {placedBoards.map((board) => {
          const boardRes = aspectResolutions[board.ratio] || { w: 1080, h: 1080, name: board.ratio };
          const isSelected = selectedItemId === board.id;
          return (
            <div
              key={board.id}
              className="absolute pointer-events-auto select-none group"
              style={{
                transform: `translate(${board.x}px, ${board.y}px)`,
                willChange: 'transform'
              }}
              onClick={(e) => { e.stopPropagation(); setSelectedItemId(board.id); }}
            >
              {/* Artboard Frame Header (Figma style, draggable) */}
              <div
                onMouseDown={(e) => handleBoardMouseDown(e, board.id, board)}
                className="flex items-center justify-between py-1 px-1 -mt-7 cursor-grab active:cursor-grabbing text-[11px] font-mono text-black/60 hover:text-[var(--cleo-ink)] group"
              >
                <div className="flex items-center space-x-1.5 min-w-0">
                  <span className="text-[var(--cleo-ink)] font-bold shrink-0">#</span>
                  {editingBoardId === board.id ? (
                    <input
                      ref={boardNameInputRef}
                      value={boardNameDraft}
                      onChange={(e) => setBoardNameDraft(e.target.value)}
                      onBlur={commitBoardRename}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") commitBoardRename();
                        if (e.key === "Escape") setEditingBoardId(null);
                      }}
                      onMouseDown={(e) => e.stopPropagation()} // keep rename free of frame-dragging
                      onClick={(e) => e.stopPropagation()}
                      className="max-w-[200px] px-1 py-0 rounded-[4px] text-[11px] font-mono font-semibold text-[var(--cleo-ink)] bg-[var(--cleo-canvas)] border border-[var(--cleo-primary)] focus:outline-none"
                    />
                  ) : (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setEditingBoardId(board.id);
                        setBoardNameDraft(board.name);
                      }}
                      onMouseDown={(e) => e.stopPropagation()} // click-to-rename, not frame-drag
                      className="font-semibold text-[var(--cleo-ink)] truncate hover:underline cursor-pointer"
                      title="Click to rename"
                    >
                      {board.name}
                    </button>
                  )}
                  <span className="text-black/45 shrink-0">({boardRes.w} × {boardRes.h})</span>
                  {board.prompt && (
                    <span className="ml-1 px-1.5 py-0.5 rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] font-mono text-[8px] flex items-center gap-1 shadow-sm shrink-0">
                      <Sparkles className="w-2 h-2 text-[#fbbf24]" /> AI
                    </span>
                  )}
                  {onSelectPoster && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelectPoster(board.id);
                      }}
                      onMouseDown={(e) => e.stopPropagation()}
                      className={`ml-1.5 px-2 py-0.5 rounded-[50px] font-mono text-[8px] font-medium transition-all cursor-pointer shrink-0 ${
                        board.id === referencePosterId
                          ? "bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] ring-1 ring-[var(--cleo-primary)] shadow-xs"
                          : "bg-white/90 border border-[var(--cleo-hairline)] text-black/60 hover:text-[var(--cleo-ink)] hover:border-[var(--cleo-primary)]"
                      }`}
                      title={
                        board.id === referencePosterId
                          ? "Active poster reference in chat — click to toggle"
                          : "Refer this poster in chat"
                      }
                    >
                      {board.id === referencePosterId ? "● Active in Chat" : "Refer in Chat"}
                    </button>
                  )}
                </div>
                <div className="opacity-0 group-hover:opacity-100 flex items-center space-x-1 text-[10px] text-[var(--cleo-ink)] shrink-0 ml-2">
                  <Move className="w-3 h-3" />
                  <span>Drag frame</span>
                </div>
              </div>

              {/* Artboard Body */}
              <div className={`relative rounded-[24px] overflow-hidden bg-[var(--cleo-surface-soft)] shadow-sm border border-[var(--cleo-hairline)] ${
                isSelected ? 'studio-selection-box' : ''
              }`}>
                {isSelected && (
                  <>
                    <div className="studio-handle -top-[4px] -left-[4px]" />
                    <div className="studio-handle -top-[4px] -right-[4px]" />
                    <div className="studio-handle -bottom-[4px] -left-[4px]" />
                    <div className="studio-handle -bottom-[4px] -right-[4px]" />
                  </>
                )}

                {/* Showcase ONLY the final generated poster */}
                <img
                  src={board.url}
                  alt={`Poster ${board.ratio}`}
                  style={{ width: `${board.w}px`, height: `${board.h}px` }}
                  className="w-full h-full object-cover block select-none pointer-events-none rounded-[24px]"
                  draggable={false}
                />

                {/* Hover remove — canvas-only dismiss */}
                <button
                  onClick={(e) => { e.stopPropagation(); handleDismissBoard(board.id); }}
                  className="absolute -top-2.5 -right-2.5 w-6 h-6 rounded-full bg-[var(--cleo-canvas)]/95 hover:bg-[var(--studio-danger)] text-black/60 hover:text-white border border-[var(--cleo-hairline)] shadow-sm flex items-center justify-center opacity-0 group-hover:opacity-100 hover:opacity-100 transition-all cursor-pointer z-20 scale-90 hover:scale-100"
                  title="Remove poster from canvas"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            </div>
          );
        })}

        {/* 2. PRE-GENERATION DRAFT CARD — reactive to ingest on purpose: it
            shows the brief that shapes the NEXT run, never an existing poster. */}
        {ingestData && draftPos && (
          <div
            className="absolute pointer-events-auto select-none"
            style={{
              transform: `translate(${draftPos.x}px, ${draftPos.y}px)`,
              willChange: 'transform'
            }}
            onClick={(e) => { e.stopPropagation(); setSelectedItemId('draft'); }}
          >
            <div
              onMouseDown={(e) => handleBoardMouseDown(e, 'draft', draftPos)}
              className="flex items-center justify-between py-1 px-1 -mt-7 cursor-grab active:cursor-grabbing text-[11px] font-mono text-black/60 hover:text-[var(--cleo-ink)] group"
            >
              <div className="flex items-center space-x-1.5">
                <span className="text-[var(--cleo-ink)] font-bold">#</span>
                <span className="font-semibold text-[var(--cleo-ink)]">Draft Brief</span>
                <span className="text-black/45">({res.name})</span>
              </div>
              <div className="opacity-0 group-hover:opacity-100 flex items-center space-x-1 text-[10px] text-[var(--cleo-ink)]">
                <Move className="w-3 h-3" />
                <span>Drag frame</span>
              </div>
            </div>

            <div className="w-[480px] h-[480px] bg-[var(--cleo-surface-soft)] p-6 flex flex-col justify-between relative border border-[var(--cleo-hairline)] rounded-[24px]">
              {/* Background Tint from palette */}
              <div
                className="absolute inset-0 opacity-10 pointer-events-none rounded-[24px]"
                style={{
                  backgroundColor: ingestData.palette_data?.dominant_hex || '#dceeb1'
                }}
              />

              <div className="z-10 flex items-center justify-between">
                <span className="px-2 py-0.5 rounded-[6px] bg-[#e7f4ec] text-[var(--cleo-success)] font-mono text-[10px] font-semibold border border-[#bfe3cb]">
                  INGESTION READY
                </span>
                <span className="text-[10px] font-mono text-black/45">
                  GAZE: {ingestData.product_bbox?.gaze_direction?.toUpperCase() || 'RIGHT'}
                </span>
              </div>

              {/* Hero Cutout Preview */}
              <div className="z-10 flex-1 flex flex-col items-center justify-center p-4">
                <img
                  src={ingestData.clean_image_url}
                  alt="Cutout Preview"
                  className="max-h-56 max-w-full object-contain drop-shadow-md"
                />
                <h3 className="mt-4 text-base font-semibold text-[var(--cleo-ink)] text-center">
                  {ingestData.product_name}
                </h3>
                {ingestData.offer_objective && (
                  <p className="text-xs text-[var(--cleo-ink)] font-medium text-center mt-1 flex items-center justify-center gap-1">
                    <Target className="w-3.5 h-3.5 inline" />
                    <span>{ingestData.offer_objective}</span>
                  </p>
                )}
              </div>

              <div className="z-10 flex items-center justify-between pt-3 border-t border-[var(--cleo-hairline)]">
                <div className="flex items-center space-x-1.5">
                  {ingestData.palette_data?.palette?.map((hex: string, i: number) => (
                    <div
                      key={i}
                      className="w-4 h-4 rounded-full border border-black/10 shadow-sm"
                      style={{ backgroundColor: hex }}
                    />
                  ))}
                </div>

                {onGenerateAd && (
                  <button
                    onClick={onGenerateAd}
                    disabled={adGenerating}
                    className="px-3.5 py-1.5 rounded-[50px] bg-[var(--cleo-primary)] hover:bg-[#1a1a1a] text-[var(--cleo-on-primary)] font-medium text-xs flex items-center space-x-1.5 transition-all cursor-pointer shadow-sm active:scale-95 disabled:opacity-50"
                  >
                    <Sparkles className="w-3.5 h-3.5" />
                    <span>{adGenerating ? 'Generating...' : 'Generate New Poster'}</span>
                  </button>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Empty Canvas Friendly Welcome Hint (Non-intrusive) */}
        {placedBoards.length === 0 && !ingestData && canvasItems.length === 0 && (
          <div
            className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 flex flex-col items-center justify-center p-8 rounded-[24px] border border-dashed border-[var(--cleo-hairline)] bg-[var(--cleo-surface-soft)]/60 backdrop-blur-[1px] text-center space-y-3 pointer-events-auto cursor-pointer hover:border-[var(--cleo-primary)] transition-colors group"
            onClick={() => fileInputRef.current?.click()}
          >
            <div className="w-12 h-12 rounded-[16px] bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)] flex items-center justify-center text-black/40 group-hover:text-[var(--cleo-primary)] group-hover:scale-105 transition-all shadow-sm">
              <Upload className="w-6 h-6" />
            </div>
            <div>
              <p className="text-sm font-semibold text-[var(--cleo-ink)] transition-colors">
                Drop your product photos here
              </p>
              <p className="text-xs text-black/45 mt-0.5">
                or click to browse • drag & move freely on canvas
              </p>
            </div>
          </div>
        )}

        {/* 3. DYNAMIC CANVAS ITEMS (IMAGES & NOTES) */}
        {canvasItems.map(item => {
          const isSelected = selectedItemId === item.id;

          if (item.type === 'image') {
            return (
              <div
                key={item.id}
                onMouseDown={(e) => handleItemMouseDown(e, item)}
                className="absolute pointer-events-auto group select-none cursor-grab active:cursor-grabbing"
                style={{
                  transform: `translate(${item.x}px, ${item.y}px)`,
                  width: `${item.width}px`,
                  height: `${item.height}px`,
                  willChange: 'transform'
                }}
              >
                {/* Showcase only image - no weird borders, backgrounds, headers, or footers */}
                <img
                  src={item.url}
                  alt={item.name || 'Canvas Image'}
                  className="w-full h-full object-contain pointer-events-none select-none block"
                  draggable={false}
                />

                {/* Subtle hover delete button */}
                <button
                  onClick={(e) => { e.stopPropagation(); handleDeleteItem(item.id); }}
                  className="absolute -top-2.5 -right-2.5 w-6 h-6 rounded-full bg-[var(--cleo-canvas)]/95 hover:bg-[var(--studio-danger)] text-black/60 hover:text-white border border-[var(--cleo-hairline)] shadow-sm flex items-center justify-center opacity-0 group-hover:opacity-100 transition-all cursor-pointer z-20 scale-90 hover:scale-100"
                  title="Remove image from canvas"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            );
          }

          if (item.type === 'note') {
            return (
              <div
                key={item.id}
                onMouseDown={(e) => handleItemMouseDown(e, item)}
                className={`absolute pointer-events-auto rounded-[16px] p-3 shadow-md cursor-grab active:cursor-grabbing border ${
                  isSelected ? 'ring-2 ring-[var(--cleo-primary)] border-black/30' : 'border-black/20'
                }`}
                style={{
                  transform: `translate(${item.x}px, ${item.y}px)`,
                  width: `${item.width}px`,
                  minHeight: `${item.height}px`,
                  backgroundColor: item.color || '#dceeb1',
                  willChange: 'transform'
                }}
              >
                <div className="flex items-center justify-between mb-2">
                  <div className="flex items-center space-x-1 text-[#141414] font-bold text-[10px]">
                    <StickyNote className="w-3 h-3" />
                    <span>Creative Brief Note</span>
                  </div>
                  <button
                    onClick={(e) => { e.stopPropagation(); handleDeleteItem(item.id); }}
                    className="p-0.5 rounded text-[#141414]/60 hover:text-black transition-colors"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                </div>
                <textarea
                  value={item.text}
                  onChange={(e) => {
                    const newText = e.target.value;
                    setCanvasItems(prev => prev.map(n => n.id === item.id ? { ...n, text: newText } : n));
                  }}
                  onMouseDown={(e) => e.stopPropagation()}
                  className="w-full bg-transparent text-[#141414] text-xs font-medium resize-none outline-none leading-relaxed"
                  rows={4}
                />
              </div>
            );
          }

          return null;
        })}
      </div>

      {/* Hidden File Input for Add Image button */}
      <input
        type="file"
        ref={fileInputRef}
        accept="image/*"
        multiple
        className="hidden"
        onChange={(e) => {
          if (e.target.files && e.target.files.length > 0) {
            const files = Array.from(e.target.files);
            const centerX = containerRef.current ? containerRef.current.clientWidth / 2 : 400;
            const centerY = containerRef.current ? containerRef.current.clientHeight / 2 : 300;
            files.forEach((file, idx) => {
              addImageFileToCanvas(file, centerX + (idx * 24), centerY + (idx * 24));
            });
          }
        }}
      />

      {/* Bottom Floating Toolbar */}
      <div className="absolute bottom-4 left-1/2 -translate-x-1/2 z-30 flex items-center space-x-1 p-1 rounded-[16px] studio-toolbar">
        {/* Tool Selectors */}
        <button
          onClick={() => setActiveTool('select')}
          className={`p-2 rounded-[8px] transition-all cursor-pointer ${
            activeTool === 'select'
              ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)]'
              : 'text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)]'
          }`}
          title="Select / Move Tool (V)"
        >
          <MousePointer2 className="w-4 h-4" />
        </button>

        <button
          onClick={() => setActiveTool('hand')}
          className={`p-2 rounded-[8px] transition-all cursor-pointer ${
            activeTool === 'hand'
              ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)]'
              : 'text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)]'
          }`}
          title="Hand / Pan Tool (H) or hold Spacebar"
        >
          <Hand className="w-4 h-4" />
        </button>

        <div className="h-4 w-[1px] bg-[var(--cleo-hairline)]" />

        {/* Add Image File to Canvas */}
        <button
          onClick={() => fileInputRef.current?.click()}
          className="p-2 rounded-[8px] text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Add / Drop Image onto Canvas"
        >
          <Upload className="w-4 h-4" />
        </button>

        {/* Add Sticky Note */}
        <button
          onClick={handleAddNote}
          className="p-2 rounded-[8px] text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Add Sticky Note"
        >
          <StickyNote className="w-4 h-4" />
        </button>

        <div className="h-4 w-[1px] bg-[var(--cleo-hairline)]" />

        {/* Zoom Controls */}
        <button
          onClick={() => setZoomLevel(Math.max(25, zoomLevel - 15))}
          className="p-1.5 rounded-[8px] text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Zoom Out (-)"
        >
          <ZoomOut className="w-3.5 h-3.5" />
        </button>

        <button
          onClick={() => setZoomLevel(100)}
          className="px-2 py-1 rounded-[6px] text-[11px] font-mono text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Reset Zoom to 100% (0)"
        >
          {zoomLevel}%
        </button>

        <button
          onClick={() => setZoomLevel(Math.min(250, zoomLevel + 15))}
          className="p-1.5 rounded-[8px] text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Zoom In (+)"
        >
          <ZoomIn className="w-3.5 h-3.5" />
        </button>

        {/* Fit View Button */}
        <button
          onClick={handleResetView}
          className="p-1.5 rounded-[8px] text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Fit all posters in view"
        >
          <Maximize2 className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Mini Help HUD */}
      <div className="absolute bottom-4 right-4 z-20 pointer-events-none hidden md:flex items-center space-x-2 text-[10px] text-black/45 font-mono bg-[var(--cleo-canvas)]/95 backdrop-blur-sm px-2.5 py-1 rounded-[8px] border border-[var(--cleo-hairline)]">
        <span>Space to Pan</span>
        <span>•</span>
        <span>Ctrl + Wheel to Zoom</span>
        <span>•</span>
        <span>{Math.round(pan.x)}, {Math.round(pan.y)}</span>
      </div>
    </div>
  );
};

export default InteractiveCanvas;
