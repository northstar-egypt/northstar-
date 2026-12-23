"use client";

/** The pages of the scout's current step (lib/scout-steps.ts), directly under the menu. */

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
    <nav aria-label={`${current.step.label} pages`} className="print-hide bg-slate-900">
      <div className="mx-auto flex max-w-7xl gap-x-6 overflow-x-auto px-4 sm:px-8">
        {current.step.pages.map((p) => {
          const active = p.href === current.page;
          return (
            <Link
              key={p.href}
              href={p.href}
              aria-current={active ? "page" : undefined}
              className={cx(
                "flex min-h-11 shrink-0 items-center whitespace-nowrap border-b-2 text-[0.9375rem] font-medium",
                active ? "border-white text-white" : "border-transparent text-slate-400 hover:text-white",
              )}
            >
              {p.label}
            </Link>
          );
        })}
      </div>
    </nav>
  );
}
