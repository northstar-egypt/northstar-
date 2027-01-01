/** The pitch a match video is drawn on: the clip's own screen and a player's file share it. */

import { HeatField } from "@/components/video-field";
import type { VideoDetail } from "@/lib/types";

/** Neutral team colours: the report knows which players belong together, not the kit colours. */
export const TEAM_COLOURS = ["#e5333d", "#3b8fe0"];
export const teamName = (team: number) => `Team ${String.fromCharCode(65 + team)}`;

/** A heatmap with every given player's average position on it. */
export function VideoPitch({
  clip,
  grid,
  tint,
  selected,
  onPick,
  label = "Pitch with heatmap and average positions",
}: {
  clip: Pick<VideoDetail, "pitchLength" | "pitchWidth" | "cell" | "players">;
  grid: number[][];
  tint: string;
  selected?: number;
  /** Absent where there is nobody else to pick, such as a player's own file. */
  onPick?: (track: number) => void;
  label?: string;
}) {
  const m = 5; // SVG units per metre
  const W = clip.pitchLength * m;
  const H = clip.pitchWidth * m;

  return (
    <div className="relative bg-[#131315]">
    <HeatField grid={grid} length={clip.pitchLength} width={clip.pitchWidth} tint={tint} />
    <svg viewBox={`0 0 ${W} ${H}`} className="relative block w-full" role="img" aria-label={label}>
      <PitchLines W={W} H={H} m={m} colour="rgba(255,255,255,0.28)" />
      {clip.players.map((p) => {
        const on = p.track === selected;
        return (
          <g key={p.track} className={onPick && "cursor-pointer"} onClick={onPick && (() => onPick(p.track))}>
            <circle
              cx={p.meanXy[0] * m}
              cy={p.meanXy[1] * m}
              r={on ? 11 : 8}
              fill={TEAM_COLOURS[p.team % 2]}
              fillOpacity={selected === undefined || on ? 0.95 : 0.45}
              stroke={on ? "#ffffff" : p.role === "keeper" ? "#ffffff" : "#151517"}
              strokeWidth={on ? 3 : p.role === "keeper" ? 2.5 : 1}
              strokeDasharray={p.role === "keeper" && !on ? "3 2" : undefined}
            >
              <title>{`${p.name?.fullName ?? `Player ${p.track}`}, ${teamName(p.team)}${p.role === "keeper" ? ", goalkeeper" : ""}`}</title>
            </circle>
            <text
              x={p.meanXy[0] * m}
              y={p.meanXy[1] * m + 3.5}
              textAnchor="middle"
              fontSize={9}
              fill="#151517"
              pointerEvents="none"
            >
              {p.track}
            </text>
          </g>
        );
      })}
    </svg>
    </div>
  );
}

export function PitchLines({ W, H, m, colour = "#3a3a40" }: { W: number; H: number; m: number; colour?: string }) {
  const line = { stroke: colour, strokeWidth: 2, fill: "none" };
  const boxTop = (H - 40.32 * m) / 2;
  return (
    <g>
      <rect x={1} y={1} width={W - 2} height={H - 2} {...line} />
      <line x1={W / 2} y1={0} x2={W / 2} y2={H} {...line} />
      <circle cx={W / 2} cy={H / 2} r={9.15 * m} {...line} />
      <rect x={1} y={boxTop} width={16.5 * m} height={40.32 * m} {...line} />
      <rect x={W - 1 - 16.5 * m} y={boxTop} width={16.5 * m} height={40.32 * m} {...line} />
    </g>
  );
}
