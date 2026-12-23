"use client";

/**
 * Interface primitives, hand written. How they look is in app/globals.css and app/tokens.css.
 *
 * Colour convention, kept deliberately separate so state never fights brand:
 *   red      brand and selection, as a solid block. Never as text
 *   gold     a standout, such as a percentile in the top ten
 *   emerald  good, healthy, current
 *   amber    needs attention
 *   rose     wrong, failed, critical
 */

import { Shirt, kitFor, shirtText, type Kit } from "@/components/brand";
import { cx } from "@/lib/format";
import Link from "next/link";
import { forwardRef } from "react";

/* ------------------------------------------------------------------ layout */

export function Card({
  children,
  className,
  as: Tag = "div",
}: {
  children: React.ReactNode;
  className?: string;
  as?: "div" | "section" | "article";
}) {
  return (
    <Tag
      className={cx(
        "ns-card",
        className,
      )}
    >
      {children}
    </Tag>
  );
}

export function SectionTitle({
  children,
  action,
}: {
  children: React.ReactNode;
  action?: React.ReactNode;
}) {
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
      <h2>{children}</h2>
      {action}
    </div>
  );
}

export function Label({ children }: { children: React.ReactNode }) {
  return (
    <span className="text-sm font-medium text-slate-300">
      {children}
    </span>
  );
}

/* ------------------------------------------------------------------ controls */

/** Spelled out so Tailwind keeps the classes. */
const VARIANT = {
  primary: "ns-button-primary",
  default: "ns-button-default",
  ghost: "ns-button-ghost",
  danger: "ns-button-danger",
} as const;

type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "default" | "ghost" | "danger";
  size?: "sm" | "md";
};

export function Button({
  variant = "default",
  size = "md",
  className,
  ...props
}: ButtonProps) {
  return (
    <button
      {...props}
      className={cx(
        "ns-button",
        VARIANT[variant],
        size === "sm" ? "px-4 text-base" : "px-5 text-lg",
        className,
      )}
    />
  );
}

/** A link that looks like a button. One element, so the keyboard stops on it once. */
export function LinkButton({ href, variant = "default", size = "md", className, children }: {
  href: string; variant?: ButtonProps["variant"]; size?: ButtonProps["size"]; className?: string; children: React.ReactNode;
}) {
  return (
    <Link href={href} className={cx("ns-button", VARIANT[variant], size === "sm" ? "px-4 text-base" : "px-5 text-lg", className)}>
      {children}
    </Link>
  );
}

export function Chip({
  children,
  tone = "default",
  onClick,
  active,
  title,
}: {
  children: React.ReactNode;
  tone?: "default" | "good" | "warn" | "bad" | "brand";
  onClick?: () => void;
  active?: boolean;
  title?: string;
}) {
  const tones = {
    default: "bg-slate-800 text-slate-200",
    good: "bg-emerald-950 text-emerald-300",
    warn: "bg-amber-950 text-amber-300",
    bad: "bg-rose-950 text-rose-300",
    brand: "bg-slate-100 text-slate-950",
  } as const;

  const cls = cx(
    "inline-flex items-center gap-1 whitespace-nowrap text-sm font-medium",
    onClick
      ? cx("min-h-11 border-2 px-3.5 transition-colors", active ? "border-brand-500 bg-brand-500 text-white" : "border-slate-700 text-slate-200 hover:border-white")
      : cx("px-2 py-0.5", tones[tone]),
    onClick && !active && tone === "warn" && "border-amber-300 text-amber-300",
  );

  if (onClick) {
    return (
      <button type="button" onClick={onClick} className={cls} title={title} aria-pressed={active}>
        {children}
      </button>
    );
  }
  return (
    <span className={cls} title={title}>
      {children}
    </span>
  );
}

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <label className="flex flex-col gap-1">
      <Label>{label}</Label>
      {children}
      {hint ? <span className="text-xs text-slate-500">{hint}</span> : null}
    </label>
  );
}

export const inputClass =
  "w-full min-h-11 border-0 border-b-2 border-slate-600 bg-slate-900 px-3 py-2.5 text-base text-slate-100 " +
  "placeholder:text-slate-500 hover:border-slate-400 focus:border-white focus:outline-none";

/** Native input, including its ref for validation and keyboard focus. */
export const Input = forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  function Input({ className, ...props }, ref) {
    return <input {...props} ref={ref} className={cx(inputClass, className)} />;
  },
);

/** Controlled tabs with roving focus, arrow keys, Home and End, including RTL. */
export function Tabs({ label, value, onChange, items }: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  items: { value: string; label: string; panelId: string }[];
}) {
  return <div role="tablist" aria-label={label} className="flex gap-x-7 overflow-x-auto border-b-2 border-slate-700">
    {items.map((item, index) => <button
      key={item.value} id={`${item.panelId}-tab`} type="button" role="tab"
      aria-selected={item.value === value} aria-controls={item.panelId}
      tabIndex={item.value === value ? 0 : -1}
      className={cx("display -mb-0.5 min-h-12 shrink-0 border-b-4 px-0.5 pb-2 pt-3 text-2xl transition-colors", item.value === value ? "border-brand-500 text-white" : "border-transparent text-slate-500 hover:text-white")}
      onClick={() => onChange(item.value)}
      onKeyDown={event => {
        const rtl = getComputedStyle(event.currentTarget).direction === "rtl";
        const forward = rtl ? "ArrowLeft" : "ArrowRight";
        const backward = rtl ? "ArrowRight" : "ArrowLeft";
        let next = index;
        if (event.key === forward) next = (index + 1) % items.length;
        else if (event.key === backward) next = (index + items.length - 1) % items.length;
        else if (event.key === "Home") next = 0;
        else if (event.key === "End") next = items.length - 1;
        else return;
        event.preventDefault();
        onChange(items[next].value);
        document.getElementById(`${items[next].panelId}-tab`)?.focus();
      }}
    >{item.label}</button>)}
  </div>;
}

/* ------------------------------------------------------------------ display */

export function Stat({
  label,
  value,
  tone = "default",
  hint,
}: {
  label: string;
  value: React.ReactNode;
  tone?: "default" | "good" | "warn" | "bad";
  hint?: string;
}) {
  const tones = {
    default: "text-slate-100",
    good: "text-emerald-400",
    warn: "text-amber-400",
    bad: "text-rose-400",
  } as const;
  return (
    <div className="flex min-w-0 flex-col">
      <span className="text-sm font-medium text-slate-300">{label}</span>
      <span className={cx("display mt-1 text-6xl tabular-nums", tones[tone])}>{value}</span>
      {hint ? <span className="mt-1 text-sm text-slate-500">{hint}</span> : null}
    </div>
  );
}

export function Banner({
  tone = "warn",
  title,
  children,
}: {
  tone?: "warn" | "info" | "bad";
  title?: string;
  children: React.ReactNode;
}) {
  const tones = {
    warn: "bg-amber-950 text-amber-300",
    info: "bg-slate-800 text-white",
    bad: "bg-rose-950 text-rose-300",
  } as const;
  return (
    <div role={tone === "bad" ? "alert" : "status"} className={cx("px-5 py-4", tones[tone])}>
      {title ? <div className="display mb-1.5 text-xl">{title}</div> : null}
      <div className="text-slate-200">{children}</div>
    </div>
  );
}

export function Table({ children }: { children: React.ReactNode }) {
  return (
    <div className="ns-table overflow-x-auto" tabIndex={0} role="region" aria-label="Scrollable data table">
      <table className="w-full min-w-[36rem] border-collapse text-[0.9375rem]">{children}</table>
    </div>
  );
}

export function Th({
  children,
  className,
}: {
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <th
      className={cx(
        "text-start text-slate-300",
        className,
      )}
    >
      {children}
    </th>
  );
}

export function Td({
  children,
  className,
}: {
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <td className={cx("border-b border-slate-800 text-slate-200", className)}>
      {children}
    </td>
  );
}

/** A player in a list: their shirt, with a short position or their initials where the number goes. */
export function Avatar({ size = 44, name, position, tier, kit }: {
  size?: number; name?: string | null; position?: string | null; tier?: string | null; kit?: Kit;
}) {
  return <Shirt size={size} kit={kit ?? kitFor(tier)} big={shirtText(position, name)} />;
}

export function Skeleton({ className }: { className?: string }) {
  return <div role="status" aria-label="Loading" className={cx("animate-pulse bg-slate-900", className)}><span className="sr-only">Loading</span></div>;
}

export function Empty({ children }: { children: React.ReactNode }) {
  return (
    <div role="status" className="ns-state">
      {children}
    </div>
  );
}

/** A failed read has a clear explanation and an explicit retry, rather than a permanent skeleton. */
export function ErrorState({ title, children, onRetry }: { title: string; children: React.ReactNode; onRetry: () => void }) {
  return <Card className="mx-auto w-full max-w-xl space-y-5"><h1>{title}</h1><Banner tone="bad">{children}</Banner><Button variant="primary" onClick={onRetry}>Try again</Button></Card>;
}

/**
 * Marks a value the API does not really produce yet. Used sparingly, on the numbers a reviewer
 * would otherwise take at face value.
 */
export function Stub({ children }: { children: React.ReactNode }) {
  return (
    <span
      className="border-b border-dotted border-slate-600"
      title="Synthetic value. This endpoint is not built yet, see lib/api.ts."
    >
      {children}
    </span>
  );
}
