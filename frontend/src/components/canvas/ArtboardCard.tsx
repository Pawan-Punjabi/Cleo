import React from 'react';
import { Move, Sparkles, Trash2 } from 'lucide-react';
import { ASPECT_RESOLUTIONS, type PlacedArtboard } from './canvasGeometry';

interface ArtboardCardProps {
  board: PlacedArtboard;
  isSelected: boolean;
  isEditing: boolean;
  nameDraft: string;
  nameInputRef: React.RefObject<HTMLInputElement | null>;
  referencePosterId?: string | null;
  onSelect: () => void;
  onStartDrag: (e: React.MouseEvent) => void;
  onStartRename: () => void;
  onNameDraftChange: (value: string) => void;
  onCommitRename: () => void;
  onCancelRename: () => void;
  onSelectPoster?: (id: string) => void;
  onDismiss: () => void;
}

export const ArtboardCard: React.FC<ArtboardCardProps> = ({
  board,
  isSelected,
  isEditing,
  nameDraft,
  nameInputRef,
  referencePosterId,
  onSelect,
  onStartDrag,
  onStartRename,
  onNameDraftChange,
  onCommitRename,
  onCancelRename,
  onSelectPoster,
  onDismiss,
}) => {
  const boardRes = ASPECT_RESOLUTIONS[board.ratio] || { w: 1080, h: 1080, name: board.ratio };

  return (
    <div
      className="absolute pointer-events-auto select-none group"
      style={{
        transform: `translate(${board.x}px, ${board.y}px)`,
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
        <div className="flex items-center space-x-1.5 min-w-0">
          <span className="text-[var(--cleo-ink)] font-bold shrink-0">#</span>
          {isEditing ? (
            <input
              ref={nameInputRef}
              value={nameDraft}
              onChange={(e) => onNameDraftChange(e.target.value)}
              onBlur={onCommitRename}
              onKeyDown={(e) => {
                if (e.key === 'Enter') onCommitRename();
                if (e.key === 'Escape') onCancelRename();
              }}
              onMouseDown={(e) => e.stopPropagation()}
              onClick={(e) => e.stopPropagation()}
              className="max-w-[200px] px-1 py-0 rounded-[4px] text-[11px] font-mono font-semibold text-[var(--cleo-ink)] bg-[var(--cleo-canvas)] border border-[var(--cleo-primary)] focus:outline-none"
            />
          ) : (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onStartRename();
              }}
              onMouseDown={(e) => e.stopPropagation()}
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
                  ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] ring-1 ring-[var(--cleo-primary)] shadow-xs'
                  : 'bg-white/90 border border-[var(--cleo-hairline)] text-black/60 hover:text-[var(--cleo-ink)] hover:border-[var(--cleo-primary)]'
              }`}
              title={
                board.id === referencePosterId
                  ? 'Active poster reference in chat — click to toggle'
                  : 'Refer this poster in chat'
              }
            >
              {board.id === referencePosterId ? '● Active in Chat' : 'Refer in Chat'}
            </button>
          )}
        </div>
        <div className="opacity-0 group-hover:opacity-100 flex items-center space-x-1 text-[10px] text-[var(--cleo-ink)] shrink-0 ml-2">
          <Move className="w-3 h-3" />
          <span>Drag frame</span>
        </div>
      </div>

      <div
        className={`relative rounded-[24px] overflow-hidden bg-[var(--cleo-surface-soft)] shadow-sm border border-[var(--cleo-hairline)] ${
          isSelected ? 'studio-selection-box' : ''
        }`}
      >
        {isSelected && (
          <>
            <div className="studio-handle -top-[4px] -left-[4px]" />
            <div className="studio-handle -top-[4px] -right-[4px]" />
            <div className="studio-handle -bottom-[4px] -left-[4px]" />
            <div className="studio-handle -bottom-[4px] -right-[4px]" />
          </>
        )}

        <img
          src={board.url}
          alt={`Poster ${board.ratio}`}
          style={{ width: `${board.w}px`, height: `${board.h}px` }}
          className="w-full h-full object-cover block select-none pointer-events-none rounded-[24px]"
          draggable={false}
        />

        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onDismiss();
          }}
          className="absolute -top-2.5 -right-2.5 w-6 h-6 rounded-full bg-[var(--cleo-canvas)]/95 hover:bg-[var(--studio-danger)] text-black/60 hover:text-white border border-[var(--cleo-hairline)] shadow-sm flex items-center justify-center opacity-0 group-hover:opacity-100 hover:opacity-100 transition-all cursor-pointer z-20 scale-90 hover:scale-100"
          title="Remove poster from canvas"
        >
          <Trash2 className="w-3 h-3" />
        </button>
      </div>
    </div>
  );
};
