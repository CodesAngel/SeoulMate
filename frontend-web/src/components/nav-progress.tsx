"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

const GIVE_UP_MS = 10_000;

/**
 * A thin line at the top while a clicked link's page is still on its way. Most pages have no
 * loading.tsx on purpose: its grey boxes were sent before the real page and delayed it on phones.
 * shortcut: only link clicks count, not router.push() or the back button; add those if they feel slow.
 */
export function NavProgress() {
  const here = `${usePathname()}?${useSearchParams()}`;
  const [from, setFrom] = useState<string | null>(null);
  // The new page is in: stop, so coming back here doesn't show the line again.
  if (from !== null && from !== here) setFrom(null);

  useEffect(() => {
    function onClick(event: MouseEvent) {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const link = event.target instanceof Element ? event.target.closest("a") : null;
      if (!link || (link.target && link.target !== "_self") || link.hasAttribute("download")) return;
      const url = new URL(link.href, location.href);
      if (url.origin !== location.origin) return;
      if (url.pathname === location.pathname && url.search === location.search) return;
      setFrom(here);
    }
    // Capture: runs before next/link handles the click.
    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, [here]);

  useEffect(() => {
    if (from === null) return;
    const timer = setTimeout(() => setFrom(null), GIVE_UP_MS);
    return () => clearTimeout(timer);
  }, [from]);

  return from === here ? <div className="nav-progress" role="progressbar" aria-label="Loading page" /> : null;
}
