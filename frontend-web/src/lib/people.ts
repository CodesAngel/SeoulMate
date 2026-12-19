// URLs for people pages (/people/park-bo-young). Safe to use in the browser.
import aliases from "@/data/person-aliases.json";
import { slugify } from "@/lib/drama";

// Second spellings of one person ("Park Seo Jun" -> "Park Seo Joon"), made by
// scripts/export_person_aliases.py from the search's ACTOR_ALIASES.
const ALIASES: Record<string, string> = aliases;

/** The name a person's page is filed under. */
export function canonicalPersonName(name: string) {
  const clean = name.split(/\s+/).filter(Boolean).join(" ");
  return ALIASES[clean] ?? clean;
}

/** Every catalog spelling for this person, the page name first. */
export function personSpellings(name: string) {
  const page = canonicalPersonName(name);
  return [page, ...Object.keys(ALIASES).filter((spelling) => ALIASES[spelling] === page)];
}

export function personSlug(name: string) {
  return slugify(canonicalPersonName(name));
}

/** For a second spelling's URL (/people/park-seo-jun), the page it moved to. */
export function aliasRedirect(slug: string) {
  const spelling = Object.keys(ALIASES).find((name) => slugify(name) === slug);
  return spelling ? personPath(spelling) : undefined;
}

export function personPath(name: string) {
  return `/people/${personSlug(name)}`;
}
