import Link from "next/link";
import { Wordmark } from "@/components/brand";
import { LayoutDirection } from "@/components/layout-direction";

/** The top of every page a visitor sees without an account. */
export function PublicHeader({ onRed = false }: { onRed?: boolean }) {
  return (
    <header className="flex items-center justify-between gap-4">
      <Link href="/" aria-label="NorthStar home"><Wordmark size={32} className={onRed ? "[&_svg]:text-white" : undefined} /></Link>
      <div className="flex items-center gap-5">
        <LayoutDirection />
        <Link href="/login" className="ns-button ns-button-default px-5 text-lg">Sign in</Link>
      </div>
    </header>
  );
}
