// Server-only: extra posters, the trailer and cast photos for a drama from TMDB
// (The Movie Database).
// tmdb-ids.json maps "Title|year" to a TMDB show id (scripts/match_tmdb.py).
// Images load straight from TMDB's image servers and trailers from YouTube;
// we never store them. The TMDB answer is cached for a week
// (TMDB terms: no caching past 6 months).
import tmdbIds from "@/data/tmdb-ids.json";
import { IS_MOCK_MODE } from "@/lib/data-mode";
import { firstYear } from "@/lib/drama";

const WEEK = 604_800;
const MAX_POSTERS = 12;

export type TmdbPoster = { path: string; lang: string | null };
export type TmdbGallery = { tmdbId: number; posters: TmdbPoster[] };
export type TmdbTrailer = { youtubeKey: string; name: string };
// One cast member as shown on the page. photo/character are null when TMDB has none.
export type TmdbCastMember = {
  name: string;
  character: string | null;
  photo: string | null;
  /** TMDB person id and gender (0 = not given), when the name was matched. */
  id?: number;
  gender?: number;
};
export type TmdbPerson = { birthday: string | null; deathday: string | null; birthplace: string | null };
// main: SeoulMate's own cast list (order and spelling kept) with TMDB photos added.
// more: the first of the rest of TMDB's cast (the catalog doesn't hold them);
// moreTotal counts all of them, for the button and the link to TMDB.
export type TmdbCast = {
  tmdbId: number;
  main: TmdbCastMember[];
  more: TmdbCastMember[];
  moreTotal: number;
};
type WatchKind = "stream" | "free" | "ads" | "rent" | "buy";
/** Country code ("PK") -> the services that have the drama there. */
export type TmdbWatch = Record<string, { link: string | null; services: { name: string; kinds: WatchKind[] }[] }>;
export type TmdbMedia = {
  watch: TmdbWatch | null;
  gallery: TmdbGallery | null;
  trailer: TmdbTrailer | null;
  cast: TmdbCast | null;
};

type TmdbImage = {
  file_path: string;
  iso_639_1: string | null;
  aspect_ratio: number;
  vote_average: number;
  vote_count: number;
};

type TmdbVideo = {
  key: string;
  name: string;
  site: string;
  type: string;
  official: boolean;
  iso_639_1: string | null;
  published_at: string;
};

type TmdbCredit = {
  id: number;
  name: string;
  original_name?: string;
  gender?: number;
  profile_path: string | null;
  roles?: { character: string; episode_count: number }[];
};

const NONE: TmdbMedia = { watch: null, gallery: null, trailer: null, cast: null };
const MAX_MORE_CAST = 30;

export function tmdbIdFor(title: string, aired?: string | null): number | undefined {
  return (tmdbIds as Record<string, number>)[`${title}|${firstYear(aired) ?? ""}`];
}

type TmdbProvider = { provider_name: string; display_priority: number };
type TmdbProviders = { link?: string } & Partial<Record<"flatrate" | "free" | "ads" | "rent" | "buy", TmdbProvider[]>>;
const WATCH_KINDS = [["flatrate", "stream"], ["free", "free"], ["ads", "ads"], ["rent", "rent"], ["buy", "buy"]] as const;
const MAX_SERVICES = 6;

function pickWatch(countries: Record<string, TmdbProviders>): TmdbWatch | null {
  const watch: TmdbWatch = {};
  for (const [country, offers] of Object.entries(countries)) {
    const services = new Map<string, WatchKind[]>();
    for (const [field, kind] of WATCH_KINDS) {
      for (const provider of [...(offers[field] ?? [])].sort((a, b) => a.display_priority - b.display_priority)) {
        services.set(provider.provider_name, [...(services.get(provider.provider_name) ?? []), kind]);
      }
    }
    if (services.size) {
      watch[country] = {
        link: offers.link?.startsWith("https://www.themoviedb.org/") ? offers.link : null,
        services: [...services].slice(0, MAX_SERVICES).map(([name, kinds]) => ({ name, kinds })),
      };
    }
  }
  return Object.keys(watch).length ? watch : null;
}

// Mock mode shows the section with made-up services.
const MOCK_WATCH: TmdbWatch = pickWatch({
  US: { flatrate: [{ provider_name: "Netflix", display_priority: 1 }], ads: [{ provider_name: "Rakuten Viki", display_priority: 2 }] },
  PK: { flatrate: [{ provider_name: "Netflix", display_priority: 1 }] },
})!;

function pickPosters(images: TmdbImage[]): TmdbPoster[] {
  return images
    .filter((p) => p.aspect_ratio > 0.6 && p.aspect_ratio < 0.75) // portrait (2:3) only
    .sort((a, b) => b.vote_average - a.vote_average || b.vote_count - a.vote_count)
    .slice(0, MAX_POSTERS)
    .map((p) => ({ path: p.file_path, lang: p.iso_639_1 }));
}

// Best YouTube trailer: Trailer before Teaser, official first, English
// (usually subtitled) before Korean, then the earliest (the main trailer).
function pickTrailer(videos: TmdbVideo[]): TmdbTrailer | null {
  const typeRank = (v: TmdbVideo) => (v.type === "Trailer" ? 0 : v.type === "Teaser" ? 1 : 9);
  const langRank = (v: TmdbVideo) => (v.iso_639_1 === "en" ? 0 : v.iso_639_1 === "ko" ? 1 : 2);
  const best = videos
    .filter((v) => v.site === "YouTube" && typeRank(v) < 9 && v.key)
    .sort(
      (a, b) =>
        typeRank(a) - typeRank(b) ||
        Number(b.official) - Number(a.official) ||
        langRank(a) - langRank(b) ||
        a.published_at.localeCompare(b.published_at),
    )[0];
  return best ? { youtubeKey: best.key, name: best.name } : null;
}

// ---- Cast pairing -------------------------------------------------------
// Our names come from MyDramaList ("Jeon Seok Ho"), TMDB's often differ in
// romanisation ("Jun Seok-ho"). Both sides are reduced to a rough sound key and
// compared only against TMDB's cast of the same drama, so namesakes in other
// dramas can't be mixed up. Tested on 50 random dramas: 86% of names paired.
const SOUND_RULES: [string, string][] = [
  ["eo", "u"], ["oo", "u"], ["ee", "i"], ["ou", "u"], ["wo", "u"], ["ae", "e"],
  ["k", "g"], ["ch", "j"], ["l", "r"], ["p", "b"], ["t", "d"], ["sh", "s"], ["y", ""],
];
const PAIR_THRESHOLD = 85;

function soundKey(name: string) {
  let key = name.toLowerCase().replace(/[^a-z]/g, "");
  for (const [from, to] of SOUND_RULES) key = key.split(from).join(to);
  return key;
}

function wordKey(name: string) {
  return name.split(/[\s-]+/).filter(Boolean).map(soundKey).sort().join("");
}

// Similarity 0-100 from the longest common subsequence (same as rapidfuzz's ratio).
function ratio(a: string, b: string) {
  if (!a || !b) return 0;
  const row = new Array<number>(b.length + 1).fill(0);
  for (let i = 1; i <= a.length; i++) {
    let prev = 0;
    for (let j = 1; j <= b.length; j++) {
      const keep = row[j];
      row[j] = a[i - 1] === b[j - 1] ? prev + 1 : Math.max(row[j], row[j - 1]);
      prev = keep;
    }
  }
  return (200 * row[b.length]) / (a.length + b.length);
}

function mainRole(credit: TmdbCredit) {
  const roles = [...(credit.roles ?? [])].sort((a, b) => b.episode_count - a.episode_count);
  return roles.find((r) => r.character?.trim())?.character.trim() || null;
}

function toMember(name: string, credit?: TmdbCredit): TmdbCastMember {
  return {
    name,
    character: credit ? mainRole(credit) : null,
    photo: credit?.profile_path ?? null,
    ...(credit ? { id: credit.id, gender: credit.gender ?? 0 } : {}),
  };
}

function pairCast(tmdbId: number, ours: string[], credits: TmdbCredit[]): TmdbCast | null {
  if (!credits.length) return null;
  const used = new Set<number>();
  const main = ours.map((name) => {
    let best: TmdbCredit | undefined;
    let bestScore = 0;
    for (const [index, credit] of credits.entries()) {
      if (used.has(credit.id)) continue;
      const score =
        Math.max(
          ratio(soundKey(name), soundKey(credit.name)),
          ratio(soundKey(name), soundKey(credit.original_name ?? "")),
          ratio(wordKey(name), wordKey(credit.name)) - 3,
        ) + (index < 12 ? 4 : 0); // TMDB lists main cast first
      if (score > bestScore) {
        best = credit;
        bestScore = score;
      }
    }
    if (!best || bestScore < PAIR_THRESHOLD) return toMember(name);
    used.add(best.id);
    return toMember(name, best);
  });
  // No cast in our catalog: show TMDB's first six instead.
  if (!main.length) {
    credits.slice(0, 6).forEach((credit) => used.add(credit.id));
    main.push(...credits.slice(0, 6).map((credit) => toMember(credit.name, credit)));
  }
  const rest = credits.filter((credit) => !used.has(credit.id));
  const more = rest.slice(0, MAX_MORE_CAST).map((credit) => toMember(credit.name, credit));
  return { tmdbId, main, more, moreTotal: rest.length };
}

const DRAMA_GENRE = 18;
const UPCOMING_DAYS = 90;
const UPCOMING_MAX = 12;

/** Korean dramas that start in the next three months, the most looked up ones. */
export async function getTmdbUpcoming(now: number): Promise<{ id: number; title: string; day: number; poster: string }[]> {
  const key = process.env.TMDB_API_KEY;
  if (IS_MOCK_MODE || !key) return [];
  const date = (days: number) => new Date(now + days * 86_400_000).toISOString().slice(0, 10);
  try {
    const url =
      `https://api.themoviedb.org/3/discover/tv?with_origin_country=KR&with_original_language=ko&with_genres=${DRAMA_GENRE}` +
      `&first_air_date.gte=${date(0)}&first_air_date.lte=${date(UPCOMING_DAYS)}&sort_by=popularity.desc&include_adult=false` +
      `&api_key=${encodeURIComponent(key)}`;
    const response = await fetch(url, { next: { revalidate: 86_400 } });
    if (!response.ok) return [];
    const { results = [] } = (await response.json()) as {
      results?: { id: number; name: string; first_air_date: string; poster_path: string | null }[];
    };
    return results
      .flatMap(({ id, name, first_air_date, poster_path }) =>
        poster_path && DATE.test(first_air_date)
          ? [{ id, title: name, day: Date.parse(first_air_date) / 86_400_000, poster: `https://image.tmdb.org/t/p/w342${poster_path}` }]
          : [],
      )
      .slice(0, UPCOMING_MAX);
  } catch {
    return [];
  }
}

const DATE = /^\d{4}-\d{2}-\d{2}$/;

/** Birthday and birthplace of a person matched through a drama's cast. */
export async function getTmdbPerson(id: number): Promise<TmdbPerson | null> {
  const key = process.env.TMDB_API_KEY;
  if (IS_MOCK_MODE || !key) return null;
  try {
    const url = `https://api.themoviedb.org/3/person/${id}?api_key=${encodeURIComponent(key)}`;
    const response = await fetch(url, { next: { revalidate: WEEK } });
    if (!response.ok) return null;
    const data = (await response.json()) as {
      birthday?: string | null;
      deathday?: string | null;
      place_of_birth?: string | null;
    };
    const date = (value?: string | null) => (value && DATE.test(value) ? value : null);
    return {
      birthday: date(data.birthday),
      deathday: date(data.deathday),
      birthplace: data.place_of_birth?.trim() || null,
    };
  } catch {
    return null;
  }
}

export type TmdbShow = {
  title: string;
  koreanTitle: string;
  date: string;
  story: string;
  poster: string | null;
  genres: string[];
  networks: string[];
  trailer: TmdbTrailer | null;
  cast: TmdbCast | null;
};

/** A Korean drama that hasn't reached our catalog yet; null for anything else on TMDB. */
export async function getTmdbShow(id: number): Promise<TmdbShow | null> {
  const key = process.env.TMDB_API_KEY;
  if (IS_MOCK_MODE || !key) return null;
  const response = await fetch(
    `https://api.themoviedb.org/3/tv/${id}?append_to_response=videos,aggregate_credits` +
      `&include_video_language=ko,en,null&api_key=${encodeURIComponent(key)}`,
    { next: { revalidate: 86_400 } },
  );
  if (response.status === 404) return null;
  // Anything else is temporary: an error keeps the last good page instead of caching a 404.
  if (!response.ok) throw new Error(`TMDB answered ${response.status}`);
  const show = (await response.json()) as {
    adult?: boolean;
    name: string;
    original_name: string;
    original_language: string;
    origin_country?: string[];
    first_air_date?: string;
    overview?: string;
    poster_path: string | null;
    genres?: { id: number; name: string }[];
    networks?: { name: string }[];
    videos?: { results?: TmdbVideo[] };
    aggregate_credits?: { cast?: TmdbCredit[] };
  };
  const date = show.first_air_date ?? "";
  const korean = show.original_language === "ko" && show.origin_country?.includes("KR");
  const recent = DATE.test(date) && Date.parse(date) > Date.now() - 365 * 86_400_000;
  if (show.adult || !korean || !recent || !show.genres?.some((genre) => genre.id === DRAMA_GENRE)) return null;
  return {
    title: show.name,
    koreanTitle: show.original_name,
    date,
    story: show.overview?.trim() ?? "",
    poster: show.poster_path && `https://image.tmdb.org/t/p/w500${show.poster_path}`,
    genres: show.genres.map((genre) => genre.name).filter((name) => name !== "Drama"),
    networks: (show.networks ?? []).map((network) => network.name),
    trailer: pickTrailer(show.videos?.results ?? []),
    cast: pairCast(id, [], show.aggregate_credits?.cast ?? []),
  };
}

/** The catalog drama a TMDB show was matched to, as [title, year]. */
export function catalogDramaFor(id: number) {
  const key = Object.entries(tmdbIds as Record<string, number>).find(([, value]) => value === id)?.[0];
  const split = key?.lastIndexOf("|") ?? -1;
  return key ? ([key.slice(0, split), key.slice(split + 1)] as const) : null;
}

export async function getTmdbMedia(
  title: string,
  aired?: string | null,
  castNames: string[] = [],
): Promise<TmdbMedia> {
  const key = process.env.TMDB_API_KEY;
  const tmdbId = tmdbIdFor(title, aired);
  if (IS_MOCK_MODE) return { ...NONE, watch: MOCK_WATCH };
  if (!key || !tmdbId) return NONE;

  try {
    const url =
      `https://api.themoviedb.org/3/tv/${tmdbId}?append_to_response=images,videos,aggregate_credits,watch/providers` +
      `&include_image_language=ko,en,null&include_video_language=ko,en,null` +
      `&api_key=${encodeURIComponent(key)}`;
    const response = await fetch(url, { next: { revalidate: WEEK } });
    if (!response.ok) return NONE;
    const data = (await response.json()) as {
      images?: { posters?: TmdbImage[] };
      videos?: { results?: TmdbVideo[] };
      aggregate_credits?: { cast?: TmdbCredit[] };
      "watch/providers"?: { results?: Record<string, TmdbProviders> };
    };

    const posters = pickPosters(data.images?.posters ?? []);
    return {
      watch: pickWatch(data["watch/providers"]?.results ?? {}),
      // One poster is usually the same one we already show; a gallery needs two.
      gallery: posters.length >= 2 ? { tmdbId, posters } : null,
      trailer: pickTrailer(data.videos?.results ?? []),
      cast: pairCast(tmdbId, castNames, data.aggregate_credits?.cast ?? []),
    };
  } catch {
    return NONE;
  }
}
