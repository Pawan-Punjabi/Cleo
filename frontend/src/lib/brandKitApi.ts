/**
 * Brand Kit Vault client (REQ-9, docs/api-contract-v1.md §3.4).
 *
 * Mirrors the contract exactly — no invented keys. There is no list endpoint
 * in v1 (D8): the client retains the brand_id it was issued and re-hydrates
 * the kit via the read-only GET route.
 */

/** §3.4 `BrandKitResponse` — optionals are `null` when unset. */
export interface BrandKitResponse {
  status: string;
  brand_id: string;
  brand_name: string;
  logo_url: string | null;
  primary_hex: string | null;
  secondary_hex: string | null;
  font_family_preference: string | null;
  default_disclaimer: string | null;
}

export interface BrandKitFormValues {
  brandName: string;
  logoFile: File | null;
  primaryHex: string;
  secondaryHex: string;
  fontFamily: string;
  defaultDisclaimer: string;
}

/** §3.4 error codes returned as `detail: {code, message}`. */
export type BrandKitErrorCode =
  | 'invalid_brand_name'
  | 'invalid_hex'
  | 'invalid_logo'
  | 'invalid_font_family'
  | 'disclaimer_too_long'
  | 'brand_not_found';

export interface BrandKitApiError extends Error {
  code: string;
  status: number;
}

/** §3.4 canonical font families (case-insensitive on the server). */
export const BRAND_KIT_FONT_FAMILIES = [
  'Plus Jakarta Sans',
  'Playfair Display',
  'Outfit',
  'JetBrains Mono',
] as const;

export const BRAND_KIT_STORAGE_KEY = 'cleo.brandKitId';
export const BRAND_KIT_MAX_LOGO_BYTES = 10 * 1024 * 1024;
export const BRAND_KIT_MAX_DISCLAIMER = 300;

export const readStoredBrandId = (): string => {
  try {
    return localStorage.getItem(BRAND_KIT_STORAGE_KEY) || '';
  } catch {
    return '';
  }
};

export const writeStoredBrandId = (brandId: string): void => {
  try {
    if (brandId) localStorage.setItem(BRAND_KIT_STORAGE_KEY, brandId);
    else localStorage.removeItem(BRAND_KIT_STORAGE_KEY);
  } catch {
    /* storage unavailable; in-memory state still applies */
  }
};

/** Accepts both §2/§4 shapes: `detail` string, or `detail: {code,message}`. */
export const readBrandKitDetail = (data: unknown): { code: string; message: string } | null => {
  if (!data || typeof data !== 'object') return null;
  const detail = (data as Record<string, unknown>).detail;
  if (typeof detail === 'string') return { code: '', message: detail };
  if (detail && typeof detail === 'object') {
    const d = detail as Record<string, unknown>;
    if (typeof d.message === 'string') {
      return { code: typeof d.code === 'string' ? d.code : '', message: d.message };
    }
  }
  return null;
};

const toApiError = (res: Response, data: unknown): BrandKitApiError => {
  const detail = readBrandKitDetail(data);
  const err = new Error(detail?.message || `Request failed (${res.status}).`) as BrandKitApiError;
  err.code = detail?.code || '';
  err.status = res.status;
  return err;
};

/** §3.4 POST /api/brand-kit — multipart/form-data, create-only (no upsert). */
export async function createBrandKit(values: BrandKitFormValues): Promise<BrandKitResponse> {
  const form = new FormData();
  form.append('brand_name', values.brandName.trim());
  if (values.logoFile) form.append('logo_file', values.logoFile);
  if (values.primaryHex.trim()) form.append('primary_hex', values.primaryHex.trim());
  if (values.secondaryHex.trim()) form.append('secondary_hex', values.secondaryHex.trim());
  if (values.fontFamily.trim()) form.append('font_family_preference', values.fontFamily.trim());
  if (values.defaultDisclaimer.trim()) form.append('default_disclaimer', values.defaultDisclaimer.trim());

  const res = await fetch('/api/brand-kit', { method: 'POST', body: form });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw toApiError(res, data);
  return data as BrandKitResponse;
}

/** §3.4 GET /api/brand-kit/{brand_id} — read-only companion; 404 when unknown. */
export async function getBrandKit(brandId: string): Promise<BrandKitResponse> {
  const res = await fetch(`/api/brand-kit/${encodeURIComponent(brandId)}`);
  const data = await res.json().catch(() => null);
  if (!res.ok) throw toApiError(res, data);
  return data as BrandKitResponse;
}
