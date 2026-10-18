import React from 'react';
import {
  Sparkles,
  Download,
  Layout,
  Smartphone,
  Monitor,
  MessageSquare
} from 'lucide-react';

interface StudioHeaderProps {
  activeAspect: string;
  onSelectAspect: (aspect: '1:1' | '9:16' | '16:9') => void;
  generating: boolean;
  onGenerateAd: () => void;
  onDownload: () => void;
  hasAdData: boolean;
  activeVariant: string;
  apiOnline?: boolean;
  chatOpen?: boolean;
  onToggleChat?: () => void;
}

export const StudioHeader: React.FC<StudioHeaderProps> = ({
  activeAspect,
  onSelectAspect,
  generating,
  onGenerateAd,
  onDownload,
  hasAdData,
  activeVariant,
  apiOnline = false,
  chatOpen = false,
  onToggleChat,
}) => {
  const aspectOptions = [
    { key: '1:1' as const, label: 'Square', icon: Layout, res: '1080x1080' },
    { key: '9:16' as const, label: 'Story', icon: Smartphone, res: '1080x1920' },
    { key: '16:9' as const, label: 'Wide', icon: Monitor, res: '1920x1080' },
  ];

  return (
    <header className="h-11 border-b border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)] px-3.5 flex items-center justify-between gap-3 text-xs z-50">
      {/* Left Zone: Brand & Breadcrumbs */}
      <div className="flex items-center space-x-3 min-w-0">
        <div className="flex items-center space-x-2">
          <div className="w-6 h-6 rounded-[6px] flex items-center justify-center bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] font-semibold text-xs tracking-wider">
            C
          </div>
          <div className="flex items-center space-x-1.5">
            <span className="font-semibold text-[var(--cleo-ink)] text-[13px] tracking-tight">CLEO</span>
            <span className="text-[10px] px-1.5 py-0.5 rounded-[6px] bg-[var(--cleo-surface-soft)] text-black/60 font-mono border border-[var(--cleo-hairline)] uppercase tracking-[0.6px]">
              Studio
            </span>
          </div>
        </div>

        <div className="h-3.5 w-[1px] bg-[var(--cleo-hairline)] hidden sm:block" />

        <div className="hidden md:flex items-center space-x-1.5 text-black/60 text-[11px]">
          <span className="text-black/40">Poster Canvas</span>
          <span className="text-black/30">/</span>
          <span className="text-[var(--cleo-ink)] font-medium truncate max-w-[160px]">Autonomous Synthesis</span>
        </div>
      </div>

      {/* Center Zone: Aspect Ratio & Variant Controls */}
      <div className="flex items-center space-x-2.5">
        {/* Aspect Ratio Switcher */}
        <div className="flex items-center p-0.5 rounded-[50px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)]">
          {aspectOptions.map((opt) => {
            const Icon = opt.icon;
            const isActive = activeAspect === opt.key;
            return (
              <button
                key={opt.key}
                onClick={() => onSelectAspect(opt.key)}
                className={`px-3 py-1 rounded-[50px] text-[11px] font-medium flex items-center space-x-1.5 transition-colors cursor-pointer ${isActive
                    ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)]'
                    : 'text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)]'
                  }`}
                title={`${opt.label} (${opt.res})`}
              >
                <Icon className="w-3.5 h-3.5 opacity-80" />
                <span className="hidden lg:inline">{opt.label}</span>
                <span className="lg:hidden">{opt.key}</span>
              </button>
            );
          })}
        </div>

        {/* Variant label — the A/B toggle is removed for now (static, non-interactive) */}
        <div
          className="hidden sm:flex items-center p-0.5 rounded-[50px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] text-[11px] font-medium text-black/60"
          title="Active variant"
        >
          <span className="px-4 py-1">Variant {activeVariant}</span>
        </div>
      </div>

      {/* Right Zone: Telemetry, Dev Toggle & Primary Action */}
      <div className="flex items-center space-x-2">
        {/* API Telemetry */}
        <div className="hidden xl:flex items-center space-x-1.5 px-2.5 py-1 rounded-[50px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] text-[10px] font-mono text-black/60 uppercase tracking-[0.6px]"
          title={apiOnline ? 'FastAPI backend reachable' : 'Backend not reachable — running offline'}>
          <div className={`w-1.5 h-1.5 rounded-full ${apiOnline ? 'bg-[var(--cleo-success)]' : 'bg-[var(--studio-warning)] animate-pulse'}`} />
          <span>{apiOnline ? 'Engine Live' : 'Connecting'}</span>
        </div>

        {/* EP-14 §3.1 — Chat column toggle (hidden on first load) */}
        {onToggleChat && (
          <button
            onClick={onToggleChat}
            className={`rounded-[50px] px-3 min-h-[30px] border font-medium text-[11px] flex items-center space-x-1.5 transition-all cursor-pointer active:scale-[0.98] ${
              chatOpen
                ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] border-[var(--cleo-primary)]'
                : 'bg-[var(--cleo-canvas)] text-[var(--cleo-ink)] border-[var(--cleo-hairline)] hover:bg-[var(--cleo-surface-soft)]'
            }`}
            aria-pressed={chatOpen}
            title="Toggle the agent chat column"
          >
            <MessageSquare className="w-3.5 h-3.5" />
            <span>Chat</span>
          </button>
        )}

        {/* Primary CTA */}
        <button
          onClick={onGenerateAd}
          disabled={generating}
          className="rounded-[50px] px-4 min-h-[30px] bg-[var(--cleo-primary)] hover:bg-[#1a1a1a] active:scale-[0.98] text-[var(--cleo-on-primary)] font-medium text-[11px] flex items-center space-x-1.5 disabled:opacity-50 transition-all cursor-pointer"
        >
          {generating ? (
            <>
              <div className="w-3.5 h-3.5 border border-white/30 border-t-white rounded-full animate-spin" />
              <span>Synthing...</span>
            </>
          ) : (
            <>
              <Sparkles className="w-3.5 h-3.5" />
              <span>Generate Ad</span>
            </>
          )}
        </button>

        {hasAdData && (
          <button
            onClick={onDownload}
            className="rounded-[50px] px-4 min-h-[30px] bg-[var(--cleo-canvas)] hover:bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] text-[var(--cleo-ink)] font-medium text-[11px] flex items-center space-x-1.5 transition-all cursor-pointer active:scale-[0.98]"
          >
            <Download className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Export</span>
          </button>
        )}
      </div>
    </header>
  );
};
