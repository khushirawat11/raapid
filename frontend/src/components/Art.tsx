/* Custom SVG art for MedNexa. Decorative (aria-hidden) unless a label is given. Colours come from Coral Pop tokens. */

/** Hero illustration: evidence nodes linked to a source document, a verification seal, and a small clinical trend. */
export function HeroArt() {
  return (
    <svg className="hero-art" viewBox="0 0 420 320" aria-hidden="true" focusable="false">
      <defs>
        <radialGradient id="ha-node" cx="35%" cy="30%" r="75%">
          <stop offset="0%" stopColor="#f7e6dd" /><stop offset="100%" stopColor="#8f3152" />
        </radialGradient>
        <radialGradient id="ha-plum" cx="35%" cy="30%" r="75%">
          <stop offset="0%" stopColor="#6d6496" /><stop offset="100%" stopColor="#7a2844" />
        </radialGradient>
        <linearGradient id="ha-sheet" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#fbf8f2" /><stop offset="100%" stopColor="#efe8dc" />
        </linearGradient>
        <linearGradient id="ha-seal" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#b9587a" /><stop offset="100%" stopColor="#7a2844" />
        </linearGradient>
      </defs>
      {/* layered background shapes */}
      <circle cx="300" cy="150" r="120" fill="#8f2f55" opacity="0.10" />
      <circle cx="80" cy="260" r="70" fill="#b9587a" opacity="0.22" />
      <path d="M40 60 q40 -30 90 -10 t80 20" fill="none" stroke="#7a2844" strokeWidth="2" opacity="0.25" strokeDasharray="4 6" />
      {/* connections */}
      <g stroke="#8f2f55" strokeWidth="2.2" fill="none" strokeLinecap="round" opacity="0.7">
        <path d="M70 110 L150 150" /><path d="M70 210 L150 170" /><path d="M150 150 L230 96" />
        <path d="M150 170 L230 230" /><path d="M230 96 L300 150" /><path d="M230 230 L300 150" />
      </g>
      {/* source document */}
      <g transform="translate(150 70)">
        <path d="M0 0 h96 l28 28 v156 a8 8 0 0 1 -8 8 h-116 a8 8 0 0 1 -8 -8 v-176 a8 8 0 0 1 8 -8z" fill="url(#ha-sheet)" stroke="#9b4a31" strokeOpacity="0.35" />
        <path d="M96 0 v28 h28" fill="#efe8dc" stroke="#9b4a31" strokeOpacity="0.35" />
        <rect x="16" y="46" width="54" height="7" rx="3.5" fill="#7a2844" opacity="0.55" />
        <rect x="16" y="64" width="78" height="5" rx="2.5" fill="#8f2f55" opacity="0.35" />
        <rect x="16" y="78" width="66" height="5" rx="2.5" fill="#8f2f55" opacity="0.35" />
        <rect x="16" y="92" width="74" height="5" rx="2.5" fill="#8f2f55" opacity="0.35" />
        <rect x="16" y="112" width="40" height="18" rx="9" fill="#7a2844" opacity="0.85" />
        <path d="M24 121 l4 4 l8 -9" stroke="#fff" strokeWidth="2.6" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      </g>
      {/* evidence nodes */}
      <circle cx="70" cy="110" r="15" fill="url(#ha-node)" />
      <circle cx="70" cy="210" r="13" fill="url(#ha-plum)" />
      <circle cx="150" cy="150" r="11" fill="url(#ha-plum)" />
      <circle cx="150" cy="170" r="9" fill="url(#ha-node)" />
      <circle cx="230" cy="96" r="12" fill="url(#ha-node)" />
      <circle cx="230" cy="230" r="12" fill="url(#ha-plum)" />
      <circle cx="300" cy="150" r="16" fill="url(#ha-seal)" />
      <path d="M292 151 l6 6 l11 -12" stroke="#13203a" strokeWidth="3" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      {/* clinical trend */}
      <g transform="translate(300 230)">
        <rect x="0" y="0" width="70" height="46" rx="10" fill="#fbf8f2" opacity="0.92" />
        <rect x="10" y="26" width="8" height="14" rx="2" fill="#8f3152" />
        <rect x="22" y="18" width="8" height="22" rx="2" fill="#8f2f55" />
        <rect x="34" y="12" width="8" height="28" rx="2" fill="#7a2844" />
        <rect x="46" y="6" width="8" height="34" rx="2" fill="#b9587a" />
      </g>
    </svg>
  );
}

/** Small KPI glyphs: one per metric, drawn in the card's accent colour. */
export function KpiGlyph({ kind }: { kind: "docs" | "cases" | "evidence" | "review" }) {
  const common = { width: 26, height: 26, viewBox: "0 0 26 26", "aria-hidden": true, focusable: false } as const;
  if (kind === "docs") return (
    <svg {...common}><path d="M6 3h10l5 5v15H6z" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" /><path d="M16 3v5h5" fill="none" stroke="currentColor" strokeWidth="2" /><path d="M9 13h9M9 17h6" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>
  );
  if (kind === "cases") return (
    <svg {...common}><rect x="5" y="5" width="16" height="18" rx="3" fill="none" stroke="currentColor" strokeWidth="2" /><path d="M9 3h8v4H9z" fill="currentColor" opacity="0.5" /><circle cx="10" cy="13" r="1.4" fill="currentColor" /><circle cx="10" cy="18" r="1.4" fill="currentColor" /><path d="M13 13h4M13 18h4" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>
  );
  if (kind === "evidence") return (
    <svg {...common}><path d="M13 3l8 3v7c0 5-3.6 8.6-8 10-4.4-1.4-8-5-8-10V6z" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" /><path d="M9.5 13l2.5 2.5 5-5.5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" /></svg>
  );
  return (
    <svg {...common}><circle cx="11" cy="9" r="4" fill="none" stroke="currentColor" strokeWidth="2" /><path d="M4 22c0-4 3-6.5 7-6.5s7 2.5 7 6.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /><circle cx="20" cy="18" r="4" fill="currentColor" opacity="0.9" /><path d="M18.3 18l1.2 1.2 2.3-2.4" stroke="#fff" strokeWidth="1.4" fill="none" strokeLinecap="round" /></svg>
  );
}

/** Progress ring for a real ratio (0..1). Caption is text, so the value never depends on colour. */
export function Ring({ value, color, label }: { value: number; color: string; label: string }) {
  const r = 17, c = 2 * Math.PI * r, v = Math.max(0, Math.min(1, value));
  return (
    <svg className="kpi-ring" width="48" height="48" viewBox="0 0 48 48" role="img" aria-label={label}>
      <circle cx="24" cy="24" r={r} fill="none" stroke="currentColor" strokeOpacity="0.14" strokeWidth="5" />
      <circle cx="24" cy="24" r={r} fill="none" stroke={color} strokeWidth="5" strokeLinecap="round" strokeDasharray={`${c * v} ${c}`} transform="rotate(-90 24 24)" />
    </svg>
  );
}
