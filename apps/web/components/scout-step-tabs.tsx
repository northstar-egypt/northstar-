"use client";

/** The pages of the scout's current step (lib/scout-steps.ts), above the page itself. */

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { cx } from "@/lib/format";
import { scoutStepFor } from "@/lib/scout-steps";

export function ScoutStepTabs() {
  const { user } = useAuth();
  const current = scoutStepFor(usePathname());
  if (user?.role !== "scout" || !current || current.step.pages.length < 2) return null;

  return (
    <nav aria-label={`${current.step.label} pages`} className="print-hide mb-6 flex gap-1 overflow-x-auto border-b border-slate-800">
      {current.step.pages.map((p) => {
        const active = p.href === current.page;
        return (
          <Link
            key={p.href}
            href={p.href}
            aria-current={active ? "page" : undefined}
            className={cx(
              "flex min-h-11 shrink-0 items-center whitespace-nowrap border-b-2 px-3 text-sm font-medium",
              "focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sky-400",
              active ? "border-amber-400 text-amber-200" : "border-transparent text-slate-400 hover:text-slate-200",
            )}
          >
            {p.label}
          </Link>
        );
      })}
    </nav>
  );
}
