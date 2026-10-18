import { useCallback, useEffect, useState } from 'react';

export const PUBLISH_FORMATS = ['1:1', '9:16', '16:9', 'A4'] as const;
export const EXPORT_FORMATS = ['png', 'pdf'] as const;

export const CANVA_AUTHORIZE_URL = '/api/canva/oauth/authorize';
export const PUBLISH_POLL_INTERVAL_MS = 2000;
export const PUBLISH_POLL_TIMEOUT_MS = 120000;

export type PublishFormat = (typeof PUBLISH_FORMATS)[number];
export type ExportFormat = (typeof EXPORT_FORMATS)[number];
export type CanvaConnectionState = 'not_connected' | 'connected' | 'token_expired' | 'access_denied';
export type PublishJobStatus = 'running' | 'completed' | 'partial' | 'failed';
export type ExportJobStatus = 'running' | 'completed' | 'failed';

export interface CanvaApiMessage {
  code: string;
  message: string;
}

export interface CanvaStatus {
  connected: boolean;
  state: CanvaConnectionState;
  canva_user_id: string | null;
  scopes: string[];
  expires_at: string | null;
}

export interface PublishResult {
  format: string;
  variant: string;
  status: 'success' | 'failed';
  design_id: string | null;
  design_url: string | null;
  thumbnail_url: string | null;
  clean_product_asset_id: string | null;
  error: CanvaApiMessage | null;
}

export interface PublishJob {
  job_id: string;
  run_id: string;
  status: PublishJobStatus;
  results: PublishResult[];
  error: CanvaApiMessage | null;
}

export interface ExportJob {
  job_id: string;
  status: ExportJobStatus;
  download_urls: string[];
  error: CanvaApiMessage | null;
}

export interface PublishRequestBody {
  run_id: string;
  formats: string[];
  variant: 'A' | 'B';
  allow_unapproved: boolean;
  strategy: 'image';
}

export interface CanvaNotice {
  kind: 'success' | 'warning' | 'error';
  message: string;
}

export class CanvaApiError extends Error {
  code: string;
  status: number;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = 'CanvaApiError';
    this.code = code;
    this.status = status;
  }
}

const ERROR_MESSAGES: Record<string, string> = {
  token_expired: 'Your Canva session expired. Reconnect your account.',
  insufficient_scope: "CLEO's Canva access is missing a permission. Disconnect and reconnect Canva.",
  plan_restricted: "Your Canva plan doesn't support this action. Try PNG instead of PDF.",
  rate_limited: 'Canva is rate-limiting CLEO. Wait a minute and retry.',
  canva_job_failed: "Canva couldn't create the design.",
  access_denied: 'Authorization was declined. CLEO has no access to your Canva.',
  canva_unreachable: "Couldn't reach Canva. Check connectivity and retry.",
  backend_unreachable: "Couldn't reach the CLEO backend. Make sure it is running, then retry.",
  unauthorized: 'This backend requires an API key that CLEO did not send.',
  not_approved: 'This run is not approved. Tick the override to publish anyway.',
  run_not_found: 'No persisted renders were found for this run. Generate the poster again.',
  unsupported_format: 'One of the selected formats is not supported.',
  unsupported_strategy: 'That publish strategy is not available in v1.',
  job_not_found: 'This Canva job no longer exists. Start it again.',
  poll_timeout: 'The Canva job did not finish in time. It may still be running — check your Canva account.',
};

const REDIRECT_NOTICES: Record<string, CanvaNotice> = {
  connected: { kind: 'success', message: 'Canva account connected. You can publish this run now.' },
  access_denied: { kind: 'warning', message: 'Authorization was declined. CLEO has no access to your Canva.' },
  error: { kind: 'error', message: 'The Canva connection could not be completed. Try connecting again.' },
};

export function humanErrorMessage(code: string, fallback: string): string {
  return ERROR_MESSAGES[code] ?? fallback;
}

export function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof CanvaApiError) {
    return humanErrorMessage(error.code, error.message);
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return fallback;
}

export function isAbortError(error: unknown): boolean {
  if (error instanceof CanvaApiError) {
    return error.code === 'aborted';
  }
  return error instanceof DOMException && error.name === 'AbortError';
}

function readStoredApiKey(): string | null {
  try {
    return window.localStorage.getItem('cleo_api_key');
  } catch {
    return null;
  }
}

function defaultHeaders(): Record<string, string> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  const apiKey = readStoredApiKey();
  if (apiKey) {
    headers['X-API-Key'] = apiKey;
  }
  return headers;
}

async function toApiError(response: Response): Promise<CanvaApiError> {
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  const detail = (payload as { detail?: unknown } | null)?.detail;
  const record = (
    typeof detail === 'object' && detail !== null ? detail : payload
  ) as Record<string, unknown> | null;
  const code = typeof record?.code === 'string' ? record.code : `http_${response.status}`;
  if (typeof record?.code !== 'string' && response.status >= 500) {
    // A 5xx without an API error body is the dev proxy / gateway failing, i.e.
    // the CLEO backend is not reachable. Backend-generated 5xx responses carry
    // a {code, message} body and keep their specific code instead.
    return new CanvaApiError(response.status, 'backend_unreachable', ERROR_MESSAGES.backend_unreachable);
  }
  const message =
    typeof record?.message === 'string'
      ? record.message
      : typeof detail === 'string'
        ? detail
        : `Request failed with status ${response.status}.`;
  return new CanvaApiError(response.status, code, message);
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers: { ...defaultHeaders(), ...(init.headers ?? {}) },
    });
  } catch {
    throw new CanvaApiError(0, 'backend_unreachable', ERROR_MESSAGES.backend_unreachable);
  }
  if (!response.ok) {
    throw await toApiError(response);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export function fetchCanvaStatus(signal?: AbortSignal): Promise<CanvaStatus> {
  return request<CanvaStatus>('/api/canva/status', { method: 'GET', signal });
}

export function disconnectCanva(): Promise<{ connected: boolean; state: CanvaConnectionState }> {
  return request('/api/canva/disconnect', { method: 'POST' });
}

export function startPublish(body: PublishRequestBody): Promise<{ job_id: string; status: 'running' }> {
  return request('/api/canva/publish', { method: 'POST', body: JSON.stringify(body) });
}

export function fetchPublishJob(jobId: string, signal?: AbortSignal): Promise<PublishJob> {
  return request<PublishJob>(`/api/canva/publish/${encodeURIComponent(jobId)}`, { method: 'GET', signal });
}

export function startExport(designId: string, format: ExportFormat): Promise<{ job_id: string; status: 'running' }> {
  return request('/api/canva/export', {
    method: 'POST',
    body: JSON.stringify({ design_id: designId, format }),
  });
}

export function fetchExportJob(jobId: string, signal?: AbortSignal): Promise<ExportJob> {
  return request<ExportJob>(`/api/canva/export/${encodeURIComponent(jobId)}`, { method: 'GET', signal });
}

export async function beginCanvaConnection(): Promise<void> {
  let response: Response;
  try {
    response = await fetch(CANVA_AUTHORIZE_URL, { method: 'GET', redirect: 'manual', headers: defaultHeaders() });
  } catch {
    throw new CanvaApiError(0, 'backend_unreachable', ERROR_MESSAGES.backend_unreachable);
  }
  const isRedirect = response.type === 'opaqueredirect' || response.status === 0;
  if (!isRedirect) {
    throw await toApiError(response);
  }
  window.location.assign(CANVA_AUTHORIZE_URL);
}

function delay(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    const onAbort = () => {
      clearTimeout(timer);
      reject(new CanvaApiError(0, 'aborted', 'Polling cancelled.'));
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    if (signal?.aborted) {
      onAbort();
      return;
    }
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

export interface PollOptions<T> {
  intervalMs?: number;
  timeoutMs?: number;
  onTick?: (value: T) => void;
  signal?: AbortSignal;
}

export async function pollUntil<T>(
  fetchValue: (signal?: AbortSignal) => Promise<T>,
  isTerminal: (value: T) => boolean,
  options: PollOptions<T> = {},
): Promise<T> {
  const { intervalMs = PUBLISH_POLL_INTERVAL_MS, timeoutMs = PUBLISH_POLL_TIMEOUT_MS, onTick, signal } = options;
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const value = await fetchValue(signal);
    onTick?.(value);
    if (isTerminal(value)) {
      return value;
    }
    if (Date.now() >= deadline) {
      throw new CanvaApiError(0, 'poll_timeout', ERROR_MESSAGES.poll_timeout);
    }
    await delay(intervalMs, signal);
  }
}

function readRedirectNotice(): CanvaNotice | null {
  if (typeof window === 'undefined') return null;
  const flag = new URLSearchParams(window.location.search).get('canva');
  return flag ? (REDIRECT_NOTICES[flag] ?? null) : null;
}

function clearRedirectFlag(): void {
  const params = new URLSearchParams(window.location.search);
  if (!params.has('canva')) return;
  params.delete('canva');
  const query = params.toString();
  window.history.replaceState(
    null,
    '',
    `${window.location.pathname}${query ? `?${query}` : ''}${window.location.hash}`,
  );
}

const STATUS_ERROR_FALLBACK = 'Could not read the Canva connection status.';

export function useCanvaStatus() {
  const [status, setStatus] = useState<CanvaStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Read the OAuth redirect flag lazily so the notice is correct on the first
  // render and no setState is needed inside an effect.
  const [notice, setNotice] = useState<CanvaNotice | null>(readRedirectNotice);

  const refresh = useCallback(async () => {
    try {
      const next = await fetchCanvaStatus();
      setStatus(next);
      setError(null);
    } catch (err) {
      setError(errorMessage(err, STATUS_ERROR_FALLBACK));
    }
  }, []);

  const dismissNotice = useCallback(() => setNotice(null), []);

  // Initial load: the fetch is an explicit external-system sync, and every
  // state write happens in the promise callbacks, never synchronously.
  useEffect(() => {
    clearRedirectFlag();
    let active = true;
    fetchCanvaStatus()
      .then((next) => {
        if (!active) return;
        setStatus(next);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(errorMessage(err, STATUS_ERROR_FALLBACK));
      });
    return () => {
      active = false;
    };
  }, []);

  // Derived: the first request is in flight until either status or error lands.
  const loading = status === null && error === null;

  return { status, loading, error, notice, dismissNotice, refresh };
}
