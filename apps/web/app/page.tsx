"use client";

/**
 * The front door. A signed-in user goes straight to their role's home (`homeFor` in lib/auth.tsx);
 * everyone else sees what NorthStar is before being asked for a password.
 *
 * It claims only what the product does and links to where each claim can be checked: the map's
 * numbers are the graded simulation's own, and every screen behind the sign-in is the real one.
 */

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { homeFor, useAuth } from "@/lib/auth";
import { Ripple, Shirt, StarCeiling, type Kit } from "@/components/brand";
import { FoundMap } from "@/components/found-map";
import { PublicHeader } from "@/components/public-header";
import { LinkButton, Skeleton } from "@/components/ui";

const STEPS = [
  { word: "Find", body: "Search every academy in Arabic or English, or start from the position a team is short of." },
  { word: "Watch", body: "Go to the match, or open the video. Everyone's reports land in one file for the player." },
  { word: "Check", body: "Their numbers against players of the same age and position, and any question about the record settled." },
  { word: "Decide", body: "Sign, keep watching or pass, with the reasons kept for whoever asks next year." },
];

const ROLES: { name: string; kit: Kit; body: string }[] = [
  { name: "Coach", kit: "home", body: "Logs matches and test days from a phone, and sees what each player is best at." },
  { name: "Scout", kit: "away", body: "Works the four steps, with one shared file per player across the organisation." },
  { name: "Federation", kit: "third", body: "Sees all 27 governorates, and settles duplicates and suspicious records." },
  { name: "Player", kit: "home", body: "Reads their own record in plain words, and sees exactly who else can." },
];

export default function Home() {
  const { user, ready } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (ready && user) router.replace(homeFor(user.role));
  }, [ready, user, router]);

  if (!ready || user) {
    return <main className="flex min-h-screen items-center justify-center p-6"><Skeleton className="h-24 w-full max-w-md" /></main>;
  }

  return (
    <main className="app-shell">
      <section className="kit kit-home">
        <div className="mx-auto max-w-7xl px-4 pt-5 sm:px-8">
          <PublicHeader onRed />
          <div className="grid items-center gap-x-6 gap-y-8 pb-10 pt-10 lg:grid-cols-[minmax(0,6fr)_minmax(0,7fr)] lg:pb-6 lg:pt-6">
            <div>
              <h1 className="text-[clamp(3.5rem,8.6vw,7.25rem)] leading-[.86]">
                <span className="rise block">Talent is no accident</span>
              </h1>
              <p lang="ar" dir="rtl" className="rise mt-5 text-start font-display text-4xl font-black text-[color:#f6dc97] ltr:text-right sm:text-5xl ltr:lg:text-left" style={{ animationDelay: "120ms" }}>
                الموهبة مش صدفة
              </p>
              <p className="mt-6 max-w-md text-xl leading-snug">
                In Egypt, talent gets found by chance. NorthStar finds it by system: one record for every player, kept
                over years, from Aswan to Alexandria.
              </p>
              <div className="mt-8 flex flex-wrap gap-x-4 gap-y-3 ps-1">
                <LinkButton href="/map" variant="primary">See where the next pros are</LinkButton>
                <LinkButton href="/next-pro">Meet a boy who plays like a pro</LinkButton>
              </div>
            </div>
            <FoundMap />
          </div>
        </div>
        <Ripple className="text-[color:var(--kit-hem)]" />
      </section>

      <section className="mx-auto max-w-7xl px-4 py-20 sm:px-8 sm:py-28">
        <h2 className="sr-only">How a scout works</h2>
        <ol>
          {STEPS.map((s) => (
            <li key={s.word} className="group grid items-baseline gap-x-10 gap-y-2 border-t border-slate-700 py-5 last:border-b md:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
              <span className="display text-[clamp(4.5rem,13vw,10rem)] leading-[.8] text-white transition-[color,transform] duration-300 group-hover:translate-x-3 group-hover:text-brand-500">{s.word}</span>
              <span className="text-lg leading-snug text-slate-300">{s.body}</span>
            </li>
          ))}
        </ol>
      </section>

      <section className="relative isolate overflow-hidden bg-slate-900">
        <StarCeiling className="absolute inset-0 -z-10 h-full w-full text-[#f0c75e] opacity-[.09]" />
        <div className="mx-auto max-w-7xl px-4 py-20 sm:px-8">
          <h2 className="text-5xl sm:text-7xl">One team, four shirts</h2>
          <ul className="mt-12 grid grid-cols-2 gap-x-6 gap-y-12 lg:grid-cols-4">
            {ROLES.map((r) => (
              <li key={r.name}>
                <Shirt size={220} kit={r.kit} big="" small={r.name.toUpperCase()} className="-ms-3 h-auto w-full max-w-[13.75rem] transition-transform duration-300 hover:-rotate-3" />
                <h3 className="mt-4 text-3xl">{r.name}</h3>
                <p className="mt-1.5 leading-snug text-slate-300">{r.body}</p>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section className="kit kit-away">
        <div className="mx-auto grid max-w-7xl gap-x-16 gap-y-14 px-4 py-20 sm:px-8 md:grid-cols-[minmax(0,7fr)_minmax(0,4fr)]">
          <div>
            <h2 className="text-6xl sm:text-8xl">Every player gets a fair look</h2>
            <p className="mt-6 max-w-xl text-xl leading-snug">
              Big club or small town, every player is measured against others of the same age and position. You see the
              evidence behind every name, so when you back a player, you can show why.
            </p>
          </div>
          <div className="self-end">
            <h2 className="text-4xl">Football and table tennis</h2>
            <p className="mt-3 text-lg leading-snug">
              Two sports on one platform, with room for the next. Every athlete gets the same fair record, whatever they play.
            </p>
          </div>
        </div>
        <Ripple className="text-[color:var(--kit-hem)]" />
      </section>

      <footer className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-x-10 gap-y-4 px-4 py-10 text-slate-400 sm:px-8">
        <p className="max-w-xl">
          A graduation project. Youth players and clubs marked (demo) are made up. Egyptian league: Wikipedia (CC BY-SA) and TheSportsDB. Other leagues: FootyStats and StatsBomb test sources.
        </p>
        <Link href="/story" className="text-brand-300">The ones worth waiting for</Link>
      </footer>
    </main>
  );
}
