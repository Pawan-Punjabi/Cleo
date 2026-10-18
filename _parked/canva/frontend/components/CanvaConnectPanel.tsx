import React, { useState } from 'react';
import { Check, Link2, LoaderCircle, RefreshCw, TriangleAlert, Unlink } from 'lucide-react';
import type { CanvaConnectionState, CanvaStatus } from '../lib/canvaApi';
import { beginCanvaConnection, disconnectCanva, errorMessage } from '../lib/canvaApi';

interface CanvaConnectPanelProps {
  status: CanvaStatus | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
}

const STATE_LABELS: Record<CanvaConnectionState, string> = {
  not_connected: 'Not connected',
  connected: 'Connected',
  token_expired: 'Session expired',
  access_denied: 'Authorization declined',
};

const STATE_DESCRIPTIONS: Record<CanvaConnectionState, string> = {
  not_connected: 'Connect your Canva account so CLEO can create designs on your behalf. CLEO only asks for design and asset access.',
  connected: 'CLEO can upload your product asset and create designs in this Canva account.',
  token_expired: 'Your Canva session expired. Reconnect so publishing can continue.',
  access_denied: 'You declined the Canva authorization, so CLEO has no access. You can retry whenever you like.',
};

function formatExpiry(value: string | null): string {
  if (!value) return '—';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString();
}

export const CanvaConnectPanel: React.FC<CanvaConnectPanelProps> = ({
  status,
  loading,
  error,
  onRefresh
}) => {
  const [connecting, setConnecting] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [confirmingDisconnect, setConfirmingDisconnect] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const state: CanvaConnectionState = status?.state ?? 'not_connected';

  const handleConnect = async () => {
    setActionError(null);
    setConnecting(true);
    try {
      await beginCanvaConnection();
    } catch (err) {
      setActionError(errorMessage(err, 'Could not start the Canva connection.'));
      setConnecting(false);
    }
  };

  const handleDisconnect = async () => {
    if (!confirmingDisconnect) {
      setConfirmingDisconnect(true);
      return;
    }
    setConfirmingDisconnect(false);
    setActionError(null);
    setDisconnecting(true);
    try {
      await disconnectCanva();
      onRefresh();
    } catch (err) {
      setActionError(errorMessage(err, 'Could not disconnect the Canva account.'));
    } finally {
      setDisconnecting(false);
    }
  };

  const busy = connecting || disconnecting;

  return (
    <section
      aria-label="Canva account connection"
      className="rounded-[24px] border border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)] text-[var(--cleo-ink)] p-6 space-y-4"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="space-y-1 min-w-0">
          <span className="block font-mono text-[12px] uppercase tracking-[0.6px] text-[var(--cleo-ink)]">
            Canva account
          </span>
          <span className="block text-[16px] leading-[1.45] tracking-[-0.14px] font-[330] text-[var(--cleo-ink)]">
            {STATE_LABELS[state]}
          </span>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <span className="inline-flex items-center gap-1.5 rounded-[50px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] px-3 py-1 font-mono text-[12px] uppercase tracking-[0.6px]">
            <span
              aria-hidden="true"
              className={`w-2 h-2 rounded-full ${state === 'connected' ? 'bg-[var(--cleo-success)]' : 'bg-[var(--cleo-hairline)]'}`}
            />
            {STATE_LABELS[state]}
          </span>
          <button
            type="button"
            onClick={() => onRefresh()}
            disabled={loading || busy}
            aria-label="Refresh Canva connection status"
            title="Refresh connection status"
            className="w-10 h-10 rounded-full bg-[var(--cleo-surface-soft)] text-[var(--cleo-ink)] inline-flex items-center justify-center transition-colors hover:bg-[var(--cleo-hairline-soft)] disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {loading && !status && (
        <div className="space-y-2" role="status" aria-live="polite">
          <span className="sr-only">Loading Canva connection status…</span>
          <div className="h-4 w-2/3 rounded-md bg-[var(--cleo-surface-soft)] animate-pulse" aria-hidden="true" />
          <div className="h-4 w-1/2 rounded-md bg-[var(--cleo-surface-soft)] animate-pulse" aria-hidden="true" />
          <div className="h-10 w-full rounded-md bg-[var(--cleo-surface-soft)] animate-pulse" aria-hidden="true" />
        </div>
      )}

      {!loading && error && (
        <div className="flex items-start gap-2 rounded-md border border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)] p-3" role="alert">
          <TriangleAlert className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
          <div className="space-y-2 min-w-0">
            <p className="text-[16px] leading-[1.45] tracking-[-0.14px] font-[330] break-words">{error}</p>
            <button
              type="button"
              onClick={() => onRefresh()}
              className="rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] px-[18px] min-h-[44px] text-[16px] font-medium inline-flex items-center gap-2 cursor-pointer"
            >
              Retry
            </button>
          </div>
        </div>
      )}

      {!error && (
        <>
          <p className="text-[16px] leading-[1.45] tracking-[-0.14px] font-[330]">
            {STATE_DESCRIPTIONS[state]}
          </p>

          {state === 'connected' && status && (
            <dl className="space-y-2 border-t border-[var(--cleo-hairline-soft)] pt-4">
              <div className="flex items-baseline justify-between gap-3">
                <dt className="font-mono text-[12px] uppercase tracking-[0.6px]">Account</dt>
                <dd className="text-[16px] leading-[1.45] font-[330] font-mono truncate max-w-[60%]" title={status.canva_user_id ?? ''}>
                  {status.canva_user_id || '—'}
                </dd>
              </div>
              <div className="flex items-baseline justify-between gap-3">
                <dt className="font-mono text-[12px] uppercase tracking-[0.6px]">Token expires</dt>
                <dd className="text-[16px] leading-[1.45] font-[330] font-mono text-right">
                  {formatExpiry(status.expires_at)}
                </dd>
              </div>
              <div className="space-y-1.5 pt-1">
                <dt className="font-mono text-[12px] uppercase tracking-[0.6px]">Scopes</dt>
                <dd className="flex flex-wrap gap-1.5">
                  {status.scopes.length === 0 && (
                    <span className="text-[16px] leading-[1.45] font-[330]">—</span>
                  )}
                  {status.scopes.map((scope) => (
                    <span
                      key={scope}
                      className="rounded-[6px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] px-2 py-0.5 font-mono text-[12px] tracking-[0.6px]"
                    >
                      {scope}
                    </span>
                  ))}
                </dd>
              </div>
            </dl>
          )}

          {actionError && (
            <div className="flex items-start gap-2 rounded-md border border-[var(--cleo-hairline)] p-3" role="alert">
              <TriangleAlert className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
              <p className="text-[16px] leading-[1.45] tracking-[-0.14px] font-[330] break-words">{actionError}</p>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2 pt-1">
            {state !== 'connected' && (
              <button
                type="button"
                onClick={handleConnect}
                disabled={busy || loading}
                className="rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] px-5 min-h-[44px] text-[16px] font-medium inline-flex items-center gap-2 cursor-pointer disabled:opacity-50"
              >
                {connecting ? (
                  <LoaderCircle className="w-4 h-4 animate-spin" aria-hidden="true" />
                ) : (
                  <Link2 className="w-4 h-4" aria-hidden="true" />
                )}
                {connecting
                  ? 'Opening Canva…'
                  : state === 'token_expired'
                    ? 'Reconnect Canva'
                    : state === 'access_denied'
                      ? 'Retry connection'
                      : 'Connect Canva'}
              </button>
            )}

            {state === 'connected' && (
              <button
                type="button"
                onClick={handleDisconnect}
                disabled={busy}
                aria-pressed={confirmingDisconnect}
                className="rounded-[50px] bg-[var(--cleo-canvas)] text-[var(--cleo-ink)] border border-[var(--cleo-hairline)] px-[18px] min-h-[44px] text-[16px] font-medium inline-flex items-center gap-2 cursor-pointer disabled:opacity-50 hover:bg-[var(--cleo-surface-soft)] transition-colors"
              >
                {disconnecting ? (
                  <LoaderCircle className="w-4 h-4 animate-spin" aria-hidden="true" />
                ) : confirmingDisconnect ? (
                  <Check className="w-4 h-4" aria-hidden="true" />
                ) : (
                  <Unlink className="w-4 h-4" aria-hidden="true" />
                )}
                {disconnecting
                  ? 'Disconnecting…'
                  : confirmingDisconnect
                    ? 'Confirm disconnect'
                    : 'Disconnect'}
              </button>
            )}

            {confirmingDisconnect && (
              <span className="text-[16px] leading-[1.45] font-[330]" role="status">
                Click again to revoke access.
              </span>
            )}
          </div>
        </>
      )}
    </section>
  );
};
