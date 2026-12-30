// Server-only: ready-made lists and what is on TV now, from the public catalog.
import { cache } from "react";
import airDays from "@/data/air-days.json";
import { dayText, isAiring, koreanDay, type Show, type SoonShow } from "@/lib/calendar";
import { CARD_COLUMNS, catalogRest, catalogRowToDrama, type DiscoveryRow, isAdultRow } from "@/lib/catalog-server";
import { IS_MOCK_MODE } from "@/lib/data-mode";
import { airedDates, dramaHref, firstYear, slugify } from "@/lib/drama";
import { MOCK_DRAMAS } from "@/lib/mock-data";
import { getTmdbUpcoming, tmdbIdFor } from "@/lib/tmdb";
import type { Drama } from "@/lib/types";

const COLUMNS = `${CARD_COLUMNS},keywords(name)`;
const LIST_SIZE = 20;
const AIRING_SIZE = 10;
/** Enough people follow it for the row to be worth showing. */
const AIRING_MIN_WATCHERS = 500;
const DAY = 86_400_000;

type Row = { rating: number; episodes: number; genres: Set<string>; tags: Set<string> };
type ReadyList = {
  slug: string;
  title: string;
  note: string;
  color: string;
  size?: number;
  /** Shown above the list. */
  intro: string;
  fits: (row: Row) => boolean;
};

// The most watched dramas that fit, so every list opens with ones people know.
const LISTS: ReadyList[] = [
  {
    slug: "finish-it-this-weekend",
    title: "Finish it this weekend",
    note: "10 episodes or fewer",
    color: "#5A1F3D",
    intro: "Short K-dramas with a rating of 8.2 or more. Start on Friday, finish by Sunday.",
    fits: (row) => row.rating >= 8.2 && row.episodes > 0 && row.episodes <= 10,
  },
  {
    slug: "best-revenge-dramas",
    title: "Best revenge dramas",
    note: "Someone will pay for this",
    color: "#23324A",
    intro: "K-dramas about getting even, with a rating of 8 or more.",
    fits: (row) => row.rating >= 8 && row.tags.has("Revenge"),
  },
  {
    slug: "new-to-k-dramas",
    title: "New to K-dramas? Start here",
    note: "10 easy picks and a short guide",
    color: "#6B4A12",
    size: 10,
    intro:
      "Most K-dramas tell one full story in 12 to 16 episodes of about an hour, so you never wait years for the end. " +
      "Give a drama two or three episodes before you decide: the first one often only introduces everyone. " +
      "Watch with the Korean voices and subtitles if you can. These ten are among the most watched and best rated.",
    fits: (row) => row.rating >= 8.6 && row.episodes >= 10 && row.episodes <= 20,
  },
  {
    slug: "need-a-good-cry",
    title: "Need a good cry",
    note: "Keep tissues close",
    color: "#1F4A4F",
    intro: "Sad and beautiful K-dramas with a rating of 8.4 or more.",
    fits: (row) => row.rating >= 8.4 && (row.genres.has("Melodrama") || row.tags.has("Tearjerker")),
  },
  {
    slug: "warm-and-funny",
    title: "Warm and funny",
    note: "For a tired evening",
    color: "#4A2C63",
    intro: "Kind K-dramas that make you laugh, with a rating of 8.3 or more.",
    fits: (row) => row.rating >= 8.3 && row.genres.has("Comedy") && (row.genres.has("Life") || row.tags.has("Healing")),
  },
];

const popularRows = cache(async (): Promise<DiscoveryRow[]> => {
  const rows = await catalogRest<DiscoveryRow>(
    `dramas?select=${COLUMNS}&rating_value=gte.8&watchers=gte.5000&order=watchers.desc,id`,
  );
  // A later season is not where anyone starts.
  return rows.filter((row) => !isAdultRow(row) && !/\b(?:season|part) [2-9]\b/i.test(row.title));
});

export type ReadyListPage = Omit<ReadyList, "fits" | "size"> & { dramas: Drama[] };

/** Every list with its dramas; empty when the catalog can't be reached. */
export const getReadyLists = cache(async (): Promise<ReadyListPage[]> => {
  const rows = IS_MOCK_MODE ? [] : await popularRows().catch(() => []);
  return LISTS.map(({ fits, size = LIST_SIZE, ...list }) => ({
    ...list,
    dramas: IS_MOCK_MODE
      ? MOCK_DRAMAS.slice(0, size)
      : rows
          .filter((row) =>
            fits({
              rating: row.rating_value ?? 0,
              episodes: row.episodes ?? 0,
              genres: new Set(row.genres.map((genre) => genre.name)),
              tags: new Set(row.keywords.map((keyword) => keyword.name)),
            }),
          )
          .slice(0, size)
          .map(catalogRowToDrama),
  })).filter((list) => list.dramas.length >= 3);
});

export type ListTile = Pick<ReadyListPage, "slug" | "title" | "note" | "color"> & { posters: (string | undefined)[] };

/** What a list's tile needs. Two lists don't open with the same poster if they can avoid it. */
export function listTiles(lists: ReadyListPage[]): ListTile[] {
  const used = new Set<string>();
  return lists.map(({ slug, title, note, color, dramas }) => {
    const fresh = dramas.filter((drama) => !used.has(drama.Title));
    const shown = [...fresh, ...dramas].slice(0, 2);
    shown.forEach((drama) => used.add(drama.Title));
    return { slug, title, note, color, posters: shown.map((drama) => drama.poster_thumbnail_url) };
  });
}

const toShow = (row: DiscoveryRow): Show | null => {
  const { start, end } = airedDates(row.aired);
  // Without an end date or "?", it came out in one day.
  if (!start || isAdultRow(row)) return null;
  return {
    drama: catalogRowToDrama(row),
    start: start / DAY,
    end: end ? end / DAY : row.aired?.includes("?") ? null : start / DAY,
    weekdays: (airDays as Record<string, number[]>)[`${row.title}|${firstYear(row.aired)}`] ?? [],
    episodes: row.episodes ?? 0,
  };
};

/** Dramas from last year on, most followed first. */
const recentShows = cache(async (): Promise<Show[]> => {
  const year = new Date().getUTCFullYear();
  const years = [year - 1, year, year + 1].map((value) => `aired.like.*${value}*`).join(",");
  const rows = await catalogRest<DiscoveryRow>(`dramas?select=${COLUMNS}&or=(${years})&order=watchers.desc,id`);
  return rows.flatMap((row) => toShow(row) ?? []);
});

/** Dramas with episodes coming out now, most followed first. */
export async function getAiringServer(now = Date.now()): Promise<Drama[]> {
  if (IS_MOCK_MODE) return MOCK_DRAMAS.slice(3, 7).map((drama) => ({ ...drama, reason: "Ends 7 January" }));
  const show = (day: number) => dayText(day, { day: "numeric", month: "long" });
  const shows = await recentShows().catch(() => []);
  return shows
    .filter((item) => Number(item.drama.watchers ?? 0) >= AIRING_MIN_WATCHERS && isAiring(item, koreanDay(now)))
    .slice(0, AIRING_SIZE)
    .map(({ drama, start, end }) => ({ ...drama, reason: end ? `Ends ${show(end)}` : `Since ${show(start)}` }));
}

/** This week's dramas, and the ones that start soon: from the catalog, then from TMDB. */
export async function getCalendarServer(now = Date.now()): Promise<{ shows: Show[]; soon: SoonShow[] }> {
  const today = koreanDay(now);
  if (IS_MOCK_MODE) {
    const shows = MOCK_DRAMAS.slice(3, 7).map((drama, index) => ({
      drama, start: today - 14, end: today + 13, weekdays: [index, index + 1], episodes: 8,
    }));
    return { shows, soon: [] };
  }
  const [all, upcoming] = await Promise.all([recentShows().catch(() => []), getTmdbUpcoming(now)]);
  const ours = all.filter((show) => show.start > today).map(({ drama, start }) => ({
    title: drama.Title, day: start, href: dramaHref(drama), poster: drama.poster_thumbnail_url ?? null,
  }));
  const titles = new Set(all.map(({ drama }) => slugify(drama.Title)));
  const ids = new Set(all.map(({ drama }) => tmdbIdFor(drama.Title, drama["Release Years"])));
  const theirs = upcoming.filter((show) => !ids.has(show.id) && !titles.has(slugify(show.title)));
  return {
    // The page is up to a day old, so shows that start within the week go along too.
    shows: all.filter((show) => isAiring(show, today) || (show.start > today && show.start <= today + 7)),
    soon: [
      ...ours,
      ...theirs.map(({ id, title, day, poster }) => ({ title, day, poster, href: `/coming-soon/${slugify(title)}-${id}` })),
    ].sort((a, b) => a.day - b.day),
  };
}

/** Minutes per episode, or null when the catalog doesn't say. */
export async function getEpisodeMinutes(dramaId?: number): Promise<number | null> {
  if (IS_MOCK_MODE) return 70;
  if (!dramaId) return null;
  const [row] = await catalogRest<{ duration: string | null }>(`dramas?select=duration&id=eq.${dramaId}&order=id`).catch(() => []);
  const part = (unit: string) => Number(row?.duration?.match(new RegExp(`(\\d+)\\s*${unit}`))?.[1] ?? 0);
  return part("hr") * 60 + part("min") || null;
}
