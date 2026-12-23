"use client";

import Link from "next/link";

/**
 * Login. See docs/wireframes/01-login.html.
 *
 * The form signs in through `POST /auth/login`. On success the API sets an HttpOnly session
 * cookie and this page routes by role. A wrong email and a wrong password get the same
 * message from the API, and this page shows it as-is, so the form cannot be used to discover
 * which accounts exist.
 *
 * In development the page also offers one demo account per role. Those buttons sign in through
 * the same endpoint with the published demo password; they only save typing. Outside
 * development the API does not list demo accounts and the section does not render.
 *
 * Deliberately absent: a "stay signed in" control. Sessions last a fixed 8 hours and end
 * sooner if the account is deactivated. A longer-lived "remember me" session would need a
 * revocable server-side session store first (see docs/threat-model.md).
 */

import { useRouter } from "next/navigation";
import { useState } from "react";
import { homeFor, useAuth } from "@/lib/auth";
import { Ripple, Shirt, StarCeiling, Wordmark } from "@/components/brand";
import { Button, Label, inputClass } from "@/components/ui";
import { ROLE_IDENTITY } from "@/lib/roles";
import type { UserRole } from "@/lib/types";
import { LayoutDirection } from "@/components/layout-direction";

const DEMO: { role: UserRole; label: string; blurb: string }[] = [
  { role: "coach", label: "Coach", blurb: "Logs matches and builds up their squad" },
  { role: "scout", label: "Scout", blurb: "Finds talent, watches it and decides" },
  { role: "federation", label: "Federation", blurb: "Sees talent across the whole country" },
  { role: "player", label: "Player", blurb: "Follows their own progress" },
];

export default function LoginPage() {
  const { signIn, signInAs, demoAccounts, error: apiError } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function finish(attempt: Promise<{ role: UserRole; linkedPlayerId?: string | null }>) {
    setBusy(true);
    setError(null);
    try {
      const session = await attempt;
      router.push(homeFor(session.role));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in.");
      setBusy(false);
    }
  }

  function submit(e: React.FormEvent) {
    e.preventDefault();
    void finish(signIn(email, password));
  }

  const demos = DEMO.filter((d) => demoAccounts[d.role]);
  const demoPassword = Object.values(demoAccounts)[0]?.demoPassword;

  return (
    <main className="grid min-h-screen lg:grid-cols-[minmax(0,1fr)_minmax(0,38rem)]">
      <section className="kit kit-home hidden flex-col justify-between p-12 lg:flex">
        <StarCeiling className="absolute inset-0 -z-10 h-full w-full text-black opacity-[.13]" />
        <Link href="/" aria-label="NorthStar home"><Wordmark size={36} className="[&_svg]:text-white" /></Link>
        <div>
          <p className="display text-[clamp(4rem,8vw,8rem)] leading-[.84]">Every player deserves to be seen</p>
          <p lang="ar" dir="rtl" className="mt-6 font-display text-5xl font-black text-[color:#f6dc97] ltr:text-left">الموهبة مش صدفة</p>
        </div>
        <Ripple className="absolute inset-x-0 bottom-0 text-[color:var(--kit-hem)]" />
      </section>
      <div className="flex flex-col justify-center px-5 py-8 sm:px-12">
        <div className="mb-10 flex items-center justify-between">
          <Link href="/" aria-label="NorthStar home" className="lg:invisible"><Wordmark /></Link>
          <LayoutDirection />
        </div>
        <h1 className="mb-6 text-6xl">Sign in</h1>

          <form onSubmit={submit} className="flex flex-col gap-3.5">
            <div className="flex flex-col gap-1">
              <Label>Email</Label>
              <input
                type="email"
                aria-label="Email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@club.eg"
                autoComplete="username"
                required
                className={inputClass}
              />
            </div>

            <div className="flex flex-col gap-1">
              <Label>Password</Label>
              <input
                type="password"
                aria-label="Password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                required
                className={inputClass}
              />
            </div>

            <Button type="submit" variant="primary" disabled={busy}>
              {busy ? "Signing in" : "Sign in"}
            </Button>

            {/* One error slot, reserved in the layout so the form does not jump. */}
            <div className="min-h-[2.5rem]" aria-live="polite">
              {error || apiError ? (
                <p className="bg-amber-950 px-3 py-2 text-sm text-amber-300">
                  {error ?? apiError}
                </p>
              ) : null}
            </div>
          </form>

        {demos.length ? (
          <section className="mt-2 border-t-2 border-white pt-4">
            <h2>Pick a shirt</h2>
            <p className="mb-4 mt-1 text-sm text-slate-400">
              Demo accounts, development only. Each one signs in for real with the demo password
              {demoPassword ? <> <span className="font-semibold text-slate-200">{demoPassword}</span></> : null}.
            </p>
            <ul className="grid grid-cols-2 gap-x-3 gap-y-2">
              {demos.map((d) => {
                const account = demoAccounts[d.role];
                return (
                  <li key={d.role}>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void finish(signInAs(d.role))}
                      title={account.email}
                      className="group flex h-full w-full items-start gap-3 bg-slate-900 p-3 text-start transition-colors hover:bg-slate-800 disabled:opacity-60"
                    >
                      <Shirt size={52} kit={ROLE_IDENTITY[d.role].kit} big="" className="transition-transform group-hover:-rotate-6" />
                      <span className="min-w-0">
                        <span className="display block text-xl text-white sm:text-2xl">{d.label}</span>
                        <span className="block text-sm leading-snug text-slate-400">{d.blurb}</span>
                        {account.organizationName ? (
                          // Organization names are often Arabic; `dir="auto"` keeps them readable.
                          <span dir="auto" className="mt-0.5 block truncate text-sm text-slate-300">{account.organizationName}</span>
                        ) : null}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        ) : null}

        <p className="mt-5 text-sm text-slate-400">
          Are you a player who wants to be listed?{" "}
          <span className="underline decoration-dotted" title="Not designed yet.">
            Submit your profile
          </span>
        </p>
      </div>
    </main>
  );
}
