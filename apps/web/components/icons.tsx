/** The phone menu's icons: one weight, square ends, drawn on a 24 grid to sit with the lettering. */

const PATHS: Record<string, string> = {
  home: "M4 5 L9 3 C10 6 14 6 15 3 L20 5 L22 11 L18 12 V21 H6 V12 L2 11Z",
  find: "M10 3 A7 7 0 1 0 10 17 A7 7 0 1 0 10 3 M15 15 L21 21",
  watch: "M2 12 C6 5 18 5 22 12 C18 19 6 19 2 12Z M12 9 A3 3 0 1 0 12 15 A3 3 0 1 0 12 9",
  check: "M3 13 L9 19 L21 5",
  decide: "M5 22 V3 H19 L15 8 L19 13 H5",
  compare: "M7 21 V9 M17 21 V3 M3 21 H21",
  explore: "M3 3 V21 H21 M8 15 V15.100 M12 9 V9.100 M16 12 V12.100 M19 6 V6.100",
  club: "M4 3 H20 V12 C20 17 16 20 12 22 C8 20 4 17 4 12Z M12 3 V22 M4 11 H20",
  gaps: "M3 3 H21 V21 H3Z M12 3 V21 M3 8 H7 V16 H3 M21 8 H17 V16 H21",
  insights: "M3 17 L9 10 L14 14 L21 5 M16 5 H21 V10",
  video: "M3 5 H21 V19 H3Z M10 9 L15 12 L10 15Z",
  ask: "M3 4 H21 V17 H12 L7 21 V17 H3Z",
  simulator: "M3 7 H21 M3 17 H21 M9 3 V11 M16 13 V21",
  integrity: "M12 2 L21 5 V12 C21 17 17 20 12 22 C7 20 3 17 3 12 V5Z",
  abroad: "M12 2 A10 10 0 1 0 12 22 A10 10 0 1 0 12 2 M2 12 H22 M12 2 C7 8 7 16 12 22 C17 16 17 8 12 2",
};

export function Icon({ name, size = 22 }: { name: keyof typeof PATHS | string; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.200" strokeLinecap="square" aria-hidden="true" focusable="false">
      <path d={PATHS[name] ?? PATHS.home} />
    </svg>
  );
}
