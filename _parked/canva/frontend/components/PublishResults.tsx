import React, { useEffect, useRef, useState } from 'react';
import {
  Check,
  ExternalLink,
  FileDown,
  FileImage,
  LoaderCircle,
  TriangleAlert,
  X,
} from 'lucide-react';
import type { ExportFormat, PublishJob, PublishResult } from '../lib/canvaApi';
import {
  errorMessage,
  fetchExportJob,
  humanErrorMessage,
  isAbortError,
  pollUntil,
  startExport,
} from '../lib/canvaApi';

interface PublishResultsProps {
  job: PublishJob;
}

interface ExportEntry {
  status: 'running' | 'completed' | 'failed';
  urls: string[];
  error: string | null;
}

const JOB_STATUS_LABELS: Record<PublishJob['status'], string> = {
  running: 'Running',
  completed: 'Completed',
  partial: 'Partially published',
  failed: 'Failed',
};

const ResultThumb: React.FC<{ src: string | null; alt: string }> = ({ src, alt }) => {
  const [broken, setBroken] = useState(false);
  if (!src || broken) return null;
  return (
    <img
      src={src}
      alt={alt}
      loading="lazy"
      referrerPolicy="no-referrer"
      onError={() => setBroken(true)}
      className="w-9 h-9 rounded-[6px] object-cover border border-[var(--cleo-hairline)] bg-[var(--cleo-surface-soft)] shrink-0"
    />
  );
};

export const PublishResults: React.FC<PublishResultsProps> = ({ job }) => {
  const abortRef = useRef<AbortController | null>(null);
  const [exports, setExports] = useState<Record<string, ExportEntry>>({});

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const successes = job.results.filter((result) => result.status === 'success').length;

  const runExport = async (result: PublishResult, format: ExportFormat) => {
    if (!result.design_id) return;
    const key = `${result.format}-${result.variant}-${format}`;
    const controller = new AbortController();
    abortRef.current = controller;
    setExports((current) => ({
      ...current,
      [key]: { status: 'running', urls: [], error: null },
    }));
    try {
      const started = await startExport(result.design_id, format);
      const finished = await pollUntil(
        (signal) => fetchExportJob(started.job_id, signal),
        (value) => value.status !== 'running',
        { signal: controller.signal }
      );
      if (finished.status === 'completed') {
        setExports((current) => ({
          ...current,
          [key]: {
            status: 'completed',
            urls: finished.download_urls,
            error: finished.error ? humanErrorMessage(finished.error.code, finished.error.message) : null,
          },
        }));
      } else {
        setExports((current) => ({
          ...current,
          [key]: {
            status: 'failed',
            urls: [],
            error: finished.error
              ? humanErrorMessage(finished.error.code, finished.error.message)
              : 'The export failed.',
          },
        }));
      }
    } catch (err) {
      if (!isAbortError(err)) {
        setExports((current) => ({
          ...current,
          [key]: { status: 'failed', urls: [], error: errorMessage(err, 'The export failed.') },
        }));
      }
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
      }
    }
  };

  return (
    <section
      aria-label="Canva publish results"
      className="rounded-[24px] bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)] p-4 space-y-3"
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <span className="font-mono text-[12px] uppercase tracking-[0.6px]">Publish results</span>
        <span className="inline-flex items-center gap-1.5 font-mono text-[12px] uppercase tracking-[0.6px] rounded-[50px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] px-3 py-1">
          <span
            aria-hidden="true"
            className={`w-2 h-2 rounded-full ${
              job.status === 'completed'
                ? 'bg-[var(--cleo-success)]'
                : job.status === 'partial'
                  ? 'bg-[var(--cleo-accent-magenta)]'
                  : 'bg-[var(--cleo-ink)]'
            }`}
          />
          {JOB_STATUS_LABELS[job.status]}
        </span>
        <span className="font-mono text-[12px] uppercase tracking-[0.6px]" role="status" aria-live="polite">
          {successes}/{job.results.length} designs created · {job.job_id}
        </span>
      </div>

      {job.error && (
        <p
          className="flex items-start gap-2 text-[16px] leading-[1.45] tracking-[-0.14px] font-[330]"
          role="alert"
        >
          <TriangleAlert className="w-4 h-4 shrink-0 mt-1" aria-hidden="true" />
          {humanErrorMessage(job.error.code, job.error.message)}
        </p>
      )}

      <ul className="space-y-2">
        {job.results.map((result) => {
          const key = `${result.format}-${result.variant}`;
          const exportKey = (format: ExportFormat) => `${result.format}-${result.variant}-${format}`;
          const png = exports[exportKey('png')];
          const pdf = exports[exportKey('pdf')];
          const succeeded = result.status === 'success';
          return (
            <li
              key={key}
              className="rounded-[8px] border border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)] p-3 space-y-2"
            >
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <span className="font-mono text-[12px] uppercase tracking-[0.6px] rounded-[6px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] px-2 py-1">
                  {result.format} · {result.variant}
                </span>
                {succeeded ? (
                  <span className="inline-flex items-center gap-1.5 text-[16px] leading-[1.45] tracking-[-0.14px] font-[330]">
                    <Check className="w-4 h-4 text-[var(--cleo-success)]" aria-hidden="true" />
                    Published
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1.5 text-[16px] leading-[1.45] tracking-[-0.14px] font-[330]">
                    <X className="w-4 h-4" aria-hidden="true" />
                    Failed
                  </span>
                )}

                <ResultThumb src={result.thumbnail_url} alt={`${result.format} ${result.variant} Canva design`} />

                {result.design_url && (
                  <a
                    href={result.design_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 text-[16px] leading-[1.45] tracking-[-0.14px] font-medium underline underline-offset-4 hover:no-underline"
                  >
                    Open in Canva
                    <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
                  </a>
                )}

                {result.design_id && (
                  <code className="font-mono text-[12px] tracking-[0.6px] max-w-[200px] truncate" title={result.design_id}>
                    {result.design_id}
                  </code>
                )}
              </div>

              {!succeeded && result.error && (
                <p className="flex items-start gap-2 text-[16px] leading-[1.45] tracking-[-0.14px] font-[330]" role="alert">
                  <TriangleAlert className="w-4 h-4 shrink-0 mt-1" aria-hidden="true" />
                  {humanErrorMessage(result.error.code, result.error.message)}
                </p>
              )}

              {succeeded && result.design_id && (
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => runExport(result, 'png')}
                    disabled={png?.status === 'running'}
                    className="rounded-[50px] bg-[var(--cleo-canvas)] text-[var(--cleo-ink)] border border-[var(--cleo-hairline)] px-[18px] min-h-[36px] text-[16px] font-medium inline-flex items-center gap-1.5 hover:bg-[var(--cleo-surface-soft)] transition-colors cursor-pointer disabled:opacity-50"
                  >
                    {png?.status === 'running' ? (
                      <LoaderCircle className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                    ) : (
                      <FileDown className="w-3.5 h-3.5" aria-hidden="true" />
                    )}
                    {png?.status === 'running' ? 'Exporting PNG…' : 'Export PNG'}
                  </button>

                  {result.format === 'A4' && (
                    <button
                      type="button"
                      onClick={() => runExport(result, 'pdf')}
                      disabled={pdf?.status === 'running'}
                      className="rounded-[50px] bg-[var(--cleo-canvas)] text-[var(--cleo-ink)] border border-[var(--cleo-hairline)] px-[18px] min-h-[36px] text-[16px] font-medium inline-flex items-center gap-1.5 hover:bg-[var(--cleo-surface-soft)] transition-colors cursor-pointer disabled:opacity-50"
                    >
                      {pdf?.status === 'running' ? (
                        <LoaderCircle className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                      ) : (
                        <FileImage className="w-3.5 h-3.5" aria-hidden="true" />
                      )}
                      {pdf?.status === 'running' ? 'Exporting PDF…' : 'Export PDF'}
                    </button>
                  )}

                  {png?.status === 'completed' && png.urls.length === 0 && (
                    <span className="font-mono text-[12px] uppercase tracking-[0.6px] opacity-70" role="status">
                      No PNG url returned
                    </span>
                  )}

                  {png?.status === 'completed' &&
                    png.urls.map((url, index) => (
                      <a
                        key={url}
                        href={url}
                        target="_blank"
                        rel="noreferrer"
                        download
                        className="rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] px-[18px] min-h-[36px] text-[16px] font-medium inline-flex items-center gap-1.5"
                      >
                        <FileDown className="w-3.5 h-3.5" aria-hidden="true" />
                        Download PNG{png.urls.length > 1 ? ` ${index + 1}` : ''}
                      </a>
                    ))}

                  {pdf?.status === 'completed' &&
                    pdf.urls.map((url, index) => (
                      <a
                        key={url}
                        href={url}
                        target="_blank"
                        rel="noreferrer"
                        download
                        className="rounded-[50px] bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] px-[18px] min-h-[36px] text-[16px] font-medium inline-flex items-center gap-1.5"
                      >
                        <FileImage className="w-3.5 h-3.5" aria-hidden="true" />
                        Download PDF{pdf.urls.length > 1 ? ` ${index + 1}` : ''}
                      </a>
                    ))}

                  {png?.status === 'failed' && png.error && (
                    <span className="inline-flex items-center gap-1.5 text-[16px] leading-[1.45] tracking-[-0.14px] font-[330]" role="alert">
                      <TriangleAlert className="w-4 h-4 shrink-0" aria-hidden="true" />
                      {png.error}
                    </span>
                  )}

                  {pdf?.status === 'failed' && pdf.error && (
                    <span className="inline-flex items-center gap-1.5 text-[16px] leading-[1.45] tracking-[-0.14px] font-[330]" role="alert">
                      <TriangleAlert className="w-4 h-4 shrink-0" aria-hidden="true" />
                      {pdf.error}
                    </span>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
};
