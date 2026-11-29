/** MedNexa mark, concept A "Nexus": three evidence nodes joined to one claim at the centre.
 *  Original geometry; colours come from the design tokens so the mark follows the active theme. */
export function BrandMark({ size = 34 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" aria-hidden="true" focusable="false">
      <path d="M20 8 L8 30 M20 8 L32 30 M8 30 L32 30" stroke="var(--mark-core)" strokeWidth="1.9" strokeLinecap="round" fill="none" opacity="0.5" />
      <circle cx="20" cy="8" r="5.6" fill="var(--mark-1)" />
      <circle cx="8" cy="30" r="5.6" fill="var(--mark-2)" />
      <circle cx="32" cy="30" r="5.6" fill="var(--mark-3)" />
      <circle cx="20" cy="22" r="2.9" fill="var(--mark-core)" />
    </svg>
  );
}

export function Wordmark() {
  return <span className="mx-wordmark" aria-label="MedNexa">MED<i>NEXA</i></span>;
}
