import React, { useState } from 'react';
import {
  Layers,
  FolderPlus,
  Upload,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  Eye,
  Lock,
  Type,
  Image as ImageIcon,
  Square,
  Sparkles,
  X,
  Plus,
  Copy,
  Check,
  Cpu,
  Palette,
  Camera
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
  stagingArchetype?: string;
  onStagingArchetypeChange?: (arch: string) => void;
  imageModel?: string;
  onImageModelChange?: (model: string) => void;
  customPrompt?: string;
  onCustomPromptChange?: (prompt: string) => void;
  onGenerateAd?: () => void;
  adGenerating?: boolean;

  // Creative Controls
  posterType?: string;
  onPosterTypeChange?: (val: string) => void;
  activeAspect?: string;
  onSelectAspect?: (val: string) => void;
  designStyle?: string;
  onDesignStyleChange?: (val: string) => void;
  colorTheme?: string;
  onColorThemeChange?: (val: string) => void;
  customHex?: string;
  onCustomHexChange?: (val: string) => void;
  copyLayout?: string;
  onCopyLayoutChange?: (val: string) => void;
  moodTags?: string[];
  onMoodTagsChange?: (tags: string[]) => void;
  artDirection?: string;
  onArtDirectionChange?: (val: string) => void;
}

// One consistent type system for the whole panel.
const labelClass = 'block text-[10px] font-medium text-black/55 mb-1';
const inputClass = 'w-full px-2.5 py-1.5 rounded-[8px] studio-input text-[11px]';

/** Collapsible studio section: groups controls that work together. */
const StudioSection: React.FC<{
  icon: React.ReactNode;
  title: string;
  summary?: string;
  open: boolean;
  onToggle: () => void;
  children: React.ReactNode;
}> = ({ icon, title, summary, open, onToggle, children }) => (
  <div className="rounded-[12px] border border-[var(--cleo-hairline)] bg-[var(--cleo-canvas)] overflow-hidden">
    <button
      type="button"
      onClick={onToggle}
      className="w-full flex items-center justify-between px-2.5 py-2 bg-[var(--cleo-surface-soft)] hover:bg-[var(--cleo-hairline-soft)] transition-colors cursor-pointer"
    >
      <span className="flex items-center space-x-1.5 text-[11px] font-semibold text-[var(--cleo-ink)] truncate">
        {icon}
        <span>{title}</span>
      </span>
      <span className="flex items-center space-x-1.5 shrink-0">
        {summary && (
          <span className="text-[9px] font-mono text-black/50 px-1.5 py-0.5 rounded-[4px] bg-[var(--cleo-canvas)] border border-[var(--cleo-hairline)] max-w-[110px] truncate">
            {summary}
          </span>
        )}
        <ChevronDown
          className={`w-3.5 h-3.5 text-black/40 transition-transform duration-200 ${open ? 'rotate-0' : '-rotate-90'}`}
        />
      </span>
    </button>
    {/* Smooth expand/collapse via the 0fr -> 1fr grid-rows trick (no max-height hacks). */}
    <div
      className="grid"
      style={{
        gridTemplateRows: open ? '1fr' : '0fr',
        transition: 'grid-template-rows 220ms cubic-bezier(0.4, 0, 0.2, 1)',
      }}
    >
      <div className="overflow-hidden min-h-0">
        <div className="p-3 space-y-3">{children}</div>
      </div>
    </div>
  </div>
);

export const MixboardSidebar: React.FC<MixboardSidebarProps> = ({
  onIngestComplete,
  ingestData: _ingestData,
  adData,
  loading,
  setLoading,
  canvasFiles,
  brandId,
  onBrandKitChange,
  stagingArchetype = 'auto',
  onStagingArchetypeChange,
  imageModel = 'google/flow',
  onImageModelChange: _onImageModelChange,
  customPrompt = '',
  onCustomPromptChange,
  onGenerateAd,
  adGenerating = false,
  posterType = 'commercial_product',
  onPosterTypeChange,
  activeAspect = '1:1',
  onSelectAspect,
  designStyle = '',
  onDesignStyleChange,
  colorTheme = '',
  onColorThemeChange,
  customHex = '',
  onCustomHexChange,
  copyLayout = '',
  onCopyLayoutChange,
  moodTags = [],
  onMoodTagsChange,
  artDirection = '',
  onArtDirectionChange,
}) => {
  const [collapsed, setCollapsed] = useState(false);
  const [activeTab, setActiveTab] = useState<'assets' | 'layers'>('assets');
  const [productName, setProductName] = useState('');
  const [offerObjective, setOfferObjective] = useState('');
  const [productDesc, setProductDesc] = useState('');
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [filePreviews, setFilePreviews] = useState<{ name: string; url: string }[]>([]);

  // Single-open accordion + ultra-minimal: only the Brief section at load.
  // Clicking any dropdown closes whichever one is currently open.
  const [openSection, setOpenSection] = useState<string | null>('brief');

  // Internal creative control states
  const [localPosterType, setLocalPosterType] = useState(posterType || 'commercial_product');
  const [localDesignStyle, setLocalDesignStyle] = useState(designStyle || '');
  const [localColorTheme, setLocalColorTheme] = useState(colorTheme || '');
  const [localCustomHex, setLocalCustomHex] = useState(customHex || '');
  const [localCopyLayout, setLocalCopyLayout] = useState(copyLayout || '');
  const [localMoodTags, setLocalMoodTags] = useState<string[]>(moodTags || []);
  const [localArtDirection, setLocalArtDirection] = useState(artDirection || '');

  const currentPosterType = posterType !== undefined ? posterType : localPosterType;
  const currentDesignStyle = designStyle !== undefined ? designStyle : localDesignStyle;
  const currentColorTheme = colorTheme !== undefined ? colorTheme : localColorTheme;
  const currentCustomHex = customHex !== undefined ? customHex : localCustomHex;
  const currentCopyLayout = copyLayout !== undefined ? copyLayout : localCopyLayout;
  const currentMoodTags = moodTags !== undefined ? moodTags : localMoodTags;
  const currentArtDirection = artDirection !== undefined ? artDirection : localArtDirection;

  const setPosterTypeVal = (val: string) => {
    onPosterTypeChange?.(val);
    setLocalPosterType(val);
  };
  const setDesignStyleVal = (val: string) => {
    const next = currentDesignStyle === val ? '' : val;
    onDesignStyleChange?.(next);
    setLocalDesignStyle(next);
  };
  const setColorThemeVal = (val: string) => {
    const next = currentColorTheme === val ? '' : val;
    onColorThemeChange?.(next);
    setLocalColorTheme(next);
  };
  const setCustomHexVal = (val: string) => {
    onCustomHexChange?.(val);
    setLocalCustomHex(val);
  };
  const setCopyLayoutVal = (val: string) => {
    onCopyLayoutChange?.(val);
    setLocalCopyLayout(val);
  };
  const toggleMoodTag = (tag: string) => {
    const next = currentMoodTags.includes(tag)
      ? currentMoodTags.filter(t => t !== tag)
      : [...currentMoodTags, tag];
    onMoodTagsChange?.(next);
    setLocalMoodTags(next);
  };
  const setArtDirectionVal = (val: string) => {
    onArtDirectionChange?.(val);
    setLocalArtDirection(val);
  };
  const [copiedPrompt, setCopiedPrompt] = useState(false);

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

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!productName.trim()) {
      alert('Please enter a product name to generate a poster.');
      return;
    }

    setLoading(true);
    let uploadedData = null;

    // If photos are provided, quickly ingest them for cutouts
    if (selectedFiles.length > 0) {
      try {
        const formData = new FormData();
        formData.append('product_name', productName);
        formData.append('offer_objective', offerObjective);
        formData.append('product_description', productDesc);
        selectedFiles.forEach((file) => {
          formData.append('files', file);
        });

        const res = await fetch('/api/ingest-product', {
          method: 'POST',
          body: formData
        });
        if (res.ok) {
          uploadedData = await res.json();
          onIngestComplete(uploadedData);
        }
      } catch (err) {
        console.warn("Cutout ingest notice:", err);
      }
    }

    // Immediately trigger commercial poster generation with user-provided reference image
    try {
      if (onGenerateAd) {
        const effectiveRawPaths = (uploadedData?.raw_image_paths && uploadedData.raw_image_paths.length > 0)
          ? uploadedData.raw_image_paths
          : (_ingestData?.raw_image_paths && _ingestData.raw_image_paths.length > 0)
            ? _ingestData.raw_image_paths
            : (adData?.raw_image_paths && adData.raw_image_paths.length > 0)
              ? adData.raw_image_paths
              : (_ingestData?.raw_image_path ? [_ingestData.raw_image_path] : []);

        const effectiveCleanPaths = (uploadedData?.clean_image_paths && uploadedData.clean_image_paths.length > 0)
          ? uploadedData.clean_image_paths
          : (_ingestData?.clean_image_paths && _ingestData.clean_image_paths.length > 0)
            ? _ingestData.clean_image_paths
            : (adData?.clean_image_paths && adData.clean_image_paths.length > 0)
              ? adData.clean_image_paths
              : (_ingestData?.clean_image_path ? [_ingestData.clean_image_path] : []);

        const effectiveRawPath = uploadedData?.raw_image_path || _ingestData?.raw_image_path || effectiveRawPaths[0] || null;
        const effectiveCleanPath = uploadedData?.clean_image_path || _ingestData?.clean_image_path || effectiveCleanPaths[0] || null;

        (onGenerateAd as any)({
          product_name: productName,
          offer_objective: offerObjective,
          product_description: productDesc,
          poster_type: currentPosterType,
          design_style: currentDesignStyle,
          color_theme: currentColorTheme,
          custom_hex: currentCustomHex,
          copy_layout: currentCopyLayout,
          mood_tags: currentMoodTags,
          aspect_ratio: activeAspect || '1:1',
          staging_archetype: stagingArchetype,
          image_model: imageModel,
          image_prompt: customPrompt,
          raw_image_paths: effectiveRawPaths,
          clean_image_paths: effectiveCleanPaths,
          raw_image_path: effectiveRawPath,
          clean_image_path: effectiveCleanPath,
          palette_data: uploadedData?.palette_data || _ingestData?.palette_data || adData?.palette_data,
          product_bbox: uploadedData?.product_bbox || _ingestData?.product_bbox || adData?.product_bbox,
        });
      }
    } catch (err) {
      console.error("Poster generation error:", err);
    } finally {
      setLoading(false);
    }
  };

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
          <div className="space-y-3">
            <form onSubmit={handleSubmit} className="space-y-3 pt-0.5">
              {/* ── 1. PRODUCT BRIEF — the entry point of every run ── */}
              <StudioSection
                icon={<Type className="w-3.5 h-3.5 text-[var(--cleo-primary)]" />}
                title="Product Brief"
                summary={productName.trim() ? 'Ready' : 'Required'}
                open={openSection === 'brief'}
                onToggle={() => setOpenSection((s) => (s === 'brief' ? null : 'brief'))}
              >
                <div>
                  <label className={labelClass}>Product Name</label>
                  <input
                    type="text"
                    value={productName}
                    onChange={(e) => setProductName(e.target.value)}
                    placeholder="e.g. Lumina Wireless Earbuds"
                    className={inputClass}
                    required
                  />
                </div>

                <div>
                  <label className={labelClass}>Offer / Objective</label>
                  <input
                    type="text"
                    value={offerObjective}
                    onChange={(e) => setOfferObjective(e.target.value)}
                    placeholder="e.g. 50% Off Spring Launch"
                    className={inputClass}
                    required
                  />
                </div>

                <div>
                  <label className={labelClass}>Description & USP</label>
                  <textarea
                    value={productDesc}
                    onChange={(e) => setProductDesc(e.target.value)}
                    placeholder="Key features, benefits, value proposition..."
                    rows={2}
                    className={`${inputClass} resize-none`}
                  />
                </div>
              </StudioSection>

              {/* ── 2. PRODUCT PHOTOS ── */}
              <StudioSection
                icon={<Camera className="w-3.5 h-3.5 text-[var(--cleo-primary)]" />}
                title="Product Photos"
                summary={selectedFiles.length > 0 ? `${selectedFiles.length} photos` : undefined}
                open={openSection === 'photos'}
                onToggle={() => setOpenSection((s) => (s === 'photos' ? null : 'photos'))}
              >
                {selectedFiles.length > 0 ? (
                  <div className="space-y-1.5">
                    <div className="max-h-40 overflow-y-auto space-y-1 pr-1">
                      {filePreviews.map((p, idx) => (
                        <div
                          key={idx}
                          className="flex items-center space-x-2 px-1.5 py-1 rounded-[8px] hover:bg-[var(--cleo-surface-soft)] transition-colors"
                        >
                          <img
                            src={p.url}
                            alt={p.name}
                            className="w-7 h-7 object-contain rounded-[6px] bg-[var(--cleo-hairline-soft)] shrink-0"
                          />
                          <span className="flex-1 min-w-0 text-[10px] text-[var(--cleo-ink)] truncate">{p.name}</span>
                          <button
                            type="button"
                            onClick={() => removeFile(idx)}
                            className="p-1 rounded-full text-black/40 hover:text-[var(--studio-danger)] hover:bg-[var(--cleo-hairline-soft)] transition-colors shrink-0"
                            title="Remove photo"
                          >
                            <X className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ))}
                    </div>

                    <label className="flex items-center justify-center py-1.5 border border-dashed border-[var(--cleo-hairline)] hover:border-[var(--cleo-primary)] rounded-[8px] cursor-pointer text-[10px] text-black/55 hover:text-[var(--cleo-ink)] transition-colors">
                      <Plus className="w-3.5 h-3.5 mr-1 text-[var(--cleo-primary)]" />
                      Add more photos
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
                  <div className="relative border border-dashed border-[var(--cleo-hairline)] hover:border-[var(--cleo-primary)] rounded-[8px] p-3 text-center transition-colors">
                    <input
                      type="file"
                      multiple
                      accept="image/*"
                      onChange={handleFileChange}
                      className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
                    />
                    <div className="flex flex-col items-center space-y-0.5">
                      <Upload className="w-4 h-4 text-black/35" />
                      <span className="text-[10px] text-[var(--cleo-ink)] font-medium">
                        Drop product photos or browse
                      </span>
                      <span className="text-[9px] text-black/40">
                        Multiple photos supported
                      </span>
                    </div>
                  </div>
                )}
              </StudioSection>

              {/* ── 3. FORMAT & CANVAS ── */}
              <StudioSection
                icon={<Square className="w-3.5 h-3.5 text-[var(--cleo-primary)]" />}
                title="Format & Canvas"
                summary={activeAspect}
                open={openSection === 'format'}
                onToggle={() => setOpenSection((s) => (s === 'format' ? null : 'format'))}
              >
                <div>
                  <label className={labelClass}>Poster Type</label>
                  <div className="grid grid-cols-2 gap-1.5">
                    {[
                      { id: 'commercial_product', label: 'Product Ad' },
                      { id: 'event_announcement', label: 'Event Launch' },
                      { id: 'brand_campaign', label: 'Brand Campaign' },
                      { id: 'editorial_showcase', label: 'Editorial Hero' },
                    ].map(t => (
                      <button
                        key={t.id}
                        type="button"
                        onClick={() => setPosterTypeVal(t.id)}
                        className={`px-2 py-1.5 rounded-[8px] text-[10px] font-medium border text-left transition-all cursor-pointer ${
                          currentPosterType === t.id
                            ? 'bg-[var(--cleo-ink)] text-white border-[var(--cleo-ink)]'
                            : 'bg-transparent text-black/70 border-[var(--cleo-hairline)] hover:border-black/30'
                        }`}
                      >
                        <span className="truncate">{t.label}</span>
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <label className={labelClass}>Aspect Ratio</label>
                  <div className="grid grid-cols-5 gap-1">
                    {[
                      { id: '16:9', name: 'Wide', shape: 'w-4 h-2.5' },
                      { id: '4:3', name: 'Land', shape: 'w-3.5 h-2.5' },
                      { id: '1:1', name: 'Square', shape: 'w-3 h-3' },
                      { id: '3:4', name: 'Port', shape: 'w-2.5 h-3.5' },
                      { id: '9:16', name: 'Story', shape: 'w-2 h-4' },
                    ].map(r => (
                      <button
                        key={r.id}
                        type="button"
                        onClick={() => onSelectAspect?.(r.id)}
                        className={`p-1 py-1.5 rounded-[8px] border flex flex-col items-center justify-center transition-all cursor-pointer ${
                          activeAspect === r.id
                            ? 'bg-[var(--cleo-ink)] text-white border-[var(--cleo-ink)]'
                            : 'bg-transparent text-black/70 border-[var(--cleo-hairline)] hover:border-black/30'
                        }`}
                        title={`${r.id} (${r.name})`}
                      >
                        <div
                          className={`border rounded-[2px] mb-1 ${r.shape} ${
                            activeAspect === r.id ? 'border-white bg-white/25' : 'border-black/40 bg-black/5'
                          }`}
                        />
                        <span className="text-[9px] font-semibold leading-none">{r.id}</span>
                      </button>
                    ))}
                  </div>
                </div>
              </StudioSection>

              {/* ── 4. DESIGN DIRECTION ── */}
              <StudioSection
                icon={<Palette className="w-3.5 h-3.5 text-[var(--cleo-primary)]" />}
                title="Design Direction"
                summary={currentMoodTags.length > 0 ? `${currentMoodTags.length} moods` : (currentDesignStyle ? 'Style set' : undefined)}
                open={openSection === 'design'}
                onToggle={() => setOpenSection((s) => (s === 'design' ? null : 'design'))}
              >
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className={labelClass + '!mb-0'}>Art Direction</label>
                    {currentArtDirection && (
                      <button
                        type="button"
                        onClick={() => setArtDirectionVal('')}
                        className="p-0.5 text-black/40 hover:text-black/70 cursor-pointer shrink-0"
                        title="Clear art direction"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    )}
                  </div>
                  <textarea
                    rows={2}
                    value={currentArtDirection}
                    onChange={(e) => setArtDirectionVal(e.target.value)}
                    placeholder="e.g. 70s film photography, warm grain, casual humor — any era, mood or lighting"
                    className={`${inputClass} resize-none leading-relaxed`}
                  />
                  <p className="text-[9px] text-black/40 mt-1 leading-snug">
                    Your free-text creative voice — outranks the chips. Controls you leave unset each draw a fresh look per run.
                  </p>
                </div>

                <div>
                  <label className={labelClass}>Design Style</label>
                  <div className="flex flex-wrap gap-1">
                    {[
                      { id: 'modern_minimalist', label: 'Modern Minimalist' },
                      { id: 'luxury_editorial', label: 'Luxury Editorial' },
                      { id: 'cyberpunk_futuristic', label: 'Cyberpunk' },
                      { id: 'organic_nature', label: 'Organic Nature' },
                      { id: 'retro_vintage', label: 'Retro Vintage' },
                    ].map(s => (
                      <button
                        key={s.id}
                        type="button"
                        onClick={() => setDesignStyleVal(s.id)}
                        className={`px-2 py-1 rounded-[8px] text-[10px] font-medium border transition-all cursor-pointer ${
                          currentDesignStyle === s.id
                            ? 'bg-[var(--cleo-ink)] text-white border-[var(--cleo-ink)]'
                            : 'bg-transparent text-black/70 border-[var(--cleo-hairline)] hover:border-black/30'
                        }`}
                      >
                        {s.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <label className={labelClass}>Color Theme</label>
                  <div className="flex flex-wrap gap-1">
                    {[
                      { id: 'dark_moody_gold', label: 'Dark Moody Gold', dots: ['#0f0f0f', '#d4af37'] },
                      { id: 'monochrome_neon', label: 'Monochrome Neon', dots: ['#ffffff', '#00f0ff'] },
                      { id: 'warm_earthy', label: 'Warm Earthy', dots: ['#a0522d', '#708238'] },
                      { id: 'vibrant_pastel', label: 'Vibrant Pastel', dots: ['#d7c4f0', '#fed7aa'] },
                      { id: 'electric_vibrant', label: 'Electric Vibrant', dots: ['#ff007a', '#00ffff'] },
                    ].map(c => (
                      <button
                        key={c.id}
                        type="button"
                        onClick={() => setColorThemeVal(c.id)}
                        className={`px-2 py-1 rounded-[8px] text-[10px] font-medium border flex items-center gap-1.5 transition-all cursor-pointer ${
                          currentColorTheme === c.id
                            ? 'bg-[var(--cleo-ink)] text-white border-[var(--cleo-ink)]'
                            : 'bg-transparent text-black/70 border-[var(--cleo-hairline)] hover:border-black/30'
                        }`}
                      >
                        <span className="flex -space-x-1 items-center">
                          {c.dots.map((dot, i) => (
                            <span key={i} className="w-2.5 h-2.5 rounded-full border border-black/20" style={{ backgroundColor: dot }} />
                          ))}
                        </span>
                        <span>{c.label}</span>
                      </button>
                    ))}
                  </div>

                  <div className="flex items-center space-x-1.5 mt-2">
                    <input
                      type="color"
                      value={currentCustomHex || '#38bdf8'}
                      onChange={(e) => setCustomHexVal(e.target.value)}
                      className="w-6 h-6 rounded-[6px] border border-[var(--cleo-hairline)] cursor-pointer p-0 bg-transparent shrink-0"
                      title="Pick accent color"
                    />
                    <input
                      type="text"
                      value={currentCustomHex}
                      onChange={(e) => setCustomHexVal(e.target.value)}
                      placeholder="Custom hex (e.g. #38bdf8)"
                      className={`${inputClass} font-mono text-[10px]`}
                    />
                    {currentCustomHex && (
                      <button
                        type="button"
                        onClick={() => setCustomHexVal('')}
                        className="p-1 text-black/40 hover:text-black/70 cursor-pointer shrink-0"
                        title="Clear custom color"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    )}
                  </div>
                </div>

                <div>
                  <label className={labelClass}>Copy Layout</label>
                  <select
                    value={currentCopyLayout}
                    onChange={(e) => setCopyLayoutVal(e.target.value)}
                    className={inputClass}
                  >
                    <option value="">Balanced automatic composition</option>
                    <option value="top_header">Top header — reserve space for headline</option>
                    <option value="bottom_banner">Bottom banner — reserve space for CTA</option>
                    <option value="split_side">Split left / right — side margin for text</option>
                    <option value="centered_hero">Centered hero focus</option>
                    <option value="open_minimal">Full open canvas — wide negative space</option>
                  </select>
                </div>

                <div>
                  <label className={labelClass}>Mood ({currentMoodTags.length})</label>
                  <div className="flex flex-wrap gap-1">
                    {[
                      'Premium',
                      'Energetic',
                      'Serene',
                      'Bold',
                      'Playful',
                      'Sophisticated',
                      'Futuristic',
                      'Dramatic',
                    ].map(tag => {
                      const active = currentMoodTags.includes(tag);
                      return (
                        <button
                          key={tag}
                          type="button"
                          onClick={() => toggleMoodTag(tag)}
                          className={`px-2 py-0.5 rounded-[50px] text-[10px] font-medium border transition-all cursor-pointer ${
                            active
                              ? 'bg-[var(--cleo-ink)] text-white border-[var(--cleo-ink)]'
                              : 'bg-transparent text-black/65 border-[var(--cleo-hairline)] hover:border-black/30'
                          }`}
                        >
                          {tag}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </StudioSection>

              {/* ── 5. VISUAL STAGING ── */}
              <StudioSection
                icon={<Cpu className="w-3.5 h-3.5 text-[var(--cleo-primary)]" />}
                title="Visual Staging"
                summary={stagingArchetype === 'auto' ? 'Auto' : 'Set'}
                open={openSection === 'staging'}
                onToggle={() => setOpenSection((s) => (s === 'staging' ? null : 'staging'))}
              >
                <div>
                  <label className={labelClass}>Staging Archetype</label>
                  <select
                    value={stagingArchetype}
                    onChange={(e) => onStagingArchetypeChange?.(e.target.value)}
                    className={inputClass}
                  >
                    <option value="auto">Auto — AI matches the product category</option>
                    <option value="pedestal_studio">Pedestal Studio</option>
                    <option value="dynamic_splash">Dynamic Splash</option>
                    <option value="sandwich_editorial">Sandwich Editorial</option>
                    <option value="standard">Standard Minimal Studio</option>
                  </select>
                </div>

                <div>
                  <label className={labelClass}>Prompt Directives</label>
                  <input
                    type="text"
                    value={customPrompt}
                    onChange={(e) => onCustomPromptChange?.(e.target.value)}
                    placeholder="e.g. golden hour rim light, floating ice..."
                    className={inputClass}
                  />
                </div>

                {adData?.image_prompt && (
                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className={labelClass + '!mb-0'}>Prompt Architect</label>
                      <button
                        type="button"
                        onClick={() => {
                          navigator.clipboard.writeText(adData.image_prompt);
                          setCopiedPrompt(true);
                          setTimeout(() => setCopiedPrompt(false), 2000);
                        }}
                        className="flex items-center gap-1 text-[9px] font-mono text-black/55 hover:text-[var(--cleo-ink)] transition-colors cursor-pointer px-1.5 py-0.5 rounded-[6px] hover:bg-[var(--cleo-surface-soft)]"
                        title="Copy prompt"
                      >
                        {copiedPrompt ? <Check className="w-3 h-3 text-[var(--cleo-success)]" /> : <Copy className="w-3 h-3" />}
                        {copiedPrompt ? 'Copied' : 'Copy'}
                      </button>
                    </div>
                    <p className="text-[10px] text-black/70 leading-relaxed font-mono bg-[var(--cleo-surface-soft)] p-2 rounded-[8px] max-h-40 overflow-y-auto select-all whitespace-pre-wrap">
                      {adData.image_prompt}
                    </p>
                  </div>
                )}
              </StudioSection>

              {/* ── 6. BRAND KIT VAULT — optional identity setup, not core generation ── */}
              <BrandKitVault
                brandId={brandId}
                onBrandKitChange={onBrandKitChange}
                open={openSection === 'brand'}
                onToggle={() => setOpenSection((s) => (s === 'brand' ? null : 'brand'))}
              />

              {/* ── GENERATE — pinned, always reachable ── */}
              <div className="sticky bottom-0 -mx-3 px-3 py-2.5 bg-[var(--cleo-canvas)] border-t border-[var(--cleo-hairline)] z-10">
                <button
                  type="submit"
                  disabled={loading || adGenerating}
                  className="w-full py-2.5 px-3 rounded-[8px] bg-[var(--cleo-primary)] hover:bg-[#1a1a1a] active:scale-[0.98] text-[var(--cleo-on-primary)] font-medium text-[11px] disabled:opacity-50 transition-all cursor-pointer"
                >
                  {loading || adGenerating ? 'Generating…' : 'Generate Poster'}
                </button>
              </div>
            </form>
          </div>
        )}

        {/* TAB 2: LAYERS */}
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
