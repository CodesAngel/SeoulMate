"use client";

import { usePathname } from "next/navigation";
import { ViewTransition } from "react";

/**
 * A short fade when moving to another page. Keyed by the path, so new filters on the same page
 * (?q=...) don't fade. Timing is in page-transition.css; browsers without support just switch.
 */
export function PageTransition({ children }: { children: React.ReactNode }) {
  return (
    <ViewTransition key={usePathname()} enter="page" exit="page" default="none">
      {children}
    </ViewTransition>
  );
}
