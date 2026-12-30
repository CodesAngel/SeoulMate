import { catalogRest, posterUrl } from "@/lib/catalog-server";
import type { ConnectGraph } from "@/lib/connect";
import { IS_MOCK_MODE } from "@/lib/data-mode";
import { dramaHref, dramaPath } from "@/lib/drama";
import { MOCK_DRAMAS } from "@/lib/mock-data";
import { canonicalPersonName } from "@/lib/people";

// Built once and served as a file: the whole game runs in the browser.
export const dynamic = "force-static";
export const revalidate = 604800; // a week, same as the catalog fetch cache

/** Dramas that enough people know. */
const MIN_WATCHERS = 5000;
/** The first names of the cast: real roles, not guest appearances. */
const CAST = 6;

type Row = {
  title: string;
  aired: string | null;
  poster_thumbnail_key: string | null;
  genres: unknown[];
  keywords: unknown[];
  drama_credits: { billing_order: number | null; people: { name: string } | null }[];
};

async function loadDramas() {
  if (IS_MOCK_MODE) {
    return MOCK_DRAMAS.map((drama) => ({
      title: drama.Title,
      href: dramaHref(drama),
      poster: drama.poster_thumbnail_url ?? null,
      names: (drama.Cast ?? "").split(",").map((name) => name.trim()).filter(Boolean),
    }));
  }
  const rows = await catalogRest<Row>(
    // Only the genre and tags that mark adult titles, which are left out below.
    "dramas?select=title,aired,poster_thumbnail_key,genres(name),keywords(name),drama_credits(billing_order,people(name))" +
      `&genres.name=eq.Mature&keywords.name=ilike.*nudity*&watchers=gte.${MIN_WATCHERS}` +
      `&drama_credits.role=eq.actor&drama_credits.billing_order=lt.${CAST}&order=watchers.desc,id`,
  );
  return rows
    .filter((row) => !row.genres.length && !row.keywords.length)
    .map((row) => ({
      title: row.title,
      href: dramaPath(row.title, row.aired),
      poster: posterUrl(row.poster_thumbnail_key) ?? null,
      names: [...row.drama_credits]
        .sort((a, b) => (a.billing_order ?? CAST) - (b.billing_order ?? CAST))
        .flatMap((credit) => (credit.people ? [canonicalPersonName(credit.people.name)] : [])),
    }));
}

export async function GET() {
  const people = new Map<string, number>();
  const number = (name: string) => {
    if (!people.has(name)) people.set(name, people.size);
    return people.get(name)!;
  };
  const dramas = (await loadDramas()).map(({ names, ...drama }) => ({ ...drama, cast: [...new Set(names)].map(number) }));
  return Response.json({ people: [...people.keys()], dramas } satisfies ConnectGraph);
}
