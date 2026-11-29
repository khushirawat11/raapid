const P: Record<string, string> = {
  overview: "M3 13h8V3H3v10zm0 8h8v-6H3v6zm10 0h8V11h-8v10zm0-18v6h8V3h-8z",
  docs: "M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8l-6-6zm0 2l4 4h-4V4zM8 13h8v2H8v-2zm0 4h8v2H8v-2z",
  workspace: "M12 2a10 10 0 100 20 10 10 0 000-20zm0 3a1 1 0 011 1v5.6l3.7 2.2a1 1 0 01-1 1.7l-4.2-2.5A1 1 0 0111 12V6a1 1 0 011-1z",
  ledger: "M4 4h16v4H4V4zm0 6h16v4H4v-4zm0 6h16v4H4v-4z",
  eval: "M9 11l3 3 8-8-1.4-1.4L12 11.2 10.4 9.6 9 11zm-5 8V5a2 2 0 012-2h9v2H6v14h12v-6h2v6a2 2 0 01-2 2H6a2 2 0 01-2-2z",
  review: "M12 2l8 3v6c0 5-3.4 9.4-8 11-4.6-1.6-8-6-8-11V5l8-3zm-1 13l6-6-1.4-1.4L11 12.2 8.9 10.1 7.5 11.5 11 15z",
  check: "M5 12.5l4.5 4.5L19 7.5",
  chevron: "M9 6l6 6-6 6",
  alert: "M12 3l10 18H2L12 3zm-1 7v5h2v-5h-2zm0 7v2h2v-2h-2z",
  x: "M6 6l12 12M18 6L6 18",
  help: "M12 2a10 10 0 100 20 10 10 0 000-20zm-1 15v-2h2v2h-2zm1-11a3.5 3.5 0 011.7 6.6c-.5.3-.7.6-.7 1.4h-2c0-1.6.7-2.3 1.4-2.8A1.5 1.5 0 0012 8a1.5 1.5 0 00-1.5 1.5h-2A3.5 3.5 0 0112 6z",
  split: "M7 4v5a3 3 0 003 3h4a3 3 0 013 3v5M7 4L4 7m3-3l3 3M17 20l-3-3m3 3l3-3",
  tool: "M21 7.5a5.5 5.5 0 01-7.3 5.2L6.4 20a2 2 0 01-2.8-2.8l7.3-7.3A5.5 5.5 0 0118 3l-3.2 3.2 1.4 3.4 3.4 1.4L21 7.5z",
  clock: "M12 2a10 10 0 100 20 10 10 0 000-20zm1 5v5.4l3.5 2.1-1 1.7L11 13V7h2z",
  link: "M10 13a5 5 0 007 0l3-3a5 5 0 00-7-7l-1 1M14 11a5 5 0 00-7 0l-3 3a5 5 0 007 7l1-1",
  search: "M11 4a7 7 0 105 11.9l4.6 4.6 1.4-1.4-4.6-4.6A7 7 0 0011 4z",
  play: "M8 5v14l11-7L8 5z",
  copy: "M9 9h11v11H9V9zM4 4h11v3H7v8H4V4z",
  shield: "M12 2l8 3v6c0 5-3.4 9.4-8 11-4.6-1.6-8-6-8-11V5l8-3z",
  ban: "M12 2a10 10 0 100 20 10 10 0 000-20zM5.7 5.7l12.6 12.6",
  chev: "M9 6l6 6-6 6",
  bolt: "M13 2L4 14h6l-1 8 9-12h-6l1-8z",
  pause: "M8 5h3v14H8V5zm5 0h3v14h-3V5z",
  layers: "M12 2l10 5-10 5L2 7l10-5zm0 11l8-4 2 1-10 5-10-5 2-1 8 4zm0 5l8-4 2 1-10 5-10-5 2-1 8 4z",
};
const STROKE_PATHS: Record<string, string> = {
  note: "M8 3h7l4 4v14H8V3zm7 0v4h4M10.5 12h5M10.5 16h5",
  discharge: "M4 20V9l8-6 8 6v11M9.5 20v-6h5v6",
  pill: "M9 3.5a4.2 4.2 0 00-3 7.2l7.3 7.3a4.2 4.2 0 006-6L12 4.7A4.2 4.2 0 009 3.5zM8.5 9.5l6 6",
  policy: "M12 3l7 3v5.5c0 4.6-3 8.4-7 9.5-4-1.1-7-4.9-7-9.5V6l7-3zM9 12l2 2 4-4",
  book: "M4 5a2 2 0 012-2h13v16H6a2 2 0 00-2 2V5zM4 19h15",
  upload: "M12 16V4M7 9l5-5 5 5M4 20h16",
  flask: "M9 3h6M10 3v6l-5 9.5A2 2 0 006.8 21h10.4a2 2 0 001.8-2.5L14 9V3M8 15h8",
};
Object.assign(P, STROKE_PATHS);
const STROKE = new Set(["check", "x", "split", "link", "ban", ...Object.keys(STROKE_PATHS)]);

export function Icon({ name, size = 18 }: { name: string; size?: number }) {
  const stroke = STROKE.has(name);
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" focusable="false"
      fill={stroke ? "none" : "currentColor"} stroke={stroke ? "currentColor" : "none"}
      strokeWidth={stroke ? 2.2 : 0} strokeLinecap="round" strokeLinejoin="round">
      <path d={P[name] || P.help} />
    </svg>
  );
}
