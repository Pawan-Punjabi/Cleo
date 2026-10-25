import React, { useEffect, useState } from 'react';
import {
  Sparkles,
  Download,
  MessageSquare,
  KeyRound,
  CheckCircle2
} from 'lucide-react';

/**
 * Google Flow connection — one-press button in the top bar (EP-18 rework).
 * Idle -> click -> spinner while the login window is open -> tick when the
 * session is initialized. Status is polled from the pre-existing routes.
 */
const GoogleFlowButton: React.FC = () => {
  const [status, setStatus] = useState<{ initialized?: boolean; in_progress?: boolean; error?: string | null } | null>(null);
  const [connecting, setConnecting] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  const pollFlowStatus = React.useCallback(async () => {
    try {
      const res = await fetch('/api/google-flow/status');
      if (!res.ok) return null;
      const data = await res.json();
      setStatus(data);
      return data;
    } catch {
      return null;
    }
  }, []);

  useEffect(() => {
    pollFlowStatus();
  }, [pollFlowStatus]);

  useEffect(() => {
    if (!connecting && !status?.in_progress) return;
    const interval = setInterval(async () => {
      const data = await pollFlowStatus();
      if (data?.initialized) {
        setConnecting(false);
      } else if (connecting && data && !data.in_progress) {
        // Login window closed without completing.
        setConnecting(false);
      }
    }, 2000);
    return () => clearInterval(interval);
  }, [connecting, status?.in_progress, pollFlowStatus]);

  const handleConnectFlow = async () => {
    setConnecting(true);
    setFailed(null);
    try {
      const res = await fetch('/api/google-flow/connect', { method: 'POST' });
      if (!res.ok) {
        throw new Error(`Server returned HTTP ${res.status}`);
      }
      const data = await res.json();
      if (data.status === 'error') {
        throw new Error(data.message || 'Failed to launch login window');
      }
      await pollFlowStatus();
    } catch (err) {
      console.error('Failed to trigger Google Flow sign-in:', err);
      setConnecting(false);
      setFailed(err instanceof Error ? err.message : 'Failed to open Google login window.');
    }
  };

  if (status?.initialized) {
    return (
      <button
        type="button"
        disabled
        title="Google Flow connected"
        className="rounded-[50px] px-3 min-h-[30px] border border-[#bfe3cb] bg-[#e7f4ec] text-[var(--cleo-success)] font-medium text-[11px] flex items-center space-x-1.5 cursor-default"
      >
        <CheckCircle2 className="w-3.5 h-3.5" />
        <span className="hidden md:inline">Flow Connected</span>
      </button>
    );
  }

  return (
    <button
      type="button"
      onClick={handleConnectFlow}
      disabled={connecting || status?.in_progress === true}
      title={failed || (connecting || status?.in_progress ? 'Waiting for Google login in the flow window…' : 'Connect Google Flow (1-click sign-in)')}
      className={`rounded-[50px] px-3 min-h-[30px] border font-medium text-[11px] flex items-center space-x-1.5 transition-all cursor-pointer active:scale-[0.98] disabled:cursor-wait ${
        failed
          ? 'bg-red-50 text-red-600 border-red-200'
          : 'bg-[var(--cleo-canvas)] text-[var(--cleo-ink)] border-[var(--cleo-hairline)] hover:bg-[var(--cleo-surface-soft)]'
      }`}
    >
      {connecting || status?.in_progress ? (
        <>
          <div className="w-3.5 h-3.5 border-2 border-black/20 border-t-black/70 rounded-full animate-spin" />
          <span className="hidden md:inline">Connecting…</span>
        </>
      ) : (
        <>
          <KeyRound className="w-3.5 h-3.5" />
          <span className="hidden md:inline">{failed ? 'Retry Flow' : 'Connect Flow'}</span>
        </>
      )}
    </button>
  );
};

interface StudioHeaderProps {
  activeAspect: string;
  onSelectAspect?: (aspect: string) => void;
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
  onSelectAspect: _onSelectAspect,
  generating,
  onGenerateAd,
  onDownload,
  hasAdData,
  activeVariant: _activeVariant,
  apiOnline = false,
  chatOpen = false,
  onToggleChat,
}) => {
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

      {/* Center Zone: Fixed Format Indicator & Variant */}
      <div className="flex items-center space-x-2">
        <div
          className="flex items-center space-x-1.5 px-3 py-1 rounded-[50px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] text-[11px] font-medium text-[var(--cleo-ink)]"
          title={`Fixed Poster Format: ${activeAspect}`}
        >
          <span className="w-1.5 h-1.5 rounded-full bg-[var(--cleo-primary)] animate-pulse" />
          <span className="font-semibold">{activeAspect}</span>
          <span className="text-black/45 text-[10px]">Format</span>
        </div>
      </div>

      {/* Right Zone: Google Flow / Telemetry / Chat & Primary Action */}
      <div className="flex items-center space-x-2">
        {/* Google Flow connection — one click, spinner, then a tick */}
        <GoogleFlowButton />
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
