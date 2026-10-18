import React, { useState, useRef, useEffect, useCallback } from 'react';
import { 
  ShieldCheck, 
  Flame, 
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
  renderedImages: any;
  renderedImageUrls?: Record<string, string>;
  activeAspect: string;
  activeVariant: string;
  report: any;
  ingestData?: any;
  onCanvasImagesChange?: (files: File[]) => void;
  onGenerateAd?: () => void;
  adGenerating?: boolean;
}

export const InteractiveCanvas: React.FC<InteractiveCanvasProps> = ({
  renderedImages,
  renderedImageUrls,
  activeAspect,
  activeVariant,
  report,
  ingestData,
  onCanvasImagesChange,
  onGenerateAd,
  adGenerating
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Pan & Zoom Engine State
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [zoomLevel, setZoomLevel] = useState<number>(100);
  const [activeTool, setActiveTool] = useState<'select' | 'hand'>('select');
  const [isSpacePressed, setIsSpacePressed] = useState<boolean>(false);
  const [isPanning, setIsPanning] = useState<boolean>(false);
  const [panStart, setPanStart] = useState<{ x: number; y: number }>({ x: 0, y: 0 });

  // Overlays
  const [showSafeZones, setShowSafeZones] = useState<boolean>(false);
  const [showSaliency, setShowSaliency] = useState<boolean>(false);

  // Dynamic Canvas Objects
  const [canvasItems, setCanvasItems] = useState<CanvasItem[]>([]);
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null);
  const [draggedItemId, setDraggedItemId] = useState<string | null>(null);
  const [dragOffset, setDragOffset] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [isDragOverCanvas, setIsDragOverCanvas] = useState<boolean>(false);

  // Artboard position in canvas coordinates
  const [artboardPos, setArtboardPos] = useState<{ x: number; y: number }>({ x: 120, y: 60 });
  const [isDraggingArtboard, setIsDraggingArtboard] = useState<boolean>(false);
  const [artboardDragOffset, setArtboardDragOffset] = useState<{ x: number; y: number }>({ x: 0, y: 0 });

  const aspectResolutions: Record<string, { w: number; h: number; name: string }> = {
    '1:1': { w: 1080, h: 1080, name: 'Square Feed' },
    '9:16': { w: 1080, h: 1920, name: 'Story / Reels' },
    '16:9': { w: 1920, h: 1080, name: 'Display Banner' },
    'A4': { w: 2480, h: 3508, name: 'Print Poster' },
  };

  const res = aspectResolutions[activeAspect] || { w: 1080, h: 1080, name: 'Artboard' };
  // EP-14 §5.7: the chat stream carries servable render URLs only (never
  // base64); fall back to them when the sync generate-ad map is absent.
  const currentRender =
    (renderedImages ? renderedImages[activeAspect] : null) ||
    (renderedImageUrls ? renderedImageUrls[activeAspect] : null) ||
    null;
  const saliency = report?.saliency_eye_tracking;

  // Center artboard on initial load
  useEffect(() => {
    if (containerRef.current) {
      const rect = containerRef.current.getBoundingClientRect();
      const centerX = rect.width / 2 - 250;
      const centerY = rect.height / 2 - 240;
      setArtboardPos({ x: Math.max(40, centerX), y: Math.max(30, centerY) });
    }
  }, []);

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
        if (selectedItemId) {
          setCanvasItems(prev => prev.filter(item => item.id !== selectedItemId));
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
  }, [selectedItemId]);

  // Keep refs in sync for the native wheel listener without re-attaching
  const panRef = useRef(pan);
  panRef.current = pan;
  const zoomRef = useRef(zoomLevel);
  zoomRef.current = zoomLevel;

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

      if (!draggedItemId && !isDraggingArtboard) return;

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
        } else if (isDraggingArtboard) {
          setArtboardPos({
            x: Math.round(worldX - artboardDragOffset.x),
            y: Math.round(worldY - artboardDragOffset.y)
          });
        }
      });
    };

    const handleWindowMouseUp = () => {
      setIsPanning(false);
      setDraggedItemId(null);
      setIsDraggingArtboard(false);
      if (animationFrameId) {
        cancelAnimationFrame(animationFrameId);
        animationFrameId = null;
      }
    };

    if (draggedItemId || isDraggingArtboard || isPanning) {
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
  }, [draggedItemId, isDraggingArtboard, isPanning, dragOffset, artboardDragOffset, panStart]);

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

  // Start dragging artboard
  const handleArtboardHeaderMouseDown = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (isSpacePressed || activeTool === 'hand' || e.button === 1) return;

    setIsDraggingArtboard(true);
    setSelectedItemId('artboard');
    const worldPos = screenToWorld(e.clientX, e.clientY);
    setArtboardDragOffset({
      x: worldPos.x - artboardPos.x,
      y: worldPos.y - artboardPos.y
    });
  };

  // Delete item
  const handleDeleteItem = (id: string) => {
    setCanvasItems(prev => prev.filter(item => item.id !== id));
    if (selectedItemId === id) setSelectedItemId(null);
  };

  // Reset View to Center Artboard
  const handleResetView = () => {
    setZoomLevel(100);
    if (containerRef.current) {
      const rect = containerRef.current.getBoundingClientRect();
      setPan({
        x: rect.width / 2 - (artboardPos.x + 240),
        y: rect.height / 2 - (artboardPos.y + 240)
      });
    } else {
      setPan({ x: 0, y: 0 });
    }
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
        {/* Workspace Tag */}
        <div className="flex items-center space-x-1.5 pointer-events-auto">
          <div className="flex items-center space-x-1.5 px-2.5 py-1 rounded-[50px] bg-[var(--cleo-canvas)]/95 border border-[var(--cleo-hairline)] backdrop-blur-md text-[11px] font-mono text-black/60 shadow-sm">
            <span className="text-[var(--cleo-ink)] font-bold">#</span>
            <span className="text-[var(--cleo-ink)] font-medium">{res.name}</span>
            <span className="text-black/45">({res.w} × {res.h})</span>
          </div>

          <div className="px-2 py-1 rounded-[50px] text-[10px] font-mono text-black/60 bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] shadow-sm">
            Variant {activeVariant}
          </div>

          {canvasItems.length > 0 && (
            <div className="px-2 py-1 rounded-[50px] text-[10px] font-mono bg-[var(--cleo-surface-soft)] text-[var(--cleo-success)] border border-[var(--cleo-hairline)] shadow-sm">
              {canvasItems.length} Canvas Item{canvasItems.length > 1 ? 's' : ''}
            </div>
          )}
        </div>

        {/* Viewport Overlays Quick Buttons */}
        <div className="flex items-center space-x-1 bg-[var(--cleo-canvas)]/95 backdrop-blur-md p-0.5 rounded-[50px] border border-[var(--cleo-hairline)] shadow-sm pointer-events-auto">
          <button
            onClick={() => setShowSafeZones(!showSafeZones)}
            className={`px-2.5 py-1 rounded-[50px] text-[11px] font-medium flex items-center space-x-1.5 transition-all cursor-pointer ${
              showSafeZones
                ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] border border-[var(--cleo-primary)]'
                : 'text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)]'
            }`}
            title="Toggle Platform Safe-Zone Margins"
          >
            <ShieldCheck className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Safe Zones</span>
          </button>

          <button
            onClick={() => setShowSaliency(!showSaliency)}
            className={`px-2.5 py-1 rounded-[50px] text-[11px] font-medium flex items-center space-x-1.5 transition-all cursor-pointer ${
              showSaliency
                ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] border border-[var(--cleo-primary)]'
                : 'text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)]'
            }`}
            title="Toggle Visual Saliency & Gaze Flow Guide"
          >
            <Flame className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Saliency</span>
          </button>
        </div>
      </div>

      {/* World Transform Container */}
      <div 
        className="absolute inset-0 origin-top-left pointer-events-none"
        style={{
          transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoomLevel / 100})`
        }}
      >
        {/* 1. ARTBOARD NODE ON CANVAS (Only shown when ad is generated or product data is ingested) */}
        {(currentRender || ingestData) && (
          <div
            className="absolute pointer-events-auto select-none"
            style={{
              transform: `translate(${artboardPos.x}px, ${artboardPos.y}px)`,
              willChange: 'transform'
            }}
            onClick={(e) => { e.stopPropagation(); setSelectedItemId('artboard'); }}
          >
            {/* Artboard Frame Header (Figma style, draggable) */}
            <div 
              onMouseDown={handleArtboardHeaderMouseDown}
              className="flex items-center justify-between py-1 px-1 -mt-7 cursor-grab active:cursor-grabbing text-[11px] font-mono text-black/60 hover:text-[var(--cleo-ink)] group"
            >
              <div className="flex items-center space-x-1.5">
                <span className="text-[var(--cleo-ink)] font-bold">#</span>
                <span className="font-semibold text-[var(--cleo-ink)]">{res.name}</span>
                <span className="text-black/45">({res.w} × {res.h})</span>
              </div>
              <div className="opacity-0 group-hover:opacity-100 flex items-center space-x-1 text-[10px] text-[var(--cleo-ink)]">
                <Move className="w-3 h-3" />
                <span>Drag frame</span>
              </div>
            </div>

            {/* Artboard Body */}
            <div className={`relative rounded-[24px] overflow-hidden bg-[var(--cleo-surface-soft)] shadow-sm flex items-center justify-center border border-[var(--cleo-hairline)] ${
              selectedItemId === 'artboard' ? 'studio-selection-box' : ''
            }`}>
              {/* Selection Handles (only when artboard is selected) */}
              {selectedItemId === 'artboard' && (
                <>
                  <div className="studio-handle -top-[4px] -left-[4px]" />
                  <div className="studio-handle -top-[4px] -right-[4px]" />
                  <div className="studio-handle -bottom-[4px] -left-[4px]" />
                  <div className="studio-handle -bottom-[4px] -right-[4px]" />
                </>
              )}

              {/* If Ad is Generated */}
              {currentRender ? (
                <img
                  src={currentRender}
                  alt={`Poster ${activeAspect}`}
                  className="max-h-[520px] max-w-[720px] w-auto h-auto object-contain block select-none pointer-events-none"
                />
              ) : (
                /* If Ingested but not yet generated */
                <div className="w-[480px] h-[480px] bg-[var(--cleo-surface-soft)] p-6 flex flex-col justify-between relative border border-[var(--cleo-hairline)]">
                  {/* Background Tint from palette */}
                  <div 
                    className="absolute inset-0 opacity-10 pointer-events-none"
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
                        <span>{adGenerating ? 'Generating...' : 'Synthesize Poster'}</span>
                      </button>
                    )}
                  </div>
                </div>
              )}

              {/* Safe-Zone Guide Overlay */}
              {showSafeZones && (
                <div className="absolute inset-0 pointer-events-none flex flex-col justify-between border border-[var(--cleo-primary)]/50 p-5 bg-[var(--cleo-primary)]/[0.04] z-20">
                  <div className="bg-[var(--cleo-canvas)]/95 text-[var(--cleo-ink)] text-[10px] font-mono border border-[var(--cleo-hairline)] px-2.5 py-1 rounded-[8px] text-center shadow-sm">
                    TOP SAFE MARGIN (14%) — STORIES & REELS HEADER
                  </div>
                  <div className="border border-dashed border-[var(--cleo-primary)]/30 flex-1 my-3 flex items-center justify-center">
                    <span className="text-[var(--cleo-ink)] text-xs font-mono bg-[var(--cleo-canvas)]/95 border border-[var(--cleo-hairline)] px-3 py-1 rounded-[8px] shadow-sm">
                      SAFE INTERACTIVE ZONE
                    </span>
                  </div>
                  <div className="bg-[var(--cleo-canvas)]/95 text-[var(--cleo-ink)] text-[10px] font-mono border border-[var(--cleo-hairline)] px-2.5 py-1 rounded-[8px] text-center shadow-sm">
                    BOTTOM SAFE MARGIN (18%) — CTA / AUDIO / CAPTION CLEARANCE
                  </div>
                </div>
              )}

              {/* Eye-Tracking Saliency Heatmap Overlay */}
              {showSaliency && (
                <div className="absolute inset-0 pointer-events-none flex flex-col items-center justify-center p-6 bg-[var(--cleo-canvas)]/50 backdrop-blur-[1px] z-20">
                  {/* Subtle Precision Focus Reticles */}
                  <div className="absolute top-[32%] left-[48%] -translate-x-1/2 -translate-y-1/2 w-32 h-32 rounded-full border border-[var(--cleo-accent-magenta)]/50 bg-[var(--cleo-accent-magenta)]/10 pointer-events-none" />
                  <div className="absolute top-[52%] left-[48%] -translate-x-1/2 -translate-y-1/2 w-44 h-24 rounded-[16px] border border-[var(--cleo-block-navy)]/40 bg-[var(--cleo-block-navy)]/10 pointer-events-none" />
                  <div className="absolute bottom-[22%] left-[48%] -translate-x-1/2 -translate-y-1/2 w-28 h-12 rounded-full border border-[var(--cleo-success)]/40 bg-[var(--cleo-success)]/10 pointer-events-none" />

                  <div className="z-10 bg-[var(--cleo-canvas)]/95 border border-[var(--cleo-hairline)] rounded-[16px] p-3 text-center space-y-1 shadow-sm max-w-sm">
                    <div className="text-xs font-medium text-[var(--cleo-ink)] flex items-center justify-center gap-1.5">
                      <Flame className="w-3.5 h-3.5 text-[var(--cleo-accent-magenta)]" />
                      <span>Attention Flow: Hero (45%) &rarr; Headline (35%) &rarr; CTA (20%)</span>
                    </div>
                    <div className="text-[11px] text-black/60 font-mono">
                      Saliency Index: <span className="text-[var(--cleo-ink)] font-semibold">{((saliency?.saliency_score || 0.88) * 100).toFixed(0)}/100</span> ({saliency?.reading_flow || 'Z-Pattern Scan'})
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Empty Canvas Friendly Welcome Hint (Non-intrusive) */}
        {!currentRender && !ingestData && canvasItems.length === 0 && (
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

        {/* 2. DYNAMIC CANVAS ITEMS (IMAGES & NOTES) */}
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

        {/* Reset View Button */}
        <button
          onClick={handleResetView}
          className="p-1.5 rounded-[8px] text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Center Artboard & Reset View"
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
