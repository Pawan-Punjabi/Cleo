import React, { useState } from 'react';
import { 
  Layers, 
  FolderPlus, 
  Upload, 
  Wand2, 
  Target, 
  ChevronLeft, 
  ChevronRight,
  Eye,
  Lock,
  Type,
  Image as ImageIcon,
  Square,
  Sparkles,
  CheckCircle2,
  X,
  Plus
} from 'lucide-react';
import { BrandKitVault } from './BrandKitVault';

interface MixboardSidebarProps {
  onIngestComplete: (data: any) => void;
  ingestData: any;
  adData: any;
  loading: boolean;
  setLoading: (val: boolean) => void;
  canvasFiles?: File[];
  brandId: string;
  onBrandKitChange: (brandId: string) => void;
}

export const MixboardSidebar: React.FC<MixboardSidebarProps> = ({
  onIngestComplete,
  ingestData,
  adData,
  loading,
  setLoading,
  canvasFiles,
  brandId,
  onBrandKitChange
}) => {
  const [collapsed, setCollapsed] = useState(false);
  const [activeTab, setActiveTab] = useState<'assets' | 'layers'>('assets');
  const [productName, setProductName] = useState('');
  const [offerObjective, setOfferObjective] = useState('');
  const [productDesc, setProductDesc] = useState('');
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [filePreviews, setFilePreviews] = useState<{ name: string; url: string }[]>([]);
  const [copiedHex, setCopiedHex] = useState<string | null>(null);

  React.useEffect(() => {
    if (canvasFiles && canvasFiles.length > 0) {
      setSelectedFiles(canvasFiles);
    }
  }, [canvasFiles]);

  React.useEffect(() => {
    if (selectedFiles.length > 0) {
      const previews = selectedFiles.map(file => ({
        name: file.name,
        url: URL.createObjectURL(file)
      }));
      setFilePreviews(previews);

      return () => {
        previews.forEach(p => URL.revokeObjectURL(p.url));
      };
    } else {
      setFilePreviews([]);
    }
  }, [selectedFiles]);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      const filesArr = Array.from(e.target.files);
      setSelectedFiles(filesArr);
    }
  };

  const handleAddFiles = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      const newFiles = Array.from(e.target.files);
      setSelectedFiles(prev => [...prev, ...newFiles]);
    }
  };

  const removeFile = (index: number) => {
    setSelectedFiles(prev => prev.filter((_, i) => i !== index));
  };

  const copyHex = (hex: string) => {
    navigator.clipboard.writeText(hex);
    setCopiedHex(hex);
    setTimeout(() => setCopiedHex(null), 1500);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedFiles.length === 0) {
      alert('Please upload or drop at least one product photo onto the canvas.');
      return;
    }
    setLoading(true);

    const formData = new FormData();
    formData.append('product_name', productName);
    formData.append('offer_objective', offerObjective);
    formData.append('product_description', productDesc);
    
    // Append all selected files for multi-image composition
    selectedFiles.forEach((file) => {
      formData.append('files', file);
    });
    // For single-file backwards compatibility
    formData.append('file', selectedFiles[0]);

    try {
      const res = await fetch('/api/ingest-product', {
        method: 'POST',
        body: formData
      });
      const data = await res.json();
      onIngestComplete(data);
    } catch (err) {
      console.error("Ingestion failed:", err);
    } finally {
      setLoading(false);
    }
  };

  const palette = ingestData?.palette_data || {};
  const bbox = ingestData?.product_bbox || {};
  const intel = adData?.market_intelligence;
  // URL imports expose only `clean_image_paths` (absolute), not a servable
  // `clean_image_urls`/`clean_image_url`; hide the cutout preview rather than
  // render a broken image.
  const cutouts = ingestData?.clean_image_urls;
  const hasCutouts =
    Boolean(Array.isArray(cutouts) && cutouts.length > 0) ||
    Boolean(ingestData?.clean_image_url);

  if (collapsed) {
    return (
      <div className="w-10 bg-[var(--cleo-canvas)] border-r border-[var(--cleo-hairline)] flex flex-col items-center py-3 space-y-3 z-20">
        <button
          onClick={() => setCollapsed(false)}
          className="p-1.5 rounded-full text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Expand Left Panel"
        >
          <ChevronRight className="w-4 h-4" />
        </button>
        <div className="w-4 h-[1px] bg-[var(--cleo-hairline)]" />
        <button 
          onClick={() => { setCollapsed(false); setActiveTab('assets'); }}
          className={`p-1.5 rounded-full transition-all ${activeTab === 'assets' ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)]' : 'text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)]'}`}
          title="Assets & Ingest"
        >
          <FolderPlus className="w-4 h-4" />
        </button>
        <button 
          onClick={() => { setCollapsed(false); setActiveTab('layers'); }}
          className={`p-1.5 rounded-full transition-all ${activeTab === 'layers' ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)]' : 'text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)]'}`}
          title="Layers"
        >
          <Layers className="w-4 h-4" />
        </button>
      </div>
    );
  }

  // Figma Layer Tree mock based on ad data or standard poster layers
  const layersList = [
    { id: '1', name: 'Poster Artboard', type: 'frame', icon: Square, locked: false, visible: true },
    { id: '2', name: 'Background Fill', type: 'rect', icon: Square, locked: true, visible: true, indent: 1 },
    { id: '3', name: 'Product Hero Cutout', type: 'image', icon: ImageIcon, locked: false, visible: true, indent: 1, active: true },
    { id: '4', name: 'Primary Headline', type: 'text', icon: Type, locked: false, visible: true, indent: 1 },
    { id: '5', name: 'Subhead & Feature Specs', type: 'text', icon: Type, locked: false, visible: true, indent: 1 },
    { id: '6', name: 'Badge Tag Component', type: 'frame', icon: Sparkles, locked: false, visible: true, indent: 1 },
    { id: '7', name: 'Call To Action Pill', type: 'frame', icon: Square, locked: false, visible: true, indent: 1 },
  ];

  return (
    <aside className="w-72 lg:w-80 bg-[var(--cleo-canvas)] border-r border-[var(--cleo-hairline)] flex flex-col h-full overflow-hidden z-20 text-xs">
      {/* Panel Top Header Tabs */}
      <div className="h-10 border-b border-[var(--cleo-hairline)] px-2.5 flex items-center justify-between bg-[var(--cleo-canvas)]">
        <div className="flex items-center space-x-1 p-0.5 rounded-[50px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)]">
          <button
            onClick={() => setActiveTab('assets')}
            className={`px-2.5 py-1 rounded-[50px] text-[11px] font-medium transition-all cursor-pointer ${
              activeTab === 'assets'
                ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] font-semibold'
                : 'text-black/60 hover:text-[var(--cleo-ink)]'
            }`}
          >
            Assets
          </button>
          <button
            onClick={() => setActiveTab('layers')}
            className={`px-2.5 py-1 rounded-[50px] text-[11px] font-medium transition-all cursor-pointer ${
              activeTab === 'layers'
                ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] font-semibold'
                : 'text-black/60 hover:text-[var(--cleo-ink)]'
            }`}
          >
            Layers
          </button>
        </div>

        <button
          onClick={() => setCollapsed(true)}
          className="p-1 rounded-full text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Collapse Panel"
        >
          <ChevronLeft className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Main Tab Content */}
      <div className="flex-1 overflow-y-auto p-3 space-y-4">
        {/* TAB 1: ASSETS & INGEST */}
        {activeTab === 'assets' && (
          <div className="space-y-4">
            {/* REQ-9.1 — Brand Kit Vault (create + persist brand_id) */}
            <BrandKitVault brandId={brandId} onBrandKitChange={onBrandKitChange} />

            {/* Ingestion Form */}
            <form onSubmit={handleSubmit} className="space-y-3 pt-0.5">
              <div>
                <label className="text-[10px] font-medium text-black/60 mb-1 block">Product Name</label>
                <input
                  type="text"
                  value={productName}
                  onChange={(e) => setProductName(e.target.value)}
                  placeholder="e.g. Lumina Wireless Earbuds"
                  className="w-full px-2.5 py-1.5 rounded-[8px] studio-input"
                  required
                />
              </div>

              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="text-[10px] font-medium text-black/60 block">Offer / Objective</label>
                  <span className="text-[9px] text-[var(--cleo-accent-magenta)] font-mono">Payload Req</span>
                </div>
                <input
                  type="text"
                  value={offerObjective}
                  onChange={(e) => setOfferObjective(e.target.value)}
                  placeholder="e.g. 50% Off Spring Launch, High-CTR Direct Sale"
                  className="w-full px-2.5 py-1.5 rounded-[8px] studio-input"
                  required
                />
              </div>

              <div>
                <label className="text-[10px] font-medium text-black/60 mb-1 block">Description & USP (Optional)</label>
                <textarea
                  value={productDesc}
                  onChange={(e) => setProductDesc(e.target.value)}
                  placeholder="Key features, benefits, and value proposition..."
                  rows={2}
                  className="w-full px-2.5 py-1.5 rounded-[8px] studio-input resize-none"
                />
              </div>

              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="text-[10px] font-medium text-black/60 block">
                    Product Photos ({selectedFiles.length})
                  </label>
                  <span className="text-[9px] text-black/45 font-mono">
                    {selectedFiles.length > 0 ? `${selectedFiles.length} Loaded` : 'Multi-Photo'}
                  </span>
                </div>
                
                {selectedFiles.length > 0 ? (
                  <div className="space-y-1.5">
                    {/* List of Selected File Thumbnails */}
                    <div className="max-h-40 overflow-y-auto space-y-1 pr-1">
                      {filePreviews.map((p, idx) => (
                        <div 
                          key={idx} 
                          className="relative border border-[var(--cleo-hairline)] bg-[var(--cleo-surface-soft)] rounded-[8px] p-1.5 flex items-center space-x-2 group hover:border-[var(--studio-border-hover)] transition-colors"
                        >
                          <img 
                            src={p.url} 
                            alt={p.name} 
                            className="w-8 h-8 object-contain rounded-[6px] bg-[var(--cleo-hairline-soft)] border border-[var(--cleo-hairline)] shrink-0" 
                          />
                          <div className="flex-1 min-w-0">
                            <p className="text-[10px] text-[var(--cleo-ink)] truncate font-medium">{p.name}</p>
                            <p className="text-[9px] text-black/45 font-mono">
                              {idx === 0 ? 'Primary Hero Photo' : `Secondary Angle #${idx + 1}`}
                            </p>
                          </div>
                          <button
                            type="button"
                            onClick={() => removeFile(idx)}
                            className="p-1 rounded-full text-black/45 hover:text-[var(--studio-danger)] hover:bg-[var(--cleo-hairline-soft)] transition-colors"
                            title="Remove photo"
                          >
                            <X className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ))}
                    </div>

                    {/* Add More Photos Option */}
                    <label className="flex items-center justify-center space-x-1.5 py-1.5 border border-dashed border-[var(--cleo-hairline)] hover:border-[var(--cleo-primary)] rounded-[8px] cursor-pointer bg-[var(--cleo-surface-soft)] transition-colors text-[10px] text-black/60 hover:text-[var(--cleo-ink)]">
                      <Plus className="w-3.5 h-3.5 text-[var(--cleo-primary)]" />
                      <span>Add another photo</span>
                      <input
                        type="file"
                        multiple
                        accept="image/*"
                        onChange={handleAddFiles}
                        className="hidden"
                      />
                    </label>
                  </div>
                ) : (
                  <div className="relative border border-dashed border-[var(--cleo-hairline)] hover:border-[var(--cleo-primary)] rounded-[8px] p-3 text-center bg-[var(--cleo-surface-soft)] transition-colors">
                    <input
                      type="file"
                      multiple
                      accept="image/*"
                      onChange={handleFileChange}
                      className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
                    />
                    <div className="flex flex-col items-center justify-center space-y-1">
                      <Upload className="w-4 h-4 text-black/40" />
                      <span className="text-[11px] text-[var(--cleo-ink)] font-medium">
                        Drop product photos or browse
                      </span>
                      <span className="text-[9px] text-black/45">
                        Supports multiple photos for composition
                      </span>
                    </div>
                  </div>
                )}
              </div>

              <button
                type="submit"
                disabled={loading}
                className="w-full py-2 px-3 rounded-[50px] bg-[var(--cleo-primary)] hover:bg-[#1a1a1a] active:scale-[0.98] text-[var(--cleo-on-primary)] font-medium text-[11px] flex items-center justify-center space-x-1.5 disabled:opacity-50 transition-all cursor-pointer"
              >
                {loading ? (
                  <>
                    <div className="w-3 h-3 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                    <span>Extracting Cutouts & Palette...</span>
                  </>
                ) : (
                  <>
                    <Wand2 className="w-3.5 h-3.5 opacity-90" />
                    <span>Extract Vision & Palette</span>
                  </>
                )}
              </button>
            </form>

            {/* Extracted Ingestion Preview */}
            {ingestData && (
              <div className="space-y-3 pt-3 border-t border-[var(--cleo-hairline)]">
                {/* Step 1 Payload Verified Badge */}
                <div className="p-2.5 rounded-[16px] bg-[var(--cleo-surface-soft)] border border-[#bfe3cb] space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="text-[10px] font-semibold text-[var(--cleo-success)] flex items-center gap-1.5">
                      <CheckCircle2 className="w-3.5 h-3.5 text-[var(--cleo-success)]" /> Ingestion Ready
                    </span>
                    <span className="text-[9px] px-1.5 py-0.5 rounded-[6px] bg-[#e7f4ec] text-[var(--cleo-success)] font-mono">
                      Verified
                    </span>
                  </div>
                  <div className="text-[11px] text-[var(--cleo-ink)] font-medium truncate">
                    {ingestData.product_name}
                  </div>
                  {ingestData.offer_objective && (
                    <div className="text-[10px] text-[var(--cleo-ink)] bg-[var(--cleo-hairline-soft)] px-2 py-1 rounded-[6px] border border-[var(--cleo-hairline)] flex items-center gap-1.5">
                      <Target className="w-3 h-3 text-[var(--cleo-primary)] shrink-0" />
                      <span className="truncate">{ingestData.offer_objective}</span>
                    </div>
                  )}
                </div>

                <div className="flex items-center justify-between">
                  <span className="text-[10px] font-medium text-black/60">
                    {hasCutouts
                      ? (cutouts && cutouts.length > 1
                          ? `${cutouts.length} Isolated Cutouts`
                          : 'Isolated Cutout')
                      : 'Product Preview'}
                  </span>
                  <span className="text-[9px] px-1.5 py-0.5 rounded-[6px] bg-[var(--cleo-surface-soft)] text-black/60 font-mono border border-[var(--cleo-hairline)]">
                    Gaze: {bbox.gaze_direction?.toUpperCase() || 'RIGHT'}
                  </span>
                </div>

                {/* Single or Multi-Cutout Display */}
                {hasCutouts ? (cutouts && cutouts.length > 1 ? (
                  <div className="grid grid-cols-2 gap-1.5">
                    {cutouts.map((url: string, idx: number) => (
                      <div key={idx} className="relative aspect-square bg-[var(--cleo-hairline-soft)] rounded-[8px] p-1.5 border border-[var(--cleo-hairline)] flex flex-col items-center justify-center overflow-hidden group">
                        <img 
                          src={url} 
                          alt={`Cutout ${idx + 1}`} 
                          className="max-h-full max-w-full object-contain drop-shadow-md" 
                        />
                        <span className="absolute bottom-1 left-1 right-1 text-[8px] font-mono text-center bg-black/80 text-white rounded-[6px] px-1 py-0.5 border border-white/5">
                          {idx === 0 ? 'Hero Cutout' : `Angle #${idx + 1}`}
                        </span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="aspect-video bg-[var(--cleo-hairline-soft)] rounded-[8px] p-2 border border-[var(--cleo-hairline)] flex items-center justify-center overflow-hidden">
                    <img 
                      src={ingestData.clean_image_url} 
                      alt="Cutout" 
                      className="max-h-full max-w-full object-contain drop-shadow-md" 
                    />
                  </div>
                )) : (
                  <div className="aspect-video bg-[var(--cleo-hairline-soft)] rounded-[8px] p-3 border border-[var(--cleo-hairline)] flex items-center justify-center text-[10px] text-black/45 text-center">
                    Cutout preview renders after Generate once photos are ingested.
                  </div>
                )}

                {/* Dominant Palette Swatches */}
                <div>
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="text-[10px] font-medium text-black/60">
                      Color Palette
                    </span>
                    {copiedHex && (
                      <span className="text-[9px] text-[var(--cleo-success)] font-mono">Copied {copiedHex}</span>
                    )}
                  </div>
                  <div className="flex items-center space-x-1.5">
                    {palette.palette?.map((hex: string, i: number) => (
                      <button
                        key={i}
                        type="button"
                        onClick={() => copyHex(hex)}
                        className="flex-1 h-6 rounded-[6px] border border-black/10 relative group transition-transform hover:scale-105 cursor-pointer"
                        style={{ backgroundColor: hex }}
                        title={`Click to copy ${hex}`}
                      />
                    ))}
                  </div>
                </div>

                {/* Target Audience Persona */}
                {intel && (
                  <div className="p-2.5 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] space-y-1">
                    <div className="flex items-center space-x-1.5 text-[var(--cleo-ink)] font-medium text-[11px]">
                      <Target className="w-3.5 h-3.5 text-[var(--cleo-primary)]" />
                      <span>Target Audience</span>
                    </div>
                    <p className="text-[11px] text-black/60 line-clamp-2 leading-relaxed">
                      {intel.target_audience}
                    </p>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* TAB 2: FIGMA LAYERS TREE */}
        {activeTab === 'layers' && (
          <div className="space-y-1">
            <span className="text-[10px] font-mono text-black/45 uppercase tracking-[0.6px] block mb-2 px-1">
              Element Hierarchy
            </span>

            {layersList.map((layer) => {
              const Icon = layer.icon;
              return (
                <div
                  key={layer.id}
                  className={`flex items-center justify-between px-2 py-1.5 rounded-[8px] transition-colors group cursor-pointer ${
                    layer.active ? 'bg-[var(--cleo-hairline-soft)] text-[var(--cleo-ink)] font-medium' : 'text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-surface-soft)]'
                  }`}
                  style={{ paddingLeft: `${(layer.indent || 0) * 12 + 8}px` }}
                >
                  <div className="flex items-center space-x-2 truncate">
                    <Icon className="w-3.5 h-3.5 opacity-70 group-hover:opacity-100" />
                    <span className="text-[11px] truncate">{layer.name}</span>
                  </div>

                  <div className="flex items-center space-x-1 opacity-0 group-hover:opacity-100 transition-opacity">
                    <button className="p-0.5 hover:text-[var(--cleo-ink)] text-black/40">
                      <Eye className="w-3 h-3" />
                    </button>
                    <button className="p-0.5 hover:text-[var(--cleo-ink)] text-black/40">
                      <Lock className="w-3 h-3" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </aside>
  );
};
