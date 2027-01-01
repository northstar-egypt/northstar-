/**
 * Which youth academies have a match of this season measured on video, and where nobody does
 * (decision 0014, point 4). Until one has, it is a single line: a list of every governorate as a gap
 * would say nothing more. A governorate with no academy on record is not listed here: that gap
 * is the coverage map's, and an academy has to be tracked before it can be filmed. Clubs abroad are
 * left out: they are not ours to film.
 */

import { shortDate } from "@/lib/format";
import type { CoverageRow } from "@/lib/types";

const SHOWN = 8;

export function FilmedAcademies({ academies, regionName }: { academies: CoverageRow[]; regionName: Record<string, string> }) {
  const youth = academies.filter((a) => a.youthPlayers > 0 && a.organization.country === "EG");
  const filmed = youth
    .filter((a) => a.matchVideos > 0)
    .sort((a, b) => (b.lastFilmedOn ?? "").localeCompare(a.lastFilmedOn ?? "") || a.organization.name.localeCompare(b.organization.name));

  if (filmed.length === 0) {
    return (
      <p className="text-sm text-slate-400">
        None of the {youth.length} Egyptian academies with young players has a measured match video from this season yet.
      </p>
    );
  }

  const places = new Map<string, { academies: number; filmed: number; players: number }>();
  for (const a of youth) {
    const code = a.organization.region ?? "";
    const place = places.get(code) ?? { academies: 0, filmed: 0, players: 0 };
    place.academies += 1;
    place.filmed += a.matchVideos > 0 ? 1 : 0;
    place.players += a.youthPlayers;
    places.set(code, place);
  }
  const known = [...places].filter(([code]) => code in regionName);
  const unplaced = [...places].filter(([code]) => !(code in regionName)).reduce((sum, [, p]) => sum + p.academies, 0);
  const dark = known.filter(([, p]) => p.filmed === 0).sort(([, a], [, b]) => b.players - a.players);
  const most = Math.max(1, ...dark.map(([, p]) => p.players));

  return (
    <>
      <p className="mb-6 text-sm text-slate-300">
        <span className="font-semibold text-white">{filmed.length} of {youth.length}</span> Egyptian academies with young
        players have a measured match video from this season, in {known.length - dark.length} of the {known.length} governorates
        they are in.{unplaced ? ` ${unplaced} of them ${unplaced === 1 ? "has" : "have"} no governorate on record.` : ""}
      </p>
      <div className="grid items-start gap-8 md:grid-cols-2">
        <div>
          <h3 className="mb-3 text-slate-300">Filmed</h3>
          <ul className="flex flex-col gap-3 text-sm">
            {filmed.slice(0, SHOWN).map((a) => (
              <li key={a.organization.id}>
                <span className="font-semibold text-slate-100"><bdi>{a.organization.name}</bdi></span>
                <span className="block text-slate-400">
                  {a.matchVideos} {a.matchVideos === 1 ? "video" : "videos"}
                  {a.lastFilmedOn ? `, last match ${shortDate(a.lastFilmedOn)}` : ""}, {a.playersNamedOnVideo} of{" "}
                  {a.playerCount} players named
                </span>
              </li>
            ))}
          </ul>
          {filmed.length > SHOWN ? (
            <p className="mt-3 text-xs text-slate-500">And {filmed.length - SHOWN} more, in the table below.</p>
          ) : null}
        </div>
        {dark.length > 0 ? (
          <div>
            <h3 className="mb-3 text-slate-300">Young players, nobody filmed</h3>
            <ul className="flex flex-col gap-2.5">
              {dark.slice(0, SHOWN).map(([code, p]) => (
                <li key={code} className="grid grid-cols-[6.5rem_1fr_auto] items-center gap-3 text-sm">
                  <span className="truncate text-slate-200">{regionName[code]}</span>
                  <span className="h-2.5 w-full bg-slate-800">
                    <span className="block h-full bg-slate-500" style={{ width: `${(p.players / most) * 100}%` }} />
                  </span>
                  <span className="w-36 text-right tabular-nums text-slate-400">
                    <span className="font-semibold text-white">{p.players}</span> at {p.academies}{" "}
                    {p.academies === 1 ? "academy" : "academies"}
                  </span>
                </li>
              ))}
            </ul>
            {dark.length > SHOWN ? (
              <p className="mt-3 text-xs text-slate-500">And {dark.length - SHOWN} more {dark.length - SHOWN === 1 ? "governorate" : "governorates"}.</p>
            ) : null}
          </div>
        ) : null}
      </div>
      <p className="mt-4 text-xs text-slate-500">
        Counts each academy&apos;s own measured videos of matches played since August. Outside footage and videos kept only for clips are left out.
      </p>
    </>
  );
}
