import React from 'react';
import { Move, Sparkles, StickyNote, Target, Trash2 } from 'lucide-react';
import type { IngestData } from '../../types/studio';
import type { CanvasItem } from './canvasGeometry';

interface DraftBriefCardProps {
  ingestData: IngestData;
  pos: { x: number; y: number };
  ratioLabel: string;
  adGenerating?: boolean;
  onSelect: () => void;
  onStartDrag: (e: React.MouseEvent) => void;
  onGenerateAd?: () => void;
}

export const DraftBriefCard: React.FC<DraftBriefCardProps> = ({
  ingestData,
  pos,
  ratioLabel,
  adGenerating,
  onSelect,
  onStartDrag,
  onGenerateAd,
}) => (
  <div
    className="absolute pointer-events-auto select-none"
    style={{
      transform: `translate(${pos.x}px, ${pos.y}px)`,
      willChange: 'transform',
    }}
    onClick={(e) => {
      e.stopPropagation();
      onSelect();
    }}
  >
    <div
      onMouseDown={onStartDrag}
      className="flex items-center justify-between py-1 px-1 -mt-7 cursor-grab active:cursor-grabbing text-[11px] font-mono text-black/60 hover:text-[var(--cleo-ink)] group"
    >
      <div className="flex items-center space-x-1.5">
        <span className="text-[var(--cleo-ink)] font-bold">#</span>
        <span className="font-semibold text-[var(--cleo-ink)]">Draft Brief</span>
        <span className="text-black/45">({ratioLabel})</span>
      </div>
      <div className="opacity-0 group-hover:opacity-100 flex items-center space-x-1 text-[10px] text-[var(--cleo-ink)]">
        <Move className="w-3 h-3" />
        <span>Drag frame</span>
      </div>
    </div>

    <div className="w-[480px] h-[480px] bg-[var(--cleo-surface-soft)] p-6 flex flex-col justify-between relative border border-[var(--cleo-hairline)] rounded-[24px]">
      <div
        className="absolute inset-0 opacity-10 pointer-events-none rounded-[24px]"
        style={{ backgroundColor: ingestData.palette_data?.dominant_hex || '#dceeb1' }}
      />

      <div className="z-10 flex items-center justify-between">
        <span className="px-2 py-0.5 rounded-[6px] bg-[#e7f4ec] text-[var(--cleo-success)] font-mono text-[10px] font-semibold border border-[#bfe3cb]">
          INGESTION READY
        </span>
        <span className="text-[10px] font-mono text-black/45">
          GAZE: {ingestData.product_bbox?.gaze_direction?.toUpperCase() || 'RIGHT'}
        </span>
      </div>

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
          {ingestData.palette_data?.palette?.map((hex, i) => (
            <div
              key={i}
              className="w-4 h-4 rounded-full border border-black/10 shadow-sm"
              style={{ backgroundColor: hex }}
            />
          ))}
        </div>

        {onGenerateAd && (
          <button
            type="button"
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
);

interface CanvasItemNodeProps {
  item: CanvasItem;
  isSelected: boolean;
  onMouseDown: (e: React.MouseEvent) => void;
  onDelete: () => void;
  onNoteChange: (text: string) => void;
}

export const CanvasItemNode: React.FC<CanvasItemNodeProps> = ({
  item,
  isSelected,
  onMouseDown,
  onDelete,
  onNoteChange,
}) => {
  if (item.type === 'image') {
    return (
      <div
        onMouseDown={onMouseDown}
        className="absolute pointer-events-auto group select-none cursor-grab active:cursor-grabbing"
        style={{
          transform: `translate(${item.x}px, ${item.y}px)`,
          width: `${item.width}px`,
          height: `${item.height}px`,
          willChange: 'transform',
        }}
      >
        <img
          src={item.url}
          alt={item.name || 'Canvas Image'}
          className="w-full h-full object-contain pointer-events-none select-none block"
          draggable={false}
        />
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onDelete();
          }}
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
        onMouseDown={onMouseDown}
        className={`absolute pointer-events-auto rounded-[16px] p-3 shadow-md cursor-grab active:cursor-grabbing border ${
          isSelected ? 'ring-2 ring-[var(--cleo-primary)] border-black/30' : 'border-black/20'
        }`}
        style={{
          transform: `translate(${item.x}px, ${item.y}px)`,
          width: `${item.width}px`,
          minHeight: `${item.height}px`,
          backgroundColor: item.color || '#dceeb1',
          willChange: 'transform',
        }}
      >
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center space-x-1 text-[#141414] font-bold text-[10px]">
            <StickyNote className="w-3 h-3" />
            <span>Creative Brief Note</span>
          </div>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onDelete();
            }}
            className="p-0.5 rounded text-[#141414]/60 hover:text-black transition-colors"
          >
            <Trash2 className="w-3 h-3" />
          </button>
        </div>
        <textarea
          value={item.text}
          onChange={(e) => onNoteChange(e.target.value)}
          onMouseDown={(e) => e.stopPropagation()}
          className="w-full bg-transparent text-[#141414] text-xs font-medium resize-none outline-none leading-relaxed"
          rows={4}
        />
      </div>
    );
  }

  return null;
};
