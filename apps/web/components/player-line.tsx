import Link from "next/link";
import { Avatar } from "@/components/ui";
import type { PlayerCard } from "@/lib/types";

/** A player in a list: face, name linking to their file, and one line of who they are. */
export function PlayerLine({ player }: { player: PlayerCard }) {
  return (
    <div className="flex min-w-0 items-center gap-3">
      <Avatar size={40} name={player.fullName} />
      <div className="min-w-0">
        <Link href={`/players/${player.playerId}`} className="block truncate font-semibold text-slate-100 hover:underline">
          <bdi>{player.fullName}</bdi>
        </Link>
        <p className="truncate text-xs text-slate-500">
          {[player.position, player.ageLabel, player.club, player.tier ? `${player.tier} tier` : null]
            .filter(Boolean)
            .join(" · ")}
        </p>
      </div>
    </div>
  );
}
