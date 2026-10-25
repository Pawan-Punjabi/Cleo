import React, { useEffect, useRef, useState } from 'react';
import {
  Palette,
  Image as ImageIcon,
  CheckCircle2,
  RefreshCw,
  X,
  ChevronDown
} from 'lucide-react';
import {
  BRAND_KIT_FONT_FAMILIES,
  BRAND_KIT_MAX_DISCLAIMER,
  BRAND_KIT_MAX_LOGO_BYTES,
  BRAND_KIT_STORAGE_KEY,
  createBrandKit,
  getBrandKit,
  writeStoredBrandId
} from '../lib/brandKitApi';
import type { BrandKitApiError, BrandKitResponse } from '../lib/brandKitApi';

interface BrandKitVaultProps {
  brandId: string;
  onBrandKitChange: (brandId: string) => void;
  /** Controlled by the sidebar's single-open accordion when provided. */
  open?: boolean;
  onToggle?: () => void;
}

type FieldKey = 'brandName' | 'logo' | 'fontFamily' | 'disclaimer';
type FieldErrors = Partial<Record<FieldKey, string>>;

/** §4 error codes → the field they describe. `invalid_hex` is a form-level error (it can name either colour). */
const BRAND_KIT_ERROR_FIELD: Record<string, FieldKey> = {
  invalid_brand_name: 'brandName',
  invalid_logo: 'logo',
  invalid_font_family: 'fontFamily',
  disclaimer_too_long: 'disclaimer',
};

const errorText = 'mt-1 text-[10px] text-[var(--studio-danger)] leading-relaxed';
const labelClass = 'text-[10px] font-medium text-black/60 mb-1 block';
const inputClass = 'w-full px-2.5 py-1.5 rounded-[8px] studio-input';

export const BrandKitVault: React.FC<BrandKitVaultProps> = ({ brandId, onBrandKitChange, open: openProp, onToggle }) => {
  // Controlled (sidebar accordion) or self-managed — both supported.
  const [localOpen, setLocalOpen] = useState(false);
  const expanded = openProp !== undefined ? openProp : localOpen;
  const toggle = () => (onToggle ? onToggle() : setLocalOpen((o) => !o));
  const [showForm, setShowForm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [hydrating, setHydrating] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [kit, setKit] = useState<BrandKitResponse | null>(null);

  const [brandName, setBrandName] = useState('');
  const [logoFile, setLogoFile] = useState<File | null>(null);
  const [logoPreview, setLogoPreview] = useState<string | null>(null);
  const [primaryHex, setPrimaryHex] = useState('');
  const [secondaryHex, setSecondaryHex] = useState('');
  const [fontFamily, setFontFamily] = useState('');
  const [disclaimer, setDisclaimer] = useState('');
  const logoInputRef = useRef<HTMLInputElement>(null);

  // Mount-only: re-hydrate the stored kit (§3.4 GET read-only) and keep App's
  // brand_id in sync. A stale id (404) clears the stored reference.
  useEffect(() => {
    const stored = brandId || (() => {
      try { return localStorage.getItem(BRAND_KIT_STORAGE_KEY) || ''; } catch { return ''; }
    })();
    if (!stored) return;
    let cancelled = false;
    setHydrating(true);
    getBrandKit(stored)
      .then((res) => {
        if (cancelled) return;
        setKit(res);
        onBrandKitChange(res.brand_id);
      })
      .catch((err: BrandKitApiError) => {
        if (cancelled) return;
        if (err.status === 404 || err.code === 'brand_not_found') {
          writeStoredBrandId('');
          onBrandKitChange('');
        }
      })
      .finally(() => {
        if (!cancelled) setHydrating(false);
      });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Object URL for the picked logo; revoked on change/unmount.
  useEffect(() => {
    if (!logoFile) {
      setLogoPreview(null);
      return;
    }
    const url = URL.createObjectURL(logoFile);
    setLogoPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [logoFile]);

  const clearField = (key: FieldKey) =>
    setFieldErrors((prev) => {
      const next = { ...prev };
      delete next[key];
      return next;
    });

  const handleLogoChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] || null;
    clearField('logo');
    if (!file) return;
    if (file.type !== 'image/png') {
      setFieldErrors((prev) => ({ ...prev, logo: 'Logo must be a PNG file.' }));
      return;
    }
    if (file.size > BRAND_KIT_MAX_LOGO_BYTES) {
      setFieldErrors((prev) => ({ ...prev, logo: 'Logo must be 10 MB or smaller.' }));
      return;
    }
    setLogoFile(file);
  };

  const handleStartNewKit = () => {
    setFormError(null);
    setFieldErrors({});
    setShowForm(true);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    const nextErrors: FieldErrors = {};
    if (!brandName.trim()) nextErrors.brandName = 'Brand name is required.';
    else if (brandName.trim().length > 80) nextErrors.brandName = 'Brand name must be 1–80 characters.';

    if (logoFile) {
      if (logoFile.type !== 'image/png') nextErrors.logo = 'Logo must be a PNG file.';
      else if (logoFile.size > BRAND_KIT_MAX_LOGO_BYTES) nextErrors.logo = 'Logo must be 10 MB or smaller.';
    }

    if (disclaimer.length > BRAND_KIT_MAX_DISCLAIMER) {
      nextErrors.disclaimer = `Disclaimer must be ${BRAND_KIT_MAX_DISCLAIMER} characters or fewer.`;
    }

    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      return;
    }
    setFieldErrors({});
    setSubmitting(true);

    try {
      const res = await createBrandKit({
        brandName,
        logoFile,
        primaryHex,
        secondaryHex,
        fontFamily,
        defaultDisclaimer: disclaimer
      });
      writeStoredBrandId(res.brand_id);
      setKit(res);
      setBrandName(res.brand_name);
      setPrimaryHex(res.primary_hex || '');
      setSecondaryHex(res.secondary_hex || '');
      setFontFamily(res.font_family_preference || '');
      setDisclaimer(res.default_disclaimer || '');
      setShowForm(false);
      onBrandKitChange(res.brand_id);
    } catch (err) {
      const apiErr = err as BrandKitApiError;
      if (apiErr.status === 422) {
        // Framework shape: brand_name missing from the request.
        setFormError('Brand name is required (1–80 characters).');
      } else {
        const field = BRAND_KIT_ERROR_FIELD[apiErr.code];
        if (field) setFieldErrors((prev) => ({ ...prev, [field]: apiErr.message }));
        else setFormError(apiErr.message || 'Could not save the brand kit.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="rounded-[12px] border border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)] overflow-hidden">
      <button
        type="button"
        onClick={toggle}
        className="w-full flex items-center justify-between px-2.5 py-2 bg-[var(--cleo-surface-soft)] hover:bg-[var(--cleo-hairline-soft)] transition-colors cursor-pointer"
      >
        <span className="flex items-center space-x-1.5 text-[11px] font-semibold text-[var(--cleo-ink)] truncate">
          <Palette className="w-3.5 h-3.5 text-[var(--cleo-primary)]" />
          <span>Brand Kit Vault</span>
        </span>
        <span className="flex items-center space-x-1.5 shrink-0">
          <span
            className={`text-[9px] font-mono px-1.5 py-0.5 rounded-[4px] bg-[var(--cleo-canvas)] border ${
              kit
                ? 'text-[var(--cleo-success)] border-[#bfe3cb]'
                : 'text-black/50 border-[var(--cleo-hairline)]'
            }`}
          >
            {kit ? 'Saved' : hydrating ? 'Loading…' : 'Not set'}
          </span>
          <ChevronDown
            className={`w-3.5 h-3.5 text-black/40 transition-transform duration-200 ${expanded ? 'rotate-0' : '-rotate-90'}`}
          />
        </span>
      </button>

      {/* Smooth expand/collapse via the 0fr -> 1fr grid-rows trick. */}
      <div
        className="grid"
        style={{
          gridTemplateRows: expanded ? '1fr' : '0fr',
          transition: 'grid-template-rows 220ms cubic-bezier(0.4, 0, 0.2, 1)',
        }}
      >
        <div className="overflow-hidden min-h-0">
          <div className="p-2.5 space-y-2.5">

      {hydrating && !kit && (
        <p className="text-[10px] text-black/45 flex items-center gap-1.5">
          <RefreshCw className="w-3 h-3 animate-spin" />
          Loading saved kit…
        </p>
      )}

      {/* Persisted kit summary — logo_url preview (§3.4). */}
      {kit && !showForm && (
        <div className="space-y-2">
          <div className="flex items-center gap-2.5">
            {kit.logo_url ? (
              <img
                src={kit.logo_url}
                alt={`${kit.brand_name} logo`}
                className="w-11 h-11 object-contain rounded-[8px] bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)] p-1"
              />
            ) : (
              <div className="w-11 h-11 rounded-[8px] bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)] flex items-center justify-center text-black/30">
                <ImageIcon className="w-4 h-4" />
              </div>
            )}
            <div className="min-w-0 flex-1">
              <p className="text-[11px] font-medium text-[var(--cleo-ink)] truncate">{kit.brand_name}</p>
              <p className="text-[9px] font-mono text-black/45 truncate">{kit.brand_id}</p>
            </div>
            <span className="text-[9px] px-1.5 py-0.5 rounded-[6px] bg-[#e7f4ec] text-[var(--cleo-success)] font-mono flex items-center gap-1 shrink-0">
              <CheckCircle2 className="w-3 h-3" />
              Saved
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div className="flex items-center gap-1.5 p-1.5 rounded-[8px] bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)]">
              <span
                className="w-3.5 h-3.5 rounded-[4px] border border-black/10 shrink-0"
                style={{ backgroundColor: kit.primary_hex || 'transparent' }}
              />
              <span className="text-[10px] font-mono text-black/60 truncate">{kit.primary_hex || '—'}</span>
            </div>
            <div className="flex items-center gap-1.5 p-1.5 rounded-[8px] bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)]">
              <span
                className="w-3.5 h-3.5 rounded-[4px] border border-black/10 shrink-0"
                style={{ backgroundColor: kit.secondary_hex || 'transparent' }}
              />
              <span className="text-[10px] font-mono text-black/60 truncate">{kit.secondary_hex || '—'}</span>
            </div>
          </div>

          <p className="text-[10px] text-black/60">
            <span className="font-medium text-black/70">Font:</span> {kit.font_family_preference || '—'}
          </p>
          {kit.default_disclaimer && (
            <p className="text-[10px] text-black/60 line-clamp-2">
              <span className="font-medium text-black/70">Disclaimer:</span> {kit.default_disclaimer}
            </p>
          )}

          <button
            type="button"
            onClick={handleStartNewKit}
            className="w-full py-1.5 px-3 rounded-[50px] bg-[var(--cleo-canvas)] hover:bg-[var(--cleo-hairline-soft)] border border-[var(--cleo-hairline)] text-[var(--cleo-ink)] font-medium text-[10px] flex items-center justify-center space-x-1.5 transition-all cursor-pointer"
          >
            <RefreshCw className="w-3 h-3" />
            <span>New / replace kit</span>
          </button>
        </div>
      )}

      {/* Create-kit form (REQ-9.1 AC1). */}
      {(!kit || showForm) && (
        <form onSubmit={handleSubmit} className="space-y-2">
          <div>
            <label htmlFor="bk-brand-name" className={labelClass}>
              Brand Name <span className="text-[var(--studio-danger)]">*</span>
            </label>
            <input
              id="bk-brand-name"
              type="text"
              value={brandName}
              onChange={(e) => { setBrandName(e.target.value); clearField('brandName'); }}
              className={inputClass}
              aria-label="Brand name"
              required
            />
            {fieldErrors.brandName && <p className={errorText}>{fieldErrors.brandName}</p>}
          </div>

          <div>
            <span className={labelClass}>Logo (transparent PNG, ≤10 MB)</span>
            <label className="flex items-center justify-center space-x-1.5 py-2 border border-dashed border-[var(--cleo-hairline)] hover:border-[var(--cleo-primary)] rounded-[8px] cursor-pointer bg-[var(--cleo-canvas)] transition-colors text-[10px] text-black/60 hover:text-[var(--cleo-ink)]">
              <ImageIcon className="w-3.5 h-3.5 text-[var(--cleo-primary)]" />
              <span className="truncate">{logoFile ? logoFile.name : 'Upload transparent PNG'}</span>
              <input
                ref={logoInputRef}
                type="file"
                accept="image/png"
                onChange={handleLogoChange}
                className="hidden"
                aria-label="Brand logo PNG"
              />
            </label>
            {logoPreview && (
              <div className="mt-1.5 flex items-center gap-2">
                <img
                  src={logoPreview}
                  alt="Logo preview"
                  className="w-9 h-9 object-contain rounded-[6px] bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)] p-1"
                />
                <button
                  type="button"
                  onClick={() => { setLogoFile(null); if (logoInputRef.current) logoInputRef.current.value = ''; }}
                  className="text-[10px] text-black/60 hover:text-[var(--studio-danger)] flex items-center gap-1 transition-colors cursor-pointer"
                >
                  <X className="w-3 h-3" />
                  Remove
                </button>
              </div>
            )}
            {fieldErrors.logo && <p className={errorText}>{fieldErrors.logo}</p>}
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="bk-primary" className={labelClass}>Primary Hex</label>
              <div className="flex items-center gap-1.5">
                <span
                  className="w-6 h-6 rounded-[6px] border border-black/10 shrink-0"
                  style={{ backgroundColor: primaryHex || 'transparent' }}
                />
                <input
                  id="bk-primary"
                  type="text"
                  value={primaryHex}
                  onChange={(e) => setPrimaryHex(e.target.value)}
                  placeholder="#0f172a"
                  className={inputClass}
                  aria-label="Primary brand hex"
                />
              </div>
            </div>
            <div>
              <label htmlFor="bk-secondary" className={labelClass}>Secondary Hex</label>
              <div className="flex items-center gap-1.5">
                <span
                  className="w-6 h-6 rounded-[6px] border border-black/10 shrink-0"
                  style={{ backgroundColor: secondaryHex || 'transparent' }}
                />
                <input
                  id="bk-secondary"
                  type="text"
                  value={secondaryHex}
                  onChange={(e) => setSecondaryHex(e.target.value)}
                  placeholder="#38bdf8"
                  className={inputClass}
                  aria-label="Secondary brand hex"
                />
              </div>
            </div>
          </div>

          <div>
            <label htmlFor="bk-font" className={labelClass}>Font Family</label>
            <select
              id="bk-font"
              value={fontFamily}
              onChange={(e) => { setFontFamily(e.target.value); clearField('fontFamily'); }}
              className={inputClass}
              aria-label="Brand font family"
            >
              <option value="">Default (unset)</option>
              {BRAND_KIT_FONT_FAMILIES.map((f) => (
                <option key={f} value={f}>{f}</option>
              ))}
            </select>
            {fieldErrors.fontFamily && <p className={errorText}>{fieldErrors.fontFamily}</p>}
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label htmlFor="bk-disclaimer" className="text-[10px] font-medium text-black/60">Default Disclaimer</label>
              <span className={`text-[9px] font-mono ${disclaimer.length > BRAND_KIT_MAX_DISCLAIMER ? 'text-[var(--studio-danger)]' : 'text-black/45'}`}>
                {disclaimer.length}/{BRAND_KIT_MAX_DISCLAIMER}
              </span>
            </div>
            <textarea
              id="bk-disclaimer"
              value={disclaimer}
              onChange={(e) => { setDisclaimer(e.target.value); clearField('disclaimer'); }}
              rows={2}
              className={`${inputClass} resize-none`}
              aria-label="Default legal disclaimer"
            />
            {fieldErrors.disclaimer && <p className={errorText}>{fieldErrors.disclaimer}</p>}
          </div>

          {formError && (
            <p role="alert" className="text-[10px] text-[var(--studio-danger)] leading-relaxed">{formError}</p>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full py-2 px-3 rounded-[50px] bg-[var(--cleo-primary)] hover:bg-[#1a1a1a] active:scale-[0.98] text-[var(--cleo-on-primary)] font-medium text-[11px] flex items-center justify-center space-x-1.5 disabled:opacity-50 transition-all cursor-pointer"
          >
            {submitting ? (
              <>
                <div className="w-3 h-3 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                <span>Saving…</span>
              </>
            ) : (
              <>
                <CheckCircle2 className="w-3.5 h-3.5 opacity-90" />
                <span>Save Brand Kit</span>
              </>
            )}
          </button>
        </form>
      )}
          </div>
        </div>
      </div>
    </div>
  );
};

export default BrandKitVault;
