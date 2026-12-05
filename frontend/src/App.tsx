import { useState, useEffect } from 'react';
import confetti from 'canvas-confetti';
import { StudioHeader } from './components/StudioHeader';
import { MixboardSidebar } from './components/MixboardSidebar';
import { AgentChatColumn } from './components/agent/AgentChatColumn';
import { InteractiveCanvas } from './components/InteractiveCanvas';
import { ErrorBoundary } from './components/ErrorBoundary';
import { readStoredBrandId } from './lib/brandKitApi';
import { posterNameFromRun, type PosterEntry } from './components/agent/agentTypes';
import {
  resolveImagePaths,
  type AdData,
  type GenerateAdDirectInput,
  type IngestData,
} from './types/studio';

export function App() {
  const [apiOnline, setApiOnline] = useState<boolean>(false);
  const [ingestLoading, setIngestLoading] = useState<boolean>(false);
  const [ingestData, setIngestData] = useState<IngestData | null>(null);
  const [canvasFiles, setCanvasFiles] = useState<File[]>([]);

  const [adGenerating, setAdGenerating] = useState<boolean>(false);
  const [adError, setAdError] = useState<string>('');
  const [adData, setAdData] = useState<AdData | null>(null);
  const [activeAspect, setActiveAspect] = useState<string>('1:1');
  const [activeVariant, setActiveVariant] = useState<string>('A');
  const [stagingArchetype, setStagingArchetype] = useState<string>('auto');
  const [imageModel, setImageModel] = useState<string>('google/flow');
  const [customPrompt, setCustomPrompt] = useState<string>('');

  // Creative Director Sidebar Controls
  const [posterType, setPosterType] = useState<string>('commercial_product');
  const [designStyle, setDesignStyle] = useState<string>('');
  const [colorTheme, setColorTheme] = useState<string>('');
  const [customHex, setCustomHex] = useState<string>('');
  const [copyLayout, setCopyLayout] = useState<string>('');
  const [moodTags, setMoodTags] = useState<string[]>([]);

  // EP-14: the chat column is the right-hand panel — open by default, toggled
  // from StudioHeader.
  const [chatOpen, setChatOpen] = useState<boolean>(true);
  // REQ-9: the persisted Brand Kit Vault id (client-retained; no list route in v1).
  const [brandId, setBrandId] = useState<string>(() => readStoredBrandId());

  // EP-18 — poster reference registry: every poster the app generates is
  // tracked so the chat agents know which prompt to edit. Reference selection
  // is never auto-assigned; the user picks it in the right-panel strip.
  const [posters, setPosters] = useState<PosterEntry[]>([]);
  const [referencePosterId, setReferencePosterId] = useState<string | null>(null);
  // EP-18 v2 — the right-panel strip shows ONLY posters the user pinned via
  // "Add poster" (which opens the canvas-poster picker modal). Generated
  // posters never auto-appear as chips; the registry stays the canvas's
  // immutable artboard source.
  const [stripIds, setStripIds] = useState<string[]>([]);

  useEffect(() => {
    // Probe a route the API actually serves; any non-gateway HTTP response
    // (405 here, 200/401 on others) proves the backend is up.
    // ARCHITECTURE-v1 §6 defines no GET /api/ health route.
    fetch('/api/ingest-product')
      .then((res) => setApiOnline(res.status > 0 && res.status < 500))
      .catch(() => setApiOnline(false));
  }, []);

  const handleIngestComplete = (data: IngestData) => {
    setIngestData(data);
    setAdData(null);
  };

  const handleGenerateAd = async (
    variantOrDirect?: string | GenerateAdDirectInput,
    promptOverride?: string,
    archetypeOverride?: string
  ) => {
    let direct: GenerateAdDirectInput = {};
    let variantToUse = activeVariant;
    if (typeof variantOrDirect === 'string') {
      variantToUse = variantOrDirect;
    } else if (variantOrDirect && typeof variantOrDirect === 'object') {
      direct = variantOrDirect;
    }

    const prodName = direct.product_name || ingestData?.product_name || '';
    setAdGenerating(true);
    setAdError('');

    try {
      const effectiveRaw = resolveImagePaths([
        { paths: direct.raw_image_paths, single: direct.raw_image_path },
        { paths: ingestData?.raw_image_paths, single: ingestData?.raw_image_path },
      ]);
      const effectiveClean = resolveImagePaths([
        { paths: direct.clean_image_paths, single: direct.clean_image_path },
        { paths: ingestData?.clean_image_paths, single: ingestData?.clean_image_path },
      ]);

      const res = await fetch('/api/generate-ad', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          product_name: prodName,
          offer_objective: direct.offer_objective ?? ingestData?.offer_objective ?? '',
          product_description: direct.product_description ?? ingestData?.product_description ?? '',
          raw_image_path: direct.raw_image_path || effectiveRaw[0] || '',
          clean_image_path: direct.clean_image_path || effectiveClean[0] || '',
          raw_image_paths: effectiveRaw,
          clean_image_paths: effectiveClean,
          palette_data: ingestData?.palette_data || {
            dominant_hex: '#0f172a',
            accent_hex: '#38bdf8',
            background_gradient: ['#020617', '#0f172a'],
            recommended_text_color: '#ffffff'
          },
          product_bbox: ingestData?.product_bbox || { x: 0, y: 0, w: 500, h: 500, gaze_direction: 'right' },
          active_variant: variantToUse,
          brand_id: brandId || '',
          staging_archetype: archetypeOverride || direct.staging_archetype || stagingArchetype || 'auto',
          image_model: direct.image_model || imageModel,
          image_prompt: promptOverride !== undefined ? promptOverride : (direct.image_prompt ?? customPrompt ?? ''),
          use_ai_image: true,
          poster_type: direct.poster_type || posterType,
          design_style: direct.design_style || designStyle,
          color_theme: direct.color_theme || colorTheme,
          custom_hex: direct.custom_hex || customHex,
          copy_layout: direct.copy_layout || copyLayout,
          mood_tags: direct.mood_tags || moodTags,
          aspect_ratio: direct.aspect_ratio || activeAspect,
        })
      });

      const data = await res.json().catch(() => null);
      if (!res.ok) {
        const detail = data?.detail;
        const message = typeof detail === 'string' ? detail : detail?.message;
        throw new Error(message || `Poster generation failed (${res.status}).`);
      }
      if (!data) throw new Error('The server returned an empty response.');
      setAdData(data);

      // EP-18 — the /generate-ad response has no image_prompt key (it carries
      // only servable render fields), so the caller-supplied prompt is reused
      // for the registry entry unless the backend chose to return one.
      addPostersFromRun(
        String(data.run_id || ''),
        data.rendered_image_urls || {},
        data.image_prompt || promptOverride || direct.image_prompt || customPrompt || '',
        String(prodName || '')
      );

      setIngestData((prev) => ({
        ...(prev || {}),
        product_name: prodName,
        offer_objective: direct.offer_objective ?? ingestData?.offer_objective ?? '',
        product_description: direct.product_description ?? ingestData?.product_description ?? '',
      }));

      // Trigger subtle celebration confetti for approved poster synthesis
      confetti({
        particleCount: 36,
        spread: 55,
        origin: { y: 0.8 },
        colors: ['#dceeb1', '#c5b0f4', '#1f1d3d', '#ff3d8b', '#1ea64a']
      });
    } catch (err) {
      console.error("Ad Generation Error:", err);
      setAdError(err instanceof Error ? err.message : 'Poster generation failed.');
    } finally {
      setAdGenerating(false);
    }
  };

  // EP-18 — register each rendered ratio of a finished run as a poster.
  // Name keeps the AI's short product name (small + sufficient); repeats of
  // the same base get #N. Dedupe key `${runId}::${ratio}` so canvas_builder's
  // mid-run render hand-off and the final payload converge on the same entry.
  const addPostersFromRun = (
    runId: string,
    urls: Record<string, string> | undefined,
    imagePrompt: string,
    productName?: string
  ) => {
    if (!runId || !urls) return;
    setPosters((prev) => {
      const next = [...prev];
      let changed = false;
      for (const [ratio, url] of Object.entries(urls)) {
        if (!url) continue;
        const id = `${runId}::${ratio}`;
        const idx = next.findIndex((p) => p.id === id);
        if (idx >= 0) {
          if (next[idx].url !== url || (imagePrompt && next[idx].image_prompt !== imagePrompt)) {
            // Re-render (e.g. a follow-up chat turn): refresh the URL AND the
            // recorded prompt — the entry must reflect the LATEST prompt the
            // poster was generated from, never iteration 1's.
            next[idx] = {
              ...next[idx],
              url,
              image_prompt: imagePrompt || next[idx].image_prompt,
            };
            changed = true;
          }
          continue;
        }
        const base = posterNameFromRun(productName, ratio);
        const dupes = next.filter((p) => p.name.startsWith(base)).length;
        const name = dupes > 0 ? `${base} #${dupes + 1}` : base;
        next.push({ id, name, ratio, url, image_prompt: imagePrompt || '' });
        changed = true;
      }
      return changed ? next : prev;
    });
  };

  const handleSelectPoster = (id: string) => {
    setReferencePosterId((prev) => {
      const next = prev === id ? null : id;
      if (next) {
        const poster = posters.find((p) => p.id === next);
        if (poster) setActiveAspect(poster.ratio);
        setChatOpen(true);
      }
      return next;
    });
  };

  const handleRenamePoster = (id: string, name: string) => {
    const trimmed = name.trim();
    if (!trimmed) return;
    setPosters((prev) =>
      prev.map((p) => (p.id === id ? { ...p, name: trimmed } : p))
    );
  };

  // EP-18 v2 — pin/unpin a canvas poster as a right-panel strip chip.
  // Pinning also makes it the active editing reference; generated posters are
  // never auto-pinned.
  const handlePinToStrip = (id: string) => {
    setStripIds((prev) => (prev.includes(id) ? prev : [...prev, id]));
    if (referencePosterId !== id) setReferencePosterId(id);
    setChatOpen(true);
  };

  const handleUnpinFromStrip = (id: string) => {
    setStripIds((prev) => prev.filter((s) => s !== id));
    if (referencePosterId === id) setReferencePosterId(null);
  };

  const stripPosters = stripIds
    .map((id) => posters.find((p) => p.id === id))
    .filter((p): p is PosterEntry => Boolean(p));

  // EP-14 §10 hand-off: the chat column owns only its transcript; run results
  // come up so InteractiveCanvas keeps consuming adData.
  const handleRenderReady = (urls: Record<string, string>) => {
    setAdData((prev) => ({ ...(prev || {}), rendered_image_urls: urls }));
    const firstRatio = Object.keys(urls || {})[0];
    if (urls && !urls[activeAspect] && firstRatio) {
      setActiveAspect(firstRatio);
    }
  };

  const handleRunComplete = (
    final: Record<string, unknown>,
    runId?: string,
    imagePrompt?: string
  ) => {
    const typedFinal = final as AdData;
    setAdData(typedFinal);
    addPostersFromRun(
      String(runId || typedFinal.run_id || ''),
      typedFinal.rendered_image_urls,
      imagePrompt || typedFinal.image_prompt || '',
      String(typedFinal.product_name || '')
    );
    if (typedFinal.active_variant) setActiveVariant(String(typedFinal.active_variant));
    if (typedFinal.is_approved) {
      confetti({
        particleCount: 36,
        spread: 55,
        origin: { y: 0.8 },
        colors: ['#dceeb1', '#c5b0f4', '#1f1d3d', '#ff3d8b', '#1ea64a']
      });
    }
  };

  const handleDownload = async () => {
    if (!adData) return;
    const pick = (map?: Record<string, string>): string | undefined => {
      if (!map) return undefined;
      return map[activeAspect] || Object.values(map)[0];
    };
    const filename = `CLEO_Poster_${activeAspect.replace(':', 'x')}_Variant${activeVariant}.png`;

    // Non-streaming path (/api/generate-ad): rendered_images is a base64 data
    // URL, downloaded directly — behavior unchanged.
    const dataUrl = pick(adData.rendered_images);
    if (typeof dataUrl === 'string' && dataUrl.startsWith('data:')) {
      const a = document.createElement('a');
      a.href = dataUrl;
      a.download = filename;
      a.click();
      return;
    }

    // Chat path (POST /api/agent/chat): the payload carries only servable
    // /static/renders/... URLs. Fetch the bytes and save via an object URL so
    // the download does not depend on the anchor `download` attribute's
    // same-origin rule and always lands as a .png (mirrors RenderCard).
    const url = pick(adData.rendered_image_urls);
    if (!url) return;
    try {
      const res = await fetch(url);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = objUrl;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(objUrl);
    } catch (err) {
      console.error('Download Error:', err);
    }
  };

  return (
    <ErrorBoundary>
      <div className="h-screen w-screen bg-[var(--cleo-canvas)] text-[var(--cleo-ink)] flex flex-col font-sans overflow-hidden">
        {/* Studio Top Header */}
        <StudioHeader
          apiOnline={apiOnline}
          activeAspect={activeAspect}
          onSelectAspect={setActiveAspect}
          activeVariant={activeVariant}
          onGenerateAd={() => handleGenerateAd(activeVariant)}
          generating={adGenerating}
          onDownload={handleDownload}
          hasAdData={Boolean(adData)}
          chatOpen={chatOpen}
          onToggleChat={() => setChatOpen((o) => !o)}
          flowRefreshSignal={`${ingestData?.clean_image_url || ''}:${adError}`}
        />

        {/* Main Figma Canvas Workspace Layout */}
        <div className="flex-1 flex overflow-hidden relative">
          {/* Left-Hand Figma Layers & Ingestion Panel */}
          <MixboardSidebar
            onIngestComplete={handleIngestComplete}
            ingestData={ingestData}
            adData={adData}
            loading={ingestLoading}
            setLoading={setIngestLoading}
            canvasFiles={canvasFiles}
            brandId={brandId}
            onBrandKitChange={setBrandId}
            stagingArchetype={stagingArchetype}
            onStagingArchetypeChange={setStagingArchetype}
            imageModel={imageModel}
            onImageModelChange={setImageModel}
            customPrompt={customPrompt}
            onCustomPromptChange={setCustomPrompt}
            posterType={posterType}
            onPosterTypeChange={setPosterType}
            activeAspect={activeAspect}
            onSelectAspect={setActiveAspect}
            designStyle={designStyle}
            onDesignStyleChange={setDesignStyle}
            colorTheme={colorTheme}
            onColorThemeChange={setColorTheme}
            customHex={customHex}
            onCustomHexChange={setCustomHex}
            copyLayout={copyLayout}
            onCopyLayoutChange={setCopyLayout}
            moodTags={moodTags}
            onMoodTagsChange={setMoodTags}
            onGenerateAd={handleGenerateAd}
            adGenerating={adGenerating}
          />

          {/* Central Infinite Dynamic Figma/Excalidraw Canvas */}
          <InteractiveCanvas
            artboards={posters}
            activeAspect={activeAspect}
            ingestData={ingestData}
            onCanvasImagesChange={setCanvasFiles}
            onGenerateAd={() => handleGenerateAd(activeVariant)}
            adGenerating={adGenerating}
            onRenameBoard={handleRenamePoster}
            referencePosterId={referencePosterId}
            onSelectPoster={handlePinToStrip}
          />

          {adError && (
            <div
              role="alert"
              className="absolute bottom-4 left-1/2 z-40 flex -translate-x-1/2 items-start gap-2 rounded-[10px] border border-[var(--cleo-block-coral)]/60 bg-white px-3.5 py-2.5 shadow-lg"
            >
              <p className="max-w-md text-[11.5px] leading-relaxed text-[var(--studio-danger)]">
                {adError}
              </p>
              <button
                type="button"
                onClick={() => setAdError('')}
                className="text-[11px] leading-none text-black/40 hover:text-black/70"
                aria-label="Dismiss error"
              >
                Dismiss
              </button>
            </div>
          )}

          {/* EP-14 §3.1 — Agent Chat Column, docked as the right-hand panel */}
          {chatOpen && (
            <AgentChatColumn
              ingestData={ingestData}
              brandId={brandId}
              activeAspect={activeAspect}
              onSelectAspect={setActiveAspect}
              activeVariant={activeVariant}
              apiOnline={apiOnline}
              onIngestComplete={handleIngestComplete}
              onRenderReady={handleRenderReady}
              onRunComplete={handleRunComplete}
              imageModel={imageModel}
              stagingArchetype={stagingArchetype}
              posters={posters}
              referencePosterId={referencePosterId}
              onSelectPoster={handleSelectPoster}
              stripPosters={stripPosters}
              onPinToStrip={handlePinToStrip}
              onUnpinFromStrip={handleUnpinFromStrip}
            />
          )}
        </div>
      </div>
    </ErrorBoundary>
  );
}

export default App;
