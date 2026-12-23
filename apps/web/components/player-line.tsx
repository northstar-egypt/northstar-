import Link from "next/link";
import { Avatar } from "@/components/ui";
import type { PlayerCard } from "@/lib/types";

/** A player on a team sheet: shirt, name linking to their file, and one line of who they are. */
export function PlayerLine({ player }: { player: PlayerCard }) {
  return (
    <div className="flex min-w-0 items-center gap-3.5">
      <Avatar size={48} name={player.fullName} position={player.position} tier={player.tier} />
      <div className="min-w-0">
        <Link href={`/players/${player.playerId}`} className="block truncate text-lg font-semibold leading-tight text-white hover:underline hover:decoration-brand-500 hover:decoration-2 hover:underline-offset-4">
          <bdi>{player.fullName}</bdi>
        </Link>
        <p className="truncate text-sm text-slate-400">
          {[player.position, player.ageLabel, player.club, player.tier ? `${player.tier} tier` : null]
            .filter(Boolean)
            .join(" · ")}
        </p>
      </div>
    </div>
  );
}
