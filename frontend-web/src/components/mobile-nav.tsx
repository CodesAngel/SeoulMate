"use client";

import { Bookmark, Compass, House, MessageCircle, UserRound } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/components/auth-provider";

/** The menu bar at the bottom of the screen on phones (hidden on wider screens). */
export function MobileNav() {
  const pathname = usePathname();
  const { user } = useAuth();
  const items = [
    { href: "/", label: "Home", Icon: House, on: pathname === "/" },
    { href: "/discover", label: "Discover", Icon: Compass, on: /^\/(discover|drama|people|lists?|play|compare)\b/.test(pathname) },
    { href: "/watchlist", label: "My list", Icon: Bookmark, on: pathname.startsWith("/watchlist") },
    { href: "/community", label: "Community", Icon: MessageCircle, on: pathname.startsWith("/community") },
    {
      href: user ? "/account" : "/auth/login",
      label: user ? "Account" : "Sign in",
      Icon: UserRound,
      on: /^\/(account|auth|profile|fusion)\b/.test(pathname),
    },
  ];
  return (
    <nav className="mobile-nav" aria-label="Main menu">
      {items.map(({ href, label, Icon, on }) => (
        <Link key={label} href={href} className={on ? "active" : ""} aria-current={on ? "page" : undefined}>
          <Icon size={22} aria-hidden="true" />
          {label}
        </Link>
      ))}
    </nav>
  );
}
