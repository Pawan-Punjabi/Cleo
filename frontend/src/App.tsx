import { useState, useEffect } from 'react';
import confetti from 'canvas-confetti';
import { StudioHeader } from './components/StudioHeader';
import { MixboardSidebar } from './components/MixboardSidebar';
import { AgentChatColumn } from './components/chat/AgentChatColumn';
import { InteractiveCanvas } from './components/InteractiveCanvas';
import { ErrorBoundary } from './components/ErrorBoundary';
import { readStoredBrandId } from './lib/brandKitApi';

export function App() {
  const [apiOnline, setApiOnline] = useState<boolean>(false);
  const [ingestLoading, setIngestLoading] = useState<boolean>(false);
  const [ingestData, setIngestData] = useState<any>(null);
  const [canvasFiles, setCanvasFiles] = useState<File[]>([]);

  const [adGenerating, setAdGenerating] = useState<boolean>(false);
  const [adData, setAdData] = useState<any>(null);
  const [activeAspect, setActiveAspect] = useState<string>('1:1');
  const [activeVariant, setActiveVariant] = useState<string>('A');
  // EP-14: the chat column is the right-hand panel — open by default, toggled
  // from StudioHeader.
  const [chatOpen, setChatOpen] = useState<boolean>(true);
  // REQ-9: the persisted Brand Kit Vault id (client-retained; no list route in v1).
  const [brandId, setBrandId] = useState<string>(() => readStoredBrandId());

  useEffect(() => {
    // Probe a route the API actually serves; any non-gateway HTTP response
    // (405 here, 200/401 on others) proves the backend is up.
    // ARCHITECTURE-v1 §6 defines no GET /api/ health route.
    fetch('/api/ingest-product')
      .then((res) => setApiOnline(res.status > 0 && res.status < 500))
      .catch(() => setApiOnline(false));
  }, []);

  const handleIngestComplete = (data: any) => {
    setIngestData(data);
    setAdData(null);
  };

  const handleGenerateAd = async (variantToUse: string = activeVariant) => {
    if (!ingestData) return;
    setAdGenerating(true);

    try {
      const res = await fetch('/api/generate-ad', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          product_name: ingestData.product_name,
          offer_objective: ingestData.offer_objective || '',
          product_description: ingestData.product_description || '',
          raw_image_path: ingestData.raw_image_path,
          clean_image_path: ingestData.clean_image_path,
          raw_image_paths: ingestData.raw_image_paths || (ingestData.raw_image_path ? [ingestData.raw_image_path] : []),
          clean_image_paths: ingestData.clean_image_paths || (ingestData.clean_image_path ? [ingestData.clean_image_path] : []),
          palette_data: ingestData.palette_data,
          product_bbox: ingestData.product_bbox,
          active_variant: variantToUse,
          brand_id: brandId || ''
        })
      });

      const data = await res.json();
      setAdData(data);

      // Trigger subtle celebration confetti for approved poster synthesis
      confetti({
        particleCount: 36,
        spread: 55,
        origin: { y: 0.8 },
        colors: ['#dceeb1', '#c5b0f4', '#1f1d3d', '#ff3d8b', '#1ea64a']
      });
    } catch (err) {
      console.error("Ad Generation Error:", err);
    } finally {
      setAdGenerating(false);
    }
  };

  // EP-14 §10 hand-off: the chat column owns only its transcript; run results
  // come up so InteractiveCanvas keeps consuming adData.
  const handleRenderReady = (urls: Record<string, string>) => {
    setAdData((prev: any) => ({ ...prev, rendered_image_urls: urls }));
    const firstRatio = Object.keys(urls || {})[0];
    if (firstRatio) setActiveAspect(firstRatio);
  };

  const handleRunComplete = (final: Record<string, unknown>) => {
    setAdData(final);
    if (final.active_variant) setActiveVariant(String(final.active_variant));
    if (final.is_approved) {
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
    // F-2: two run paths feed `adData`.
    //  - /api/generate-ad returns BOTH rendered_images (base64) and
    //    rendered_image_urls (routes.py:240-254).
    //  - the chat path's run.completed.final strips rendered_images and carries
    //    only rendered_image_urls (chatTypes.ts:126, §5.5).
    // Within a map, fall back to the first render when the active aspect is
    // absent — mirrors RenderCard's `featured`.
    const pick = (map: any): string | undefined => {
      if (!map) return undefined;
      return map[activeAspect] || (Object.values(map)[0] as string | undefined);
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
          />

          {/* Central Infinite Dynamic Figma/Excalidraw Canvas */}
          <InteractiveCanvas
            renderedImages={adData?.rendered_images}
            renderedImageUrls={adData?.rendered_image_urls}
            activeAspect={activeAspect}
            activeVariant={activeVariant}
            report={adData?.compliance_report}
            ingestData={ingestData}
            onCanvasImagesChange={setCanvasFiles}
            onGenerateAd={() => handleGenerateAd(activeVariant)}
            adGenerating={adGenerating}
          />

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
            />
          )}
        </div>
      </div>
    </ErrorBoundary>
  );
}

export default App;
