import React, { useState, useRef, useEffect, useCallback } from 'react';
import {
  MousePointer2,
  Hand,
  ZoomIn,
  ZoomOut,
  Upload,
  StickyNote,
  Maximize2,
} from 'lucide-react';
import type { PosterEntry } from './agent/agentTypes';
import type { IngestData } from '../types/studio';
import {
  ASPECT_RESOLUTIONS,
  DRAFT_CARD_H,
  DRAFT_CARD_W,
  artboardDisplaySize,
  findFreeSpot,
  overlapsAny,
  type CanvasItem,
  type PlacedArtboard,
} from './canvas/canvasGeometry';
import { ArtboardCard } from './canvas/ArtboardCard';
import { CanvasItemNode, DraftBriefCard } from './canvas/DraftBriefCard';

export type { CanvasItem };

interface InteractiveCanvasProps {
  artboards: PosterEntry[];
  activeAspect: string;
  ingestData?: IngestData | null;
  onCanvasImagesChange?: (files: File[]) => void;
  onGenerateAd?: () => void;
  adGenerating?: boolean;
  onRenameBoard?: (id: string, name: string) => void;
  referencePosterId?: string | null;
  onSelectPoster?: (id: string) => void;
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

  const [editingBoardId, setEditingBoardId] = useState<string | null>(null);
  const [boardNameDraft, setBoardNameDraft] = useState<string>('');
  const boardNameInputRef = useRef<HTMLInputElement>(null);

  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [zoomLevel, setZoomLevel] = useState<number>(100);
  const [activeTool, setActiveTool] = useState<'select' | 'hand'>('select');
  const [isSpacePressed, setIsSpacePressed] = useState<boolean>(false);
  const [isPanning, setIsPanning] = useState<boolean>(false);
  const [panStart, setPanStart] = useState<{ x: number; y: number }>({ x: 0, y: 0 });

  const [canvasItems, setCanvasItems] = useState<CanvasItem[]>([]);
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null);
  const [draggedItemId, setDraggedItemId] = useState<string | null>(null);
  const [dragOffset, setDragOffset] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [isDragOverCanvas, setIsDragOverCanvas] = useState<boolean>(false);

  const [placedBoards, setPlacedBoards] = useState<PlacedArtboard[]>([]);
  const dismissedBoardIdsRef = useRef<Set<string>>(new Set());
  const [draggedBoardId, setDraggedBoardId] = useState<string | null>(null);
  const [boardDragOffset, setBoardDragOffset] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [draftPos, setDraftPos] = useState<{ x: number; y: number } | null>(null);

  const placedBoardsRef = useRef(placedBoards);
  const canvasItemsRef = useRef(canvasItems);
  const panRef = useRef(pan);
  const zoomRef = useRef(zoomLevel);

  useEffect(() => {
    placedBoardsRef.current = placedBoards;
    canvasItemsRef.current = canvasItems;
    panRef.current = pan;
    zoomRef.current = zoomLevel;
  }, [placedBoards, canvasItems, pan, zoomLevel]);

  const res = ASPECT_RESOLUTIONS[activeAspect] || { w: 1080, h: 1080, name: 'Artboard' };

  // Sync artboards registry -> placed boards, preserving user-dragged coordinates.
  useEffect(() => {
    const dismissed = dismissedBoardIdsRef.current;
    setPlacedBoards((prev) => {
      const live = new Map<string, PlacedArtboard>();
      for (const p of prev) {
        if (!dismissed.has(p.id)) live.set(p.id, p);
      }

      const obstacles = [
        ...(ingestData && draftPos
          ? [{ x: draftPos.x, y: draftPos.y, w: DRAFT_CARD_W, h: DRAFT_CARD_H }]
          : []),
        ...canvasItems.map((item) => ({ x: item.x, y: item.y, w: item.width, h: item.height })),
      ];

      let changed = false;
      const next: PlacedArtboard[] = [];

      for (const a of artboards) {
        if (!a.url || dismissed.has(a.id)) continue;
        const existing = live.get(a.id);
        if (existing) {
          live.delete(a.id);
          if (
            existing.url !== a.url ||
            existing.name !== a.name ||
            (existing.prompt || '') !== (a.image_prompt || '')
          ) {
            next.push({ ...existing, url: a.url, name: a.name, prompt: a.image_prompt || '' });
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
            h: size.h,
          });
          changed = true;
        }
      }
      if (live.size > 0) changed = true;
      return changed ? next : prev;
    });
  }, [artboards, draftPos, canvasItems, ingestData]);

  // Place Draft Brief card on initial mount without colliding with existing items.
  useEffect(() => {
    if (draftPos || !containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    const wanted = {
      x: Math.max(40, rect.width / 2 - 480),
      y: Math.max(30, rect.height / 2 - 480),
    };
    const occupied = [
      ...placedBoardsRef.current.map((b) => ({ x: b.x, y: b.y, w: b.w, h: b.h })),
      ...canvasItemsRef.current.map((i) => ({ x: i.x, y: i.y, w: i.width, h: i.height })),
    ];
    const covered = overlapsAny({ ...wanted, w: DRAFT_CARD_W, h: DRAFT_CARD_H }, occupied);
    setDraftPos(covered ? findFreeSpot({ w: DRAFT_CARD_W, h: DRAFT_CARD_H }, occupied) : wanted);
  }, [draftPos]);

  const commitBoardRename = useCallback(() => {
    if (editingBoardId) {
      const trimmed = boardNameDraft.trim();
      const current = placedBoardsRef.current.find((b) => b.id === editingBoardId)?.name;
      if (trimmed && trimmed !== current) {
        onRenameBoard?.(editingBoardId, trimmed);
      }
    }
    setEditingBoardId(null);
  }, [editingBoardId, boardNameDraft, onRenameBoard]);

  useEffect(() => {
    if (!editingBoardId) return;
    boardNameInputRef.current?.focus();
    boardNameInputRef.current?.select();
  }, [editingBoardId]);

  const knownBoardIdsRef = useRef<Set<string>>(new Set());
  const centerOnBoard = useCallback((board: PlacedArtboard) => {
    if (!containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    setPan({
      x: rect.width / 2 - (board.x + board.w / 2),
      y: rect.height / 2 - (board.y + board.h / 2),
    });
  }, []);

  useEffect(() => {
    if (placedBoards.length === 0) return;
    const newest = placedBoards.filter((b) => !knownBoardIdsRef.current.has(b.id));
    for (const b of placedBoards) knownBoardIdsRef.current.add(b.id);
    if (newest.length > 0) centerOnBoard(newest[newest.length - 1]);
  }, [placedBoards, centerOnBoard]);

  // Keyboard shortcuts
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
        setZoomLevel((z) => Math.min(250, z + 15));
      } else if (e.key === '-' || e.key === '_') {
        if (e.ctrlKey || e.metaKey) e.preventDefault();
        setZoomLevel((z) => Math.max(25, z - 15));
      } else if (e.key === '0') {
        if (e.ctrlKey || e.metaKey) e.preventDefault();
        setZoomLevel(100);
      } else if ((e.key === 'Delete' || e.key === 'Backspace') && selectedItemId && selectedItemId !== 'draft') {
        if (placedBoards.some((b) => b.id === selectedItemId)) {
          dismissedBoardIdsRef.current.add(selectedItemId);
          setPlacedBoards((prev) => prev.filter((b) => b.id !== selectedItemId));
        } else {
          setCanvasItems((prev) => prev.filter((item) => item.id !== selectedItemId));
        }
        setSelectedItemId(null);
      }
    };

    const handleKeyUp = (e: KeyboardEvent) => {
      if (e.code === 'Space') setIsSpacePressed(false);
    };

    window.addEventListener('keydown', handleKeyDown);
    window.addEventListener('keyup', handleKeyUp);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      window.removeEventListener('keyup', handleKeyUp);
    };
  }, [selectedItemId, placedBoards]);

  const screenToWorld = useCallback(
    (clientX: number, clientY: number) => {
      if (!containerRef.current) return { x: 0, y: 0 };
      const rect = containerRef.current.getBoundingClientRect();
      const scale = zoomLevel / 100;
      return {
        x: (clientX - rect.left - pan.x) / scale,
        y: (clientY - rect.top - pan.y) / scale,
      };
    },
    [pan, zoomLevel]
  );

  // Non-passive wheel zoom/pan listener
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      e.stopPropagation();

      const currentZoom = zoomRef.current;
      const currentPan = panRef.current;
      const rect = container.getBoundingClientRect();
      const mouseX = e.clientX - rect.left;
      const mouseY = e.clientY - rect.top;

      if (e.ctrlKey || e.metaKey) {
        const zoomFactor = -e.deltaY > 0 ? 1.08 : 0.92;
        const newZoom = Math.max(25, Math.min(250, Math.round(currentZoom * zoomFactor)));
        if (newZoom !== currentZoom) {
          const ratio = newZoom / currentZoom;
          setZoomLevel(newZoom);
          setPan({
            x: mouseX - (mouseX - currentPan.x) * ratio,
            y: mouseY - (mouseY - currentPan.y) * ratio,
          });
        }
      } else if (e.shiftKey) {
        setPan((p) => ({ ...p, x: p.x - e.deltaY * 0.8 }));
      } else {
        setPan((p) => ({ x: p.x - e.deltaX * 0.8, y: p.y - e.deltaY * 0.8 }));
      }
    };

    const preventGesture = (e: Event) => e.preventDefault();
    container.addEventListener('wheel', onWheel, { passive: false });
    container.addEventListener('gesturestart', preventGesture, { passive: false });
    container.addEventListener('gesturechange', preventGesture, { passive: false });
    container.addEventListener('gestureend', preventGesture, { passive: false });

    return () => {
      container.removeEventListener('wheel', onWheel);
      container.removeEventListener('gesturestart', preventGesture);
      container.removeEventListener('gesturechange', preventGesture);
      container.removeEventListener('gestureend', preventGesture);
    };
  }, []);

  const handleMouseDown = (e: React.MouseEvent) => {
    if (isSpacePressed || activeTool === 'hand' || e.button === 1) {
      setIsPanning(true);
      setPanStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
      return;
    }
    if (e.target === containerRef.current) {
      setSelectedItemId(null);
    }
  };

  useEffect(() => {
    if (!draggedItemId && !draggedBoardId && !isPanning) return;
    let frameId: number | null = null;

    const onMove = (e: MouseEvent) => {
      if (isPanning) {
        setPan({ x: e.clientX - panStart.x, y: e.clientY - panStart.y });
        return;
      }
      if (frameId !== null) return;
      frameId = requestAnimationFrame(() => {
        frameId = null;
        const container = containerRef.current;
        if (!container) return;
        const rect = container.getBoundingClientRect();
        const scale = zoomRef.current / 100;
        const worldX = (e.clientX - rect.left - panRef.current.x) / scale;
        const worldY = (e.clientY - rect.top - panRef.current.y) / scale;

        if (draggedItemId) {
          const x = Math.round(worldX - dragOffset.x);
          const y = Math.round(worldY - dragOffset.y);
          setCanvasItems((prev) => prev.map((item) => (item.id === draggedItemId ? { ...item, x, y } : item)));
        } else if (draggedBoardId === 'draft') {
          setDraftPos({ x: Math.round(worldX - boardDragOffset.x), y: Math.round(worldY - boardDragOffset.y) });
        } else if (draggedBoardId) {
          const x = Math.round(worldX - boardDragOffset.x);
          const y = Math.round(worldY - boardDragOffset.y);
          setPlacedBoards((prev) => prev.map((b) => (b.id === draggedBoardId ? { ...b, x, y } : b)));
        }
      });
    };

    const onUp = () => {
      setIsPanning(false);
      setDraggedItemId(null);
      setDraggedBoardId(null);
      if (frameId !== null) {
        cancelAnimationFrame(frameId);
        frameId = null;
      }
    };

    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
      if (frameId !== null) cancelAnimationFrame(frameId);
    };
  }, [draggedItemId, draggedBoardId, isPanning, dragOffset, boardDragOffset, panStart]);

  const addImageFileToCanvas = (file: File, clientX: number, clientY: number) => {
    const worldPos = screenToWorld(clientX, clientY);
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      const maxDim = 360;
      let w = img.naturalWidth || img.width;
      let h = img.naturalHeight || img.height;
      if (w > maxDim || h > maxDim) {
        const ratio = Math.min(maxDim / w, maxDim / h);
        w = Math.round(w * ratio);
        h = Math.round(h * ratio);
      }
      const newItem: CanvasItem = {
        id: `img_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        type: 'image',
        x: Math.round(worldPos.x - w / 2),
        y: Math.round(worldPos.y - h / 2),
        width: w,
        height: h,
        url,
        name: file.name,
        file,
      };
      setCanvasItems((prev) => [...prev, newItem]);
      setSelectedItemId(newItem.id);
    };
    img.src = url;
  };

  const handleFileDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragOverCanvas(false);
    const files = Array.from(e.dataTransfer.files || []).filter((f) => f.type.startsWith('image/'));
    files.forEach((file, idx) => addImageFileToCanvas(file, e.clientX + idx * 24, e.clientY + idx * 24));
  };

  useEffect(() => {
    if (!onCanvasImagesChange) return;
    const files = canvasItems
      .filter((item): item is CanvasItem & { file: File } => item.type === 'image' && Boolean(item.file))
      .map((item) => item.file);
    onCanvasImagesChange(files);
  }, [canvasItems, onCanvasImagesChange]);

  const handleAddNote = () => {
    const worldCenter = screenToWorld(
      containerRef.current ? containerRef.current.clientWidth / 2 : 400,
      containerRef.current ? containerRef.current.clientHeight / 2 : 300
    );
    const colors = ['#dceeb1', '#c5b0f4', '#f4ecd6', '#c8e6cd', '#efd4d4'];
    const newNote: CanvasItem = {
      id: `note_${Date.now()}`,
      type: 'note',
      x: Math.round(worldCenter.x - 100),
      y: Math.round(worldCenter.y - 80),
      width: 200,
      height: 160,
      text: 'Campaign Hook Idea: High-converting hero visual with bold headline.',
      color: colors[Math.floor(Math.random() * colors.length)],
    };
    setCanvasItems((prev) => [...prev, newNote]);
    setSelectedItemId(newNote.id);
  };

  const handleItemMouseDown = (e: React.MouseEvent, item: CanvasItem) => {
    e.stopPropagation();
    if (isSpacePressed || activeTool === 'hand' || e.button === 1) return;
    setSelectedItemId(item.id);
    setDraggedItemId(item.id);
    const worldPos = screenToWorld(e.clientX, e.clientY);
    setDragOffset({ x: worldPos.x - item.x, y: worldPos.y - item.y });
  };

  const handleBoardMouseDown = (e: React.MouseEvent, boardId: string, pos: { x: number; y: number }) => {
    e.stopPropagation();
    if (isSpacePressed || activeTool === 'hand' || e.button === 1) return;
    setSelectedItemId(boardId);
    setDraggedBoardId(boardId);
    const worldPos = screenToWorld(e.clientX, e.clientY);
    setBoardDragOffset({ x: worldPos.x - pos.x, y: worldPos.y - pos.y });
  };

  const handleDismissBoard = (id: string) => {
    dismissedBoardIdsRef.current.add(id);
    setPlacedBoards((prev) => prev.filter((b) => b.id !== id));
    if (selectedItemId === id) setSelectedItemId(null);
  };

  const handleDeleteItem = (id: string) => {
    setCanvasItems((prev) => prev.filter((item) => item.id !== id));
    if (selectedItemId === id) setSelectedItemId(null);
  };

  const handleResetView = () => {
    const boxes = [
      ...placedBoards.map((b) => ({ x: b.x, y: b.y, w: b.w, h: b.h })),
      ...canvasItems.map((item) => ({ x: item.x, y: item.y, w: item.width, h: item.height })),
      ...(ingestData && draftPos ? [{ x: draftPos.x, y: draftPos.y, w: DRAFT_CARD_W, h: DRAFT_CARD_H }] : []),
    ];
    if (!containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    if (boxes.length === 0) {
      setZoomLevel(100);
      setPan({ x: 0, y: 0 });
      return;
    }

    const minX = Math.min(...boxes.map((b) => b.x));
    const minY = Math.min(...boxes.map((b) => b.y));
    const maxX = Math.max(...boxes.map((b) => b.x + b.w));
    const maxY = Math.max(...boxes.map((b) => b.y + b.h));
    const padding = 60;
    const contentW = maxX - minX + padding * 2;
    const contentH = maxY - minY + padding * 2;
    const fitZoom = Math.min(250, Math.max(25, Math.round(Math.min(rect.width / contentW, rect.height / contentH) * 100)));
    const scale = fitZoom / 100;

    setZoomLevel(fitZoom);
    setPan({
      x: rect.width / 2 - (minX + (maxX - minX) / 2) * scale,
      y: rect.height / 2 - (minY + (maxY - minY) / 2) * scale,
    });
  };

  return (
    <div
      ref={containerRef}
      onMouseDown={handleMouseDown}
      onDragOver={(e) => {
        e.preventDefault();
        setIsDragOverCanvas(true);
      }}
      onDragLeave={() => setIsDragOverCanvas(false)}
      onDrop={handleFileDrop}
      className={`flex-1 relative overflow-hidden outline-none ${
        isSpacePressed || activeTool === 'hand' ? (isPanning ? 'cursor-grabbing' : 'cursor-grab') : 'cursor-default'
      }`}
      style={{
        backgroundColor: 'var(--cleo-canvas)',
        backgroundImage: 'radial-gradient(rgba(0, 0, 0, 0.08) 1px, transparent 1px)',
        backgroundPosition: `${pan.x}px ${pan.y}px`,
        backgroundSize: `${24 * (zoomLevel / 100)}px ${24 * (zoomLevel / 100)}px`,
        touchAction: 'none',
        overscrollBehavior: 'contain',
      }}
    >
      {isDragOverCanvas && (
        <div className="absolute inset-0 z-50 bg-[var(--cleo-primary)]/[0.06] border-2 border-dashed border-[var(--cleo-primary)] backdrop-blur-[2px] flex flex-col items-center justify-center pointer-events-none transition-all">
          <div className="p-5 rounded-[24px] bg-[var(--cleo-canvas)]/95 border border-[var(--cleo-hairline)] shadow-sm flex flex-col items-center space-y-2">
            <Upload className="w-7 h-7 text-[var(--cleo-ink)]" />
            <h3 className="text-sm font-semibold text-[var(--cleo-ink)]">Drop Photo Anywhere on Canvas</h3>
            <p className="text-xs text-black/60">Places asset directly into your dynamic workspace.</p>
          </div>
        </div>
      )}

      <div className="absolute top-3 left-3 right-3 flex items-center justify-between z-30 pointer-events-none">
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

      <div
        className="absolute inset-0 origin-top-left pointer-events-none"
        style={{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoomLevel / 100})` }}
      >
        {placedBoards.map((board) => (
          <ArtboardCard
            key={board.id}
            board={board}
            isSelected={selectedItemId === board.id}
            isEditing={editingBoardId === board.id}
            nameDraft={boardNameDraft}
            nameInputRef={boardNameInputRef}
            referencePosterId={referencePosterId}
            onSelect={() => setSelectedItemId(board.id)}
            onStartDrag={(e) => handleBoardMouseDown(e, board.id, board)}
            onStartRename={() => {
              setEditingBoardId(board.id);
              setBoardNameDraft(board.name);
            }}
            onNameDraftChange={setBoardNameDraft}
            onCommitRename={commitBoardRename}
            onCancelRename={() => setEditingBoardId(null)}
            onSelectPoster={onSelectPoster}
            onDismiss={() => handleDismissBoard(board.id)}
          />
        ))}

        {ingestData && draftPos && (
          <DraftBriefCard
            ingestData={ingestData}
            pos={draftPos}
            ratioLabel={res.name}
            adGenerating={adGenerating}
            onSelect={() => setSelectedItemId('draft')}
            onStartDrag={(e) => handleBoardMouseDown(e, 'draft', draftPos)}
            onGenerateAd={onGenerateAd}
          />
        )}

        {placedBoards.length === 0 && !ingestData && canvasItems.length === 0 && (
          <div
            className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 flex flex-col items-center justify-center p-8 rounded-[24px] border border-dashed border-[var(--cleo-hairline)] bg-[var(--cleo-surface-soft)]/60 backdrop-blur-[1px] text-center space-y-3 pointer-events-auto cursor-pointer hover:border-[var(--cleo-primary)] transition-colors group"
            onClick={() => fileInputRef.current?.click()}
          >
            <div className="w-12 h-12 rounded-[16px] bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)] flex items-center justify-center text-black/40 group-hover:text-[var(--cleo-primary)] group-hover:scale-105 transition-all shadow-sm">
              <Upload className="w-6 h-6" />
            </div>
            <div>
              <p className="text-sm font-semibold text-[var(--cleo-ink)] transition-colors">Drop your product photos here</p>
              <p className="text-xs text-black/45 mt-0.5">or click to browse • drag & move freely on canvas</p>
            </div>
          </div>
        )}

        {canvasItems.map((item) => (
          <CanvasItemNode
            key={item.id}
            item={item}
            isSelected={selectedItemId === item.id}
            onMouseDown={(e) => handleItemMouseDown(e, item)}
            onDelete={() => handleDeleteItem(item.id)}
            onNoteChange={(newText) =>
              setCanvasItems((prev) => prev.map((n) => (n.id === item.id ? { ...n, text: newText } : n)))
            }
          />
        ))}
      </div>

      <input
        type="file"
        ref={fileInputRef}
        accept="image/*"
        multiple
        className="hidden"
        onChange={(e) => {
          const files = Array.from(e.target.files || []);
          const cx = containerRef.current ? containerRef.current.clientWidth / 2 : 400;
          const cy = containerRef.current ? containerRef.current.clientHeight / 2 : 300;
          files.forEach((file, idx) => addImageFileToCanvas(file, cx + idx * 24, cy + idx * 24));
        }}
      />

      <div className="absolute bottom-4 left-1/2 -translate-x-1/2 z-30 flex items-center space-x-1 p-1 rounded-[16px] studio-toolbar">
        <button
          type="button"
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
          type="button"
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
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          className="p-2 rounded-[8px] text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Add / Drop Image onto Canvas"
        >
          <Upload className="w-4 h-4" />
        </button>
        <button
          type="button"
          onClick={handleAddNote}
          className="p-2 rounded-[8px] text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Add Sticky Note"
        >
          <StickyNote className="w-4 h-4" />
        </button>
        <div className="h-4 w-[1px] bg-[var(--cleo-hairline)]" />
        <button
          type="button"
          onClick={() => setZoomLevel(Math.max(25, zoomLevel - 15))}
          className="p-1.5 rounded-[8px] text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Zoom Out (-)"
        >
          <ZoomOut className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          onClick={() => setZoomLevel(100)}
          className="px-2 py-1 rounded-[6px] text-[11px] font-mono text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Reset Zoom to 100% (0)"
        >
          {zoomLevel}%
        </button>
        <button
          type="button"
          onClick={() => setZoomLevel(Math.min(250, zoomLevel + 15))}
          className="p-1.5 rounded-[8px] text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Zoom In (+)"
        >
          <ZoomIn className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          onClick={handleResetView}
          className="p-1.5 rounded-[8px] text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Fit all posters in view"
        >
          <Maximize2 className="w-3.5 h-3.5" />
        </button>
      </div>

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
