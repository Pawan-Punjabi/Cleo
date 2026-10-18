import React, { useEffect, useRef, useState } from 'react';
import { Check, Copy, Link2, LoaderCircle, RefreshCw, Send, TriangleAlert, X } from 'lucide-react';
import type { CanvaNotice, CanvaStatus, PublishJob } from '../lib/canvaApi';
import {
  PUBLISH_FORMATS,
  beginCanvaConnection,
  errorMessage,
  fetchPublishJob,
  isAbortError,
  pollUntil,
  startPublish,
} from '../lib/canvaApi';
import { PublishResults } from './PublishResults';

interface PublishBarProps {
  status: CanvaStatus | null;
  canvaLoading: boolean;
  canvaError: string | null;
  notice: CanvaNotice | null;
  onDismissNotice: () => void;
  refreshStatus: () => void;
  runId: string | null;
  renderedImageUrls: Record<string, string>;
  activeAspect: string;
  onSelectAspect: (aspect: string) => void;
  activeVariant: string;
  isApproved: boolean;
}

function hasRenderedImage(urls: Record<string, string>, format: string): boolean {
  return Object.prototype.hasOwnProperty.call(urls, format);
}

interface RunScopedState {
  runId: string | null;
  formats: string[];
  allowUnapproved: boolean;
  job: PublishJob | null;
  error: string | null;
}

export const PublishBar: React.FC<PublishBarProps> = ({
  status,
  canvaLoading,
  canvaError,
  notice,
  onDismissNotice,
  refreshStatus,
  runId,
  renderedImageUrls,
  activeAspect,
  onSelectAspect,
  activeVariant,
  isApproved
}) => {
  const abortRef = useRef<AbortController | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [copiedRunId, setCopiedRunId] = useState(false);
  const [runState, setRunState] = useState<RunScopedState>({
    runId: null,
    formats: [],
    allowUnapproved: false,
    job: null,
    error: null,
  });

  const availableFormats = PUBLISH_FORMATS.filter((format) =>
    hasRenderedImage(renderedImageUrls, format)
  );

  // Publish state is scoped to one run. A new run id falls back to a fresh
  // scope during render, so no cascading reset effect is required.
  const freshScope: RunScopedState = {
    runId,
    formats: availableFormats,
    allowUnapproved: false,
    job: null,
    error: null,
  };
  const scope = runState.runId === runId ? runState : freshScope;
  const { formats, allowUnapproved, job, error } = scope;

  const updateRun = (patch: Partial<RunScopedState>) => {
    setRunState((current) => ({
      ...(current.runId === runId ? current : freshScope),
      ...patch,
    }));
  };

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const connected = status?.connected === true;
  const shownError = error ?? canvaError;
  const overrideNeeded = Boolean(runId) && !isApproved;
  const readyToPublish =
    Boolean(runId) &&
    connected &&
    formats.length > 0 &&
    (!overrideNeeded || allowUnapproved) &&
    !canvaLoading &&
    !canvaError;

  const toggleFormat = (format: string) => {
    const current = formats;
    updateRun({
      formats: current.includes(format)
        ? current.filter((item) => item !== format)
        : PUBLISH_FORMATS.filter((item) => current.includes(item) || item === format),
    });
  };

  const handleConnect = async () => {
    updateRun({ error: null });
    setConnecting(true);
    try {
      await beginCanvaConnection();
    } catch (err) {
      updateRun({ error: errorMessage(err, 'Could not start the Canva connection.') });
      setConnecting(false);
    }
  };

  const handlePublish = async () => {
    if (!runId || publishing) return;
    const controller = new AbortController();
    abortRef.current = controller;
    setPublishing(true);
    updateRun({ job: null, error: null });
    try {
      const started = await startPublish({
        run_id: runId,
        formats,
        variant: activeVariant === 'B' ? 'B' : 'A',
        allow_unapproved: allowUnapproved,
        strategy: 'image',
      });
      const finished = await pollUntil(
        (signal) => fetchPublishJob(started.job_id, signal),
        (value) => value.status !== 'running',
        { onTick: (value) => updateRun({ job: value }), signal: controller.signal }
      );
      updateRun({ job: finished });
    } catch (err) {
      if (!isAbortError(err)) {
        updateRun({ error: errorMessage(err, 'Publishing to Canva failed.') });
      }
    } finally {
      abortRef.current = null;
      setPublishing(false);
    }
  };

  const handleCopyRunId = async () => {
    if (!runId) return;
    try {
      await navigator.clipboard.writeText(runId);
      setCopiedRunId(true);
      setTimeout(() => setCopiedRunId(false), 1500);
    } catch {
      setCopiedRunId(false);
    }
  };

  let primaryAction: React.ReactNode;
  if (publishing) {
    primaryAction = (
      <span className="rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] px-5 min-h-[44px] text-[16px] font-medium inline-flex items-center gap-2 opacity-80">
        <LoaderCircle className="w-4 h-4 animate-spin" aria-hidden="true" />
        Publishing…
      </span>
    );
  } else if (canvaLoading && !status) {
    primaryAction = (
      <button
        type="button"
        disabled
        className="rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] px-5 min-h-[44px] text-[16px] font-medium inline-flex items-center gap-2 opacity-60 cursor-not-allowed"
      >
        <LoaderCircle className="w-4 h-4 animate-spin" aria-hidden="true" />
        Checking Canva…
      </button>
    );
  } else if (!connected) {
    primaryAction = (
      <button
        type="button"
        onClick={handleConnect}
        disabled={connecting || Boolean(shownError)}
        className="rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] px-5 min-h-[44px] text-[16px] font-medium inline-flex items-center gap-2 cursor-pointer disabled:opacity-50"
      >
        {connecting ? (
          <LoaderCircle className="w-4 h-4 animate-spin" aria-hidden="true" />
        ) : (
          <Link2 className="w-4 h-4" aria-hidden="true" />
        )}
        {connecting ? 'Opening Canva…' : 'Connect Canva'}
      </button>
    );
  } else if (!runId) {
    primaryAction = (
      <button
        type="button"
        disabled
        className="rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] px-5 min-h-[44px] text-[16px] font-medium opacity-50 cursor-not-allowed"
      >
        Generate a poster first
      </button>
    );
  } else if (formats.length === 0) {
    primaryAction = (
      <button
        type="button"
        disabled
        className="rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] px-5 min-h-[44px] text-[16px] font-medium opacity-50 cursor-not-allowed"
      >
        Select a format
      </button>
    );
  } else if (overrideNeeded && !allowUnapproved) {
    primaryAction = (
      <button
        type="button"
        disabled
        className="rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] px-5 min-h-[44px] text-[16px] font-medium opacity-50 cursor-not-allowed"
      >
        Approve or override to publish
      </button>
    );
  } else {
    primaryAction = (
      <button
        type="button"
        onClick={handlePublish}
        disabled={!readyToPublish}
        className="rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] px-5 min-h-[44px] text-[16px] font-medium inline-flex items-center gap-2 cursor-pointer disabled:opacity-50"
      >
        <Send className="w-4 h-4" aria-hidden="true" />
        Publish to Canva
      </button>
    );
  }

  return (
    <div className="border-b border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)] px-3 py-2.5">
      <section
        aria-label="Publish to Canva"
        className="rounded-[24px] bg-[var(--cleo-block-lime)] text-[var(--cleo-ink)] overflow-hidden"
      >
        {/* OAuth redirect notice */}
        {notice && (
          <div
            className="mx-3 mt-3 rounded-[8px] bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)] px-4 py-2.5 flex items-start gap-2"
            role="status"
            aria-live="polite"
          >
            <span
              aria-hidden="true"
              className={`mt-1.5 w-2 h-2 rounded-full shrink-0 ${
                notice.kind === 'success'
                  ? 'bg-[var(--cleo-success)]'
                  : notice.kind === 'warning'
                    ? 'bg-[var(--cleo-accent-magenta)]'
                    : 'bg-[var(--cleo-ink)]'
              }`}
            />
            <p className="flex-1 text-[16px] leading-[1.45] tracking-[-0.14px] font-[330]">
              {notice.message}
            </p>
            <button
              type="button"
              onClick={onDismissNotice}
              aria-label="Dismiss Canva notice"
              className="w-8 h-8 rounded-full inline-flex items-center justify-center hover:bg-[var(--cleo-surface-soft)] transition-colors cursor-pointer shrink-0"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        )}

        {/* Inline error */}
        {shownError && (
          <div
            className="mx-3 mt-3 rounded-[8px] bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)] px-4 py-2.5 flex items-start gap-2"
            role="alert"
          >
            <TriangleAlert className="w-4 h-4 shrink-0 mt-1" aria-hidden="true" />
            <p className="flex-1 text-[16px] leading-[1.45] tracking-[-0.14px] font-[330] break-words">
              {shownError}
            </p>
            {canvaError && !error && (
              <button
                type="button"
                onClick={refreshStatus}
                className="rounded-[50px] bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)] px-[18px] min-h-[36px] text-[16px] font-medium inline-flex items-center gap-1.5 hover:bg-[var(--cleo-surface-soft)] transition-colors cursor-pointer shrink-0"
              >
                <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                Retry
              </button>
            )}
            <button
              type="button"
              onClick={() => updateRun({ error: null })}
              aria-label="Dismiss publish error"
              className="w-8 h-8 rounded-full inline-flex items-center justify-center hover:bg-[var(--cleo-surface-soft)] transition-colors cursor-pointer shrink-0"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        )}

        {/* Main publish row */}
        <div className="p-4 flex flex-wrap items-center gap-x-5 gap-y-3">
          {/* Run identity */}
          <div className="flex items-center gap-2 min-w-0">
            <span className="font-mono text-[12px] uppercase tracking-[0.6px]">Run</span>
            <code className="font-mono text-[12px] tracking-[0.6px] bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)] rounded-[6px] px-2 py-1 max-w-[160px] truncate">
              {runId ?? '—'}
            </code>
            <button
              type="button"
              onClick={handleCopyRunId}
              disabled={!runId}
              aria-label={copiedRunId ? 'Run id copied' : 'Copy run id'}
              title="Copy run id"
              className="w-9 h-9 rounded-full bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)] inline-flex items-center justify-center hover:bg-[var(--cleo-surface-soft)] transition-colors cursor-pointer disabled:opacity-40"
            >
              {copiedRunId ? (
                <Check className="w-3.5 h-3.5" aria-hidden="true" />
              ) : (
                <Copy className="w-3.5 h-3.5" aria-hidden="true" />
              )}
            </button>
          </div>

          {/* Rendered thumbnails */}
          {runId && availableFormats.length > 0 && (
            <div className="flex items-center gap-2" role="group" aria-label="Rendered outputs">
              {availableFormats.map((format) => {
                const selected = activeAspect === format;
                return (
                  <button
                    key={format}
                    type="button"
                    onClick={() => onSelectAspect(format)}
                    aria-pressed={selected}
                    aria-label={`Show ${format} render`}
                    title={`${format} render`}
                    className={`rounded-[8px] p-0.5 bg-[var(--cleo-canvas)] transition-all cursor-pointer ${
                      selected
                        ? 'outline outline-2 outline-[var(--cleo-primary)]'
                        : 'border border-black/10 hover:border-black/40'
                    }`}
                  >
                    <img
                      src={renderedImageUrls[format]}
                      alt={`${format} render`}
                      className="w-9 h-9 rounded-[6px] object-cover bg-white pointer-events-none"
                    />
                  </button>
                );
              })}
            </div>
          )}

          {/* Format pills (pricing-tab tokens: selected = primary) */}
          <div className="flex items-center gap-1.5" role="group" aria-label="Publish formats">
            {availableFormats.map((format) => {
              const selected = formats.includes(format);
              return (
                <button
                  key={format}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => toggleFormat(format)}
                  className={`rounded-[50px] px-4 min-h-[36px] font-mono text-[12px] uppercase tracking-[0.6px] transition-colors cursor-pointer ${
                    selected
                      ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)]'
                      : 'bg-[var(--cleo-canvas)] text-[var(--cleo-ink)] border border-[var(--cleo-hairline)] hover:border-black/40'
                  }`}
                >
                  {format}
                </button>
              );
            })}
            {availableFormats.length === 0 && (
              <span className="font-mono text-[12px] uppercase tracking-[0.6px] opacity-70">
                {runId ? 'No renders yet' : 'Formats appear after you generate'}
              </span>
            )}
          </div>

          {/* Variant readout */}
          <span className="font-mono text-[12px] uppercase tracking-[0.6px]">
            Variant {activeVariant === 'B' ? 'B' : 'A'}
          </span>

          {/* Unapproved override */}
          {overrideNeeded && (
            <label className="inline-flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                className="peer sr-only"
                checked={allowUnapproved}
                onChange={(event) => updateRun({ allowUnapproved: event.target.checked })}
              />
              <span
                aria-hidden="true"
                className="w-[18px] h-[18px] rounded-[4px] border border-black/40 bg-[var(--cleo-canvas)] inline-flex items-center justify-center peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-[var(--cleo-primary)]"
              >
                {allowUnapproved && <Check className="w-3 h-3" aria-hidden="true" />}
              </span>
              <span className="font-mono text-[12px] uppercase tracking-[0.6px]">
                Publish unapproved run
              </span>
            </label>
          )}

          {/* Progress readout */}
          {publishing && (
            <span
              className="font-mono text-[12px] uppercase tracking-[0.6px] inline-flex items-center gap-1.5"
              role="status"
              aria-live="polite"
            >
              <LoaderCircle className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
              {job
                ? `Job ${job.job_id} · ${job.results.length}/${formats.length} done`
                : 'Starting publish job…'}
            </span>
          )}

          <div className="flex items-center gap-2 ml-auto">
            {publishing && (
              <button
                type="button"
                onClick={() => abortRef.current?.abort()}
                className="rounded-[50px] bg-[var(--cleo-canvas)] text-[var(--cleo-ink)] border border-[var(--cleo-hairline)] px-[18px] min-h-[44px] text-[16px] font-medium hover:bg-[var(--cleo-surface-soft)] transition-colors cursor-pointer"
              >
                Cancel
              </button>
            )}
            {primaryAction}
          </div>
        </div>

        {/* Publish results */}
        {job && job.status !== 'running' && (
          <div className="px-3 pb-3">
            <PublishResults key={job.job_id} job={job} />
          </div>
        )}
      </section>
    </div>
  );
};
