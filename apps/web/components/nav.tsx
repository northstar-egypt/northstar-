"use client";

/**
 * The top of every signed in screen: the wordmark and account controls, then the role's menu.
 * On a phone the same menu sits at the bottom, under the thumb, with icons.
 */

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ROUTE_ROLES, homeFor, useAuth } from "@/lib/auth";
import { cx } from "@/lib/format";
import { ROLE_IDENTITY } from "@/lib/roles";
import { SCOUT_STEPS, scoutStepFor } from "@/lib/scout-steps";
import type { UserRole } from "@/lib/types";
import { Ripple, Wordmark } from "@/components/brand";
import { Icon } from "@/components/icons";
import { LayoutDirection } from "@/components/layout-direction";

interface MenuLink {
  href: string;
  label: string;
  icon: string;
  /** A scout's steps are numbered, because they happen in that order. */
  step?: number;
}

const LINKS: MenuLink[] = [
  { href: "/me", label: "Home", icon: "home" },
  { href: "/dashboard", label: "Home", icon: "home" },
  { href: "/oversight", label: "Home", icon: "home" },
  { href: "/simulator", label: "Simulator", icon: "simulator" },
  { href: "/club", label: "Clubs", icon: "club" },
  { href: "/search", label: "Search", icon: "find" },
  { href: "/integrity", label: "Integrity", icon: "integrity" },
  { href: "/gaps", label: "Team gaps", icon: "gaps" },
  { href: "/compare", label: "Compare", icon: "compare" },
  { href: "/explore", label: "Explore", icon: "explore" },
  { href: "/insights", label: "Match insights", icon: "insights" },
  { href: "/video", label: "Match video", icon: "video" },
  { href: "/submissions", label: "Players abroad", icon: "abroad" },
  { href: "/ask", label: "Ask", icon: "ask" },
];

const ROLES: UserRole[] = ["coach", "scout", "federation", "player", "admin"];

export function Nav() {
  const { user, demoAccounts, signInAs, signOut } = useAuth();
  const pathname = usePathname();
  const router = useRouter();

  if (!user) return null;

  // A scout's menu is their four steps; the pages inside each are tabs (ScoutStepTabs).
  const scoutHref = user.role === "scout" ? scoutStepFor(pathname)?.step.href : undefined;
  const visible: MenuLink[] =
    user.role === "scout"
      ? [
          { href: "/scout", label: "Home", icon: "home" },
          ...SCOUT_STEPS.map((s, i) => ({ href: s.href, label: s.label, icon: s.label.toLowerCase(), step: i + 1 })),
        ]
      : LINKS.filter((l) => {
          // A coach opens their club from their own home, which knows whether it is in the league.
          if (l.href === "/club" && user.role === "coach") return false;
          const allowed = ROUTE_ROLES[l.href];
          return !allowed || allowed.includes(user.role);
        });

  return (
    <>
      <header className="app-navigation border-b border-slate-800">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-x-3 px-4 py-1.5 sm:px-8">
          <Link href={homeFor(user.role)} className="text-white" aria-label="NorthStar home">
            <Wordmark size={26} />
          </Link>
          <div className="flex items-center gap-x-3 sm:gap-x-5">
            {user.organizationName ? (
              <bdi className="hidden max-w-[16rem] truncate text-sm text-slate-400 md:inline">{user.organizationName}</bdi>
            ) : null}
            <LayoutDirection />
            {/*
              Development only, and only when the API lists demo accounts. Switching signs in
              for real as that role's demo account, so a reviewer can see every role's view.
            */}
            {Object.keys(demoAccounts).length ? (
              <select
                aria-label="Switch demo account, development only"
                value={user.role}
                onChange={async (e) => {
                  const role = e.target.value as UserRole;
                  try {
                    const session = await signInAs(role);
                    router.push(homeFor(session.role));
                  } catch {
                    // The demo account could not sign in. Staying on the current session is the
                    // honest outcome; the select snaps back because `user` did not change.
                  }
                }}
                className="w-[5.75rem] cursor-pointer border-0 bg-slate-900 px-2 text-sm text-slate-200 sm:w-auto"
                title="Development only. Signs in as the demo account for the chosen role."
              >
                {ROLES.filter((r) => demoAccounts[r]).map((r) => (
                  <option key={r} value={r}>
                    {ROLE_IDENTITY[r].title}
                  </option>
                ))}
              </select>
            ) : (
              <span className="text-sm text-slate-300">{ROLE_IDENTITY[user.role].title}</span>
            )}
            <button
              type="button"
              onClick={async () => {
                await signOut();
                router.push("/login");
              }}
              className="min-h-11 whitespace-nowrap text-sm text-slate-400 hover:text-white"
            >
              Sign out
            </button>
          </div>
        </div>
      </header>

      <nav
        aria-label="Main"
        className="app-navigation fixed inset-x-0 bottom-0 z-30 bg-slate-950 lg:sticky lg:bottom-auto lg:top-0"
      >
        <Ripple className="text-brand-500 lg:hidden" />
        <ul className="mx-auto flex max-w-7xl overflow-x-auto bg-slate-950 lg:gap-x-1 lg:px-6">
          {visible.map((l) => {
            const active = scoutHref ? l.href === scoutHref : pathname === l.href || pathname.startsWith(`${l.href}/`);
            return (
              <li key={l.href} className="min-w-[4.75rem] flex-1 lg:min-w-0 lg:flex-none">
                <Link
                  href={l.href}
                  aria-current={active ? (pathname === l.href ? "page" : "true") : undefined}
                  className={cx(
                    "group relative isolate flex h-16 flex-col items-center justify-center gap-1 whitespace-nowrap px-2 font-display text-sm font-semibold uppercase transition-colors lg:h-12 lg:flex-row lg:gap-1.5 lg:px-3.5 lg:text-lg lg:font-bold lg:italic",
                    active ? "text-white" : "text-slate-400 hover:text-white",
                  )}
                >
                  <span
                    aria-hidden="true"
                    className={cx("absolute inset-0 -z-10 lg:-skew-x-[11deg]", active ? "bg-brand-500" : "lg:group-hover:bg-slate-800")}
                  />
                  <span className="lg:hidden"><Icon name={l.icon} /></span>
                  {l.step ? <span aria-hidden="true" className="hidden opacity-60 lg:inline">{l.step}</span> : null}
                  {l.label}
                </Link>
              </li>
            );
          })}
        </ul>
        <div className="hidden h-[3px] bg-brand-500 lg:block" aria-hidden="true" />
      </nav>
    </>
  );
}
