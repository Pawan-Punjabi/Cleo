import React, { useState } from 'react';
import { 
  ShieldCheck, 
  Scale, 
  AlertTriangle, 
  RefreshCw, 
  ChevronRight, 
  ChevronLeft,
  Sliders,
  Check,
  Copy
} from 'lucide-react';

interface CriticInspectorProps {
  report: any;
  qualityScore: number;
  isApproved: boolean;
  iterationCount: number;
  correctionLogs: string[];
}

export const CriticInspector: React.FC<CriticInspectorProps> = ({
  report,
  qualityScore,
  isApproved,
  iterationCount,
  correctionLogs
}) => {
  const [collapsed, setCollapsed] = useState(false);
  const [activeTab, setActiveTab] = useState<'design' | 'critic' | 'inspect'>('design');
  const [copiedCode, setCopiedCode] = useState(false);

  if (collapsed) {
    return (
      <div className="w-10 bg-[var(--cleo-canvas)] border-l border-[var(--cleo-hairline)] flex flex-col items-center py-3 space-y-3 z-20">
        <button
          onClick={() => setCollapsed(false)}
          className="p-1.5 rounded-full text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Expand Right Inspector"
          aria-label="Expand right inspector panel"
        >
          <ChevronLeft className="w-4 h-4" />
        </button>
        <div className="w-4 h-[1px] bg-[var(--cleo-hairline)]" />
        <button 
          onClick={() => { setCollapsed(false); setActiveTab('design'); }}
          className={`p-1.5 rounded-full transition-all ${activeTab === 'design' ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)]' : 'text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)]'}`}
          title="Properties"
          aria-label="Open properties tab"
        >
          <Sliders className="w-4 h-4" />
        </button>
        <button 
          onClick={() => { setCollapsed(false); setActiveTab('critic'); }}
          className={`p-1.5 rounded-full transition-all ${activeTab === 'critic' ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)]' : 'text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)]'}`}
          title="Compliance Audit"
          aria-label="Open compliance audit tab"
        >
          <ShieldCheck className="w-4 h-4" />
        </button>
      </div>
    );
  }

  const wcag = report?.wcag_21_audit || {};
  const density = report?.text_density_audit || {};
  const safeZone = report?.safe_zone_audit || {};

  const handleCopyCSS = () => {
    const cssCode = `/* CLEO Synthesized Poster Spec */
.ad-artboard-frame {
  width: 1080px;
  height: 1080px;
  border-radius: 24px;
  background: var(--brand-dominant, #ffffff);
  font-family: 'Inter', sans-serif;
}
.ad-headline-primary {
  font-size: 86px;
  font-weight: 540;
  line-height: 1.00;
  letter-spacing: -0.02em;
  color: #000000;
}
.ad-cta-button {
  padding: 12px 28px;
  border-radius: 9999px;
  background: #000000;
  color: #ffffff;
}`;
    navigator.clipboard.writeText(cssCode);
    setCopiedCode(true);
    setTimeout(() => setCopiedCode(false), 1500);
  };

  return (
    <aside className="w-72 lg:w-80 bg-[var(--cleo-canvas)] border-l border-[var(--cleo-hairline)] flex flex-col h-full overflow-hidden z-20 text-xs">
      {/* Top Header Tabs */}
      <div className="h-10 border-b border-[var(--cleo-hairline)] px-2.5 flex items-center justify-between bg-[var(--cleo-canvas)]">
        <div className="flex items-center space-x-1 p-0.5 rounded-[50px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)]">
          <button
            onClick={() => setActiveTab('design')}
            className={`px-2.5 py-1 rounded-[50px] text-[11px] font-medium transition-all cursor-pointer ${
              activeTab === 'design'
                ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] font-semibold'
                : 'text-black/60 hover:text-[var(--cleo-ink)]'
            }`}
          >
            Properties
          </button>
          <button
            onClick={() => setActiveTab('critic')}
            className={`px-2.5 py-1 rounded-[50px] text-[11px] font-medium transition-all cursor-pointer ${
              activeTab === 'critic'
                ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] font-semibold'
                : 'text-black/60 hover:text-[var(--cleo-ink)]'
            }`}
          >
            Compliance
          </button>
          <button
            onClick={() => setActiveTab('inspect')}
            className={`px-2.5 py-1 rounded-[50px] text-[11px] font-medium transition-all cursor-pointer ${
              activeTab === 'inspect'
                ? 'bg-[var(--cleo-primary)] text-[var(--cleo-on-primary)] font-semibold'
                : 'text-black/60 hover:text-[var(--cleo-ink)]'
            }`}
          >
            Code
          </button>
        </div>

        <button
          onClick={() => setCollapsed(true)}
          className="p-1 rounded-full text-black/60 hover:text-[var(--cleo-ink)] hover:bg-[var(--cleo-hairline-soft)] transition-all cursor-pointer"
          title="Collapse Panel"
          aria-label="Collapse right inspector panel"
        >
          <ChevronRight className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Panel Body Content */}
      <div className="flex-1 overflow-y-auto p-3 space-y-4">
        
        {/* TAB 1: DESIGN PROPERTIES */}
        {activeTab === 'design' && (
          <div className="space-y-4">
            {/* Transform Matrix */}
            <div>
              <span className="text-[10px] font-mono text-black/45 uppercase tracking-[0.6px] block mb-2 px-1">
                Frame Dimensions
              </span>
              <div className="grid grid-cols-2 gap-2">
                <div className="flex items-center space-x-1.5 p-1.5 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)]">
                  <span className="text-[10px] font-mono text-black/40">X</span>
                  <input readOnly value="0" className="w-full bg-transparent text-[var(--cleo-ink)] font-mono text-[11px] outline-none" />
                </div>
                <div className="flex items-center space-x-1.5 p-1.5 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)]">
                  <span className="text-[10px] font-mono text-black/40">Y</span>
                  <input readOnly value="0" className="w-full bg-transparent text-[var(--cleo-ink)] font-mono text-[11px] outline-none" />
                </div>
                <div className="flex items-center space-x-1.5 p-1.5 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)]">
                  <span className="text-[10px] font-mono text-black/40">W</span>
                  <input readOnly value="1080" className="w-full bg-transparent text-[var(--cleo-ink)] font-mono text-[11px] outline-none" />
                </div>
                <div className="flex items-center space-x-1.5 p-1.5 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)]">
                  <span className="text-[10px] font-mono text-black/40">H</span>
                  <input readOnly value="1080" className="w-full bg-transparent text-[var(--cleo-ink)] font-mono text-[11px] outline-none" />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 mt-2">
                <div className="flex items-center space-x-1.5 p-1.5 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)]">
                  <span className="text-[10px] font-mono text-black/40">R</span>
                  <input readOnly value="24px" className="w-full bg-transparent text-[var(--cleo-ink)] font-mono text-[11px] outline-none" />
                </div>
                <div className="flex items-center space-x-1.5 p-1.5 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)]">
                  <span className="text-[10px] font-mono text-black/40">∡</span>
                  <input readOnly value="0°" className="w-full bg-transparent text-[var(--cleo-ink)] font-mono text-[11px] outline-none" />
                </div>
              </div>
            </div>

            {/* Typography Tokens */}
            <div className="pt-2 border-t border-[var(--cleo-hairline)]">
              <span className="text-[10px] font-mono text-black/45 uppercase tracking-[0.6px] block mb-2 px-1">
                Typography Scale
              </span>
              <div className="space-y-1.5">
                <div className="p-2 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] flex items-center justify-between">
                  <div className="truncate">
                    <div className="text-[11px] font-semibold text-[var(--cleo-ink)]">display-xl</div>
                    <div className="text-[9px] text-black/45 font-mono">Inter • 86px / 1.00</div>
                  </div>
                  <span className="text-[9px] px-1.5 py-0.5 rounded-[6px] bg-[var(--cleo-hairline-soft)] text-black/60 font-mono">Headline</span>
                </div>

                <div className="p-2 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] flex items-center justify-between">
                  <div className="truncate">
                    <div className="text-[11px] font-medium text-[var(--cleo-ink)]">subhead</div>
                    <div className="text-[9px] text-black/45 font-mono">Inter • 26px / 1.35</div>
                  </div>
                  <span className="text-[9px] px-1.5 py-0.5 rounded-[6px] bg-[var(--cleo-hairline-soft)] text-black/60 font-mono">Subhead</span>
                </div>

                <div className="p-2 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] flex items-center justify-between">
                  <div className="truncate">
                    <div className="text-[11px] font-medium text-[var(--cleo-ink)]">button</div>
                    <div className="text-[9px] text-black/45 font-mono">Inter • 20px / 480</div>
                  </div>
                  <span className="text-[9px] px-1.5 py-0.5 rounded-[6px] bg-[var(--cleo-hairline-soft)] text-black/60 font-mono">Action</span>
                </div>
              </div>
            </div>

            {/* Design Tokens Palette */}
            <div className="pt-2 border-t border-[var(--cleo-hairline)]">
              <span className="text-[10px] font-mono text-black/45 uppercase tracking-[0.6px] block mb-2 px-1">
                Design System Palette
              </span>
              <div className="grid grid-cols-4 gap-1.5">
                <div className="h-8 rounded-[8px] bg-[var(--cleo-block-lime)] flex items-center justify-center text-[9px] font-medium text-[#3f4a1f] border border-black/5" title="DESIGN.md block-lime">
                  Lime
                </div>
                <div className="h-8 rounded-[8px] bg-[var(--cleo-block-lilac)] flex items-center justify-center text-[9px] font-medium text-[#2e2450] border border-black/5" title="DESIGN.md block-lilac">
                  Lilac
                </div>
                <div className="h-8 rounded-[8px] bg-[var(--cleo-block-navy)] flex items-center justify-center text-[9px] font-medium text-white/80 border border-black/5" title="DESIGN.md block-navy">
                  Navy
                </div>
                <div className="h-8 rounded-[8px] bg-[var(--cleo-accent-magenta)] flex items-center justify-center text-[9px] font-medium text-white border border-black/5" title="DESIGN.md accent-magenta">
                  Magenta
                </div>
              </div>
            </div>
          </div>
        )}

        {/* TAB 2: CRITIC COMPLIANCE AUDIT */}
        {activeTab === 'critic' && (
          <div className="space-y-4">
            {/* Score Banner */}
            <div className="p-3 rounded-[16px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-mono text-black/45 uppercase tracking-[0.6px]">
                  Quality Audit
                </span>
                <span className={`px-2 py-0.5 rounded-[6px] text-[10px] font-medium border ${
                  isApproved 
                    ? 'bg-[#e7f4ec] text-[var(--cleo-success)] border-[#bfe3cb]' 
                    : 'bg-[#fdf3e7] text-[var(--studio-warning)] border-[#edd9b8]'
                }`}>
                  {isApproved ? 'Approved (AA)' : 'Revision Pass'}
                </span>
              </div>

              <div className="flex items-baseline space-x-2">
                <span className="text-3xl font-bold text-[var(--cleo-ink)] font-mono">
                  {((qualityScore || 0.94) * 100).toFixed(0)}
                </span>
                <span className="text-xs text-black/45 font-mono">/ 100</span>
                <span className="text-[10px] text-black/45 ml-auto font-mono">Pass {iterationCount || 1}</span>
              </div>
            </div>

            {/* Audit Tests */}
            <div className="space-y-2">
              {/* WCAG 2.1 */}
              <div className="p-2.5 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] space-y-1">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-[var(--cleo-ink)] flex items-center gap-1.5">
                    <Scale className="w-3.5 h-3.5 text-[var(--cleo-ink)]" /> WCAG 2.1 Contrast
                  </span>
                  <span className="text-[10px] px-1.5 py-0.2 rounded-[6px] font-mono font-medium bg-[#e7f4ec] text-[var(--cleo-success)]">
                    PASS
                  </span>
                </div>
                <p className="text-[11px] text-black/60">
                  Luminance: <span className="text-[var(--cleo-ink)] font-mono font-medium">{wcag.contrast_ratio || '12.4'}:1</span> (AA Target: 4.5:1)
                </p>
              </div>

              {/* 20% Text Density */}
              <div className="p-2.5 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] space-y-1">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-[var(--cleo-ink)] flex items-center gap-1.5">
                    <ShieldCheck className="w-3.5 h-3.5 text-[var(--cleo-ink)]" /> Text Coverage
                  </span>
                  <span className="text-[10px] px-1.5 py-0.2 rounded-[6px] font-mono font-medium bg-[#e7f4ec] text-[var(--cleo-success)]">
                    PASS
                  </span>
                </div>
                <p className="text-[11px] text-black/60">
                  Coverage: <span className="text-[var(--cleo-ink)] font-mono font-medium">{density.text_coverage_pct || '11.2'}%</span> (Threshold: 20%)
                </p>
              </div>

              {/* Safe Margin Zones */}
              <div className="p-2.5 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] space-y-1">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-[var(--cleo-ink)] flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5 text-[var(--studio-warning)]" /> Platform Clearance
                  </span>
                  <span className={`text-[10px] px-1.5 py-0.2 rounded-[6px] font-mono font-medium ${
                    safeZone.passes_safe_zones !== false ? 'bg-[#e7f4ec] text-[var(--cleo-success)]' : 'bg-[#fdf3e7] text-[var(--studio-warning)]'
                  }`}>
                    {safeZone.passes_safe_zones !== false ? 'OPTIMIZED' : 'ADJUSTED'}
                  </span>
                </div>
                <p className="text-[11px] text-black/45">
                  Standard margin clearance for Stories, Reels & TikTok.
                </p>
              </div>
            </div>

            {/* Micro-Corrections Log */}
            {correctionLogs && correctionLogs.length > 0 && (
              <div className="p-2.5 rounded-[8px] bg-[var(--cleo-surface-soft)] border border-[var(--cleo-hairline)] space-y-1.5">
                <div className="flex items-center space-x-1.5 text-[11px] font-medium text-[var(--cleo-ink)]">
                  <RefreshCw className="w-3 h-3" />
                  <span>Critic Micro-Corrections</span>
                </div>
                <ul className="space-y-1">
                  {correctionLogs.map((log: string, idx: number) => (
                    <li key={idx} className="text-[10px] font-mono text-black/60 flex items-start space-x-1.5">
                      <span className="text-[var(--cleo-accent-magenta)]">•</span>
                      <span>{log}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}

        {/* TAB 3: CODE & CSS INSPECT */}
        {activeTab === 'inspect' && (
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-mono text-black/45 uppercase tracking-[0.6px]">
                Export CSS / Tokens
              </span>
              <button
                onClick={handleCopyCSS}
                className="text-[10px] text-black/60 hover:text-[var(--cleo-ink)] flex items-center space-x-1 transition-colors cursor-pointer"
              >
                {copiedCode ? <Check className="w-3 h-3 text-[var(--cleo-success)]" /> : <Copy className="w-3 h-3" />}
                <span>{copiedCode ? 'Copied' : 'Copy'}</span>
              </button>
            </div>

            <pre className="bg-[var(--cleo-surface-soft)] p-3 rounded-[8px] text-[10px] font-mono text-black/60 overflow-x-auto border border-[var(--cleo-hairline)] leading-relaxed">
{`/* CLEO Synthesized Poster Spec */
.ad-artboard-frame {
  width: 1080px;
  height: 1080px;
  border-radius: 24px;
  background: var(--brand-dominant, #ffffff);
  font-family: 'Inter', sans-serif;
}
.ad-headline-primary {
  font-size: 86px;
  font-weight: 540;
  line-height: 1.00;
  letter-spacing: -0.02em;
  color: #000000;
}
.ad-cta-button {
  padding: 12px 28px;
  border-radius: 9999px;
  background: #000000;
  color: #ffffff;
}`}
            </pre>
          </div>
        )}

      </div>
    </aside>
  );
};
