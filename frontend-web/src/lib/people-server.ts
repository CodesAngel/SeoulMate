// Server-only data for people pages: who exists, their dramas and who they
// work with. Read from the public catalog in Supabase, cached for a day.
import { cache } from "react";
import { CARD_COLUMNS, type CardRow, catalogRest, catalogRowToDrama } from "@/lib/catalog-server";
import { IS_MOCK_MODE } from "@/lib/data-mode";
import { canonicalPersonName, personSlug } from "@/lib/people";
import { getSimilarActors } from "@/lib/api";
import { getTmdbMedia, getTmdbPerson, type TmdbCastMember, type TmdbPerson } from "@/lib/tmdb";
import type { Drama } from "@/lib/types";

/** Billing order 0 and 1 (the first two names) count as lead roles. */
const LEAD_BILLING = 1;
/** Co-workers need this many shared dramas to be listed. */
const MIN_SHARED = 2;
const MAX_CO_STARS = 12;
const MAX_CREW = 8;
/** Dramas tried, most watched first, when looking for a TMDB photo. */
const PHOTO_TRIES = 3;
const MAX_SIMILAR = 6;
const WEEK = 604_800;

export type PersonRole = "actor" | "director" | "screenwriter";

export type PersonEntry = {
  slug: string;
  name: string;
  ids: number[];
  credits: number;
};

export type PersonCredit = {
  drama: Drama;
  roles: PersonRole[];
  lead: boolean;
};

export type CoWorker = { name: string; slug: string; shared: number; role: PersonRole };

export type SimilarPerson = { name: string; slug: string; photo: string | null; knownFor: string };

export type PersonPageData = {
  slug: string;
  name: string;
  role: PersonRole;
  credits: PersonCredit[];
  coStars: CoWorker[];
  crew: CoWorker[];
  /** TMDB profile path ("/abc.jpg"), when their face could be matched. */
  photo: string | null;
  tmdbId?: number;
  /** Birthday and birthplace from TMDB, for the same matched person. */
  life: TmdbPerson | null;
  similar: SimilarPerson[];
};

type PersonRow = { id: number; name: string; drama_credits: { count: number }[] };

/** Every person by slug. Spellings of one person share a slug and a page. */
export const getPeopleIndex = cache(async (): Promise<Map<string, PersonEntry>> => {
  const index = new Map<string, PersonEntry>();
  if (IS_MOCK_MODE) return index;
  const rows = await catalogRest<PersonRow>("people?select=id,name,drama_credits(count)&order=id");
  for (const row of rows) {
    if (!/[a-z0-9]/i.test(row.name)) continue;
    const slug = personSlug(row.name);
    const count = row.drama_credits[0]?.count ?? 0;
    const entry = index.get(slug);
    if (!entry) {
      index.set(slug, { slug, name: canonicalPersonName(row.name), ids: [row.id], credits: count });
      continue;
    }
    entry.ids.push(row.id);
    entry.credits += count;
  }
  return index;
});

type CreditRow = {
  role: PersonRole;
  billing_order: number | null;
  dramas: CardRow | null;
};

type CoCreditRow = {
  person_id: number;
  role: PersonRole;
  drama_id: number;
  people: { name: string } | null;
};

function topRole(credits: PersonCredit[]): PersonRole {
  const counts = new Map<PersonRole, number>();
  for (const credit of credits) {
    for (const role of credit.roles) counts.set(role, (counts.get(role) ?? 0) + 1);
  }
  return [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? "actor";
}

function coWorkers(
  rows: CoCreditRow[],
  self: string,
  watchersBySlug: Map<string, number>,
  pick: (role: PersonRole) => boolean,
  max: number,
) {
  const shared = new Map<string, { name: string; role: PersonRole; dramas: Set<number> }>();
  for (const row of rows) {
    if (!row.people || !pick(row.role)) continue;
    const slug = personSlug(row.people.name);
    if (slug === self) continue;
    const entry = shared.get(slug) ?? {
      name: canonicalPersonName(row.people.name),
      role: row.role,
      dramas: new Set<number>(),
    };
    entry.dramas.add(row.drama_id);
    shared.set(slug, entry);
  }
  return [...shared.entries()]
    .filter(([, entry]) => entry.dramas.size >= MIN_SHARED)
    .map(([slug, entry]) => ({ name: entry.name, slug, shared: entry.dramas.size, role: entry.role }))
    .sort(
      (a, b) =>
        b.shared - a.shared ||
        (watchersBySlug.get(b.slug) ?? 0) - (watchersBySlug.get(a.slug) ?? 0) ||
        a.name.localeCompare(b.name),
    )
    .slice(0, max);
}

// TMDB's cast list for one of their best-known dramas, matched by name the
// same way the drama page does, so a namesake can't be picked. Actors only;
// crew are not in TMDB's cast.
async function findOnTmdb(name: string, dramas: Drama[]): Promise<TmdbCastMember | null> {
  let found: TmdbCastMember | null = null;
  for (const drama of dramas) {
    const media = await getTmdbMedia(drama.Title, drama["Release Years"], [name]);
    const member = media.cast?.main.find((item) => item.name === name && item.id);
    if (member?.photo) return member;
    found ??= member ?? null;
  }
  return found;
}

function actedIn(credits: PersonCredit[]) {
  return credits
    .filter((credit) => credit.roles.includes("actor"))
    .sort((a, b) => (b.drama.watchers ?? 0) - (a.drama.watchers ?? 0))
    .slice(0, PHOTO_TRIES)
    .map((credit) => credit.drama);
}

async function loadSimilarActors(name: string) {
  try {
    return await getSimilarActors(name, { next: { revalidate: WEEK } });
  } catch {
    // The API is down or older than the site. This page is cached for a week, but a
    // request with a shorter life makes Next.js build it again after ten minutes.
    return getSimilarActors(name, { next: { revalidate: 600 } }).catch(() => []);
  }
}

/** The most alike actors, of the same gender when TMDB gives both. */
async function similarActors(name: string, gender: number): Promise<SimilarPerson[]> {
  const candidates = await loadSimilarActors(name);
  const similar: SimilarPerson[] = [];
  // A few at a time: each one not in the cache yet is a request to TMDB.
  for (let start = 0; start < candidates.length && similar.length < MAX_SIMILAR; start += MAX_SIMILAR) {
    const group = candidates.slice(start, start + MAX_SIMILAR);
    const members = await Promise.all(
      group.map((actor) => findOnTmdb(actor.name, [actor.known_for]).catch(() => null)),
    );
    group.forEach((actor, index) => {
      const member = members[index];
      if (gender && member?.gender && member.gender !== gender) return;
      similar.push({
        name: actor.name,
        slug: personSlug(actor.name),
        photo: member?.photo ?? null,
        knownFor: actor.known_for.Title,
      });
    });
  }
  return similar.slice(0, MAX_SIMILAR);
}

export const getPersonPage = cache(async (slug: string): Promise<PersonPageData | null> => {
  const person = (await getPeopleIndex()).get(slug);
  if (!person) return null;

  const rows = await catalogRest<CreditRow>(
    `drama_credits?select=role,billing_order,dramas(${CARD_COLUMNS})` +
      `&person_id=in.(${person.ids.join(",")})&order=drama_id`,
  );
  const byDrama = new Map<number, PersonCredit>();
  for (const row of rows) {
    if (!row.dramas) continue;
    const credit = byDrama.get(row.dramas.id) ?? {
      drama: catalogRowToDrama(row.dramas),
      roles: [],
      lead: false,
    };
    if (!credit.roles.includes(row.role)) credit.roles.push(row.role);
    if (row.role === "actor" && row.billing_order !== null && row.billing_order <= LEAD_BILLING) {
      credit.lead = true;
    }
    byDrama.set(row.dramas.id, credit);
  }
  const credits = [...byDrama.values()].sort(
    (a, b) => (b.drama.watchers ?? 0) - (a.drama.watchers ?? 0),
  );
  if (!credits.length) return null;

  const role = topRole(credits);
  const [coRows, member] = await Promise.all([
    catalogRest<CoCreditRow>(
      `drama_credits?select=person_id,role,drama_id,people(name)` +
        `&drama_id=in.(${[...byDrama.keys()].join(",")})&order=drama_id,person_id`,
    ),
    findOnTmdb(person.name, actedIn(credits)).catch(() => null),
  ]);
  const [life, similar] = await Promise.all([
    member?.id ? getTmdbPerson(member.id) : null,
    role === "actor" ? similarActors(person.name, member?.gender ?? 0) : [],
  ]);

  // Ties between co-workers go to the better-known person (more watchers in
  // the dramas shared with this person).
  const dramaWatchers = new Map(credits.map((credit) => [credit.drama.drama_id, credit.drama.watchers ?? 0]));
  const watchersBySlug = new Map<string, number>();
  for (const row of coRows) {
    if (!row.people) continue;
    const key = personSlug(row.people.name);
    watchersBySlug.set(key, (watchersBySlug.get(key) ?? 0) + (dramaWatchers.get(row.drama_id) ?? 0));
  }

  return {
    slug,
    name: person.name,
    role,
    credits,
    coStars: coWorkers(coRows, slug, watchersBySlug, (role) => role === "actor", MAX_CO_STARS),
    crew: coWorkers(coRows, slug, watchersBySlug, (role) => role !== "actor", MAX_CREW),
    photo: member?.photo ?? null,
    tmdbId: member?.id,
    life,
    similar,
  };
});

const MORE_WITH = 5;

/** Other dramas of the first of these actors who has at least two, most watched first. */
export async function getMoreWith(names: string[], drama: Drama): Promise<{ name: string; slug: string; dramas: Drama[] } | null> {
  if (IS_MOCK_MODE) {
    const { MOCK_DRAMAS } = await import("@/lib/mock-data");
    return names[0]
      ? { name: names[0], slug: personSlug(names[0]), dramas: MOCK_DRAMAS.filter((item) => item.Title !== drama.Title).slice(0, 3) }
      : null;
  }
  const people = await getPeopleIndex();
  for (const name of names.slice(0, 2)) {
    const slug = personSlug(name);
    const person = people.get(slug);
    if (!person) continue;
    const rows = await catalogRest<CreditRow>(
      `drama_credits?select=role,billing_order,dramas(${CARD_COLUMNS})&role=eq.actor` +
        `&person_id=in.(${person.ids.join(",")})&order=drama_id`,
    );
    const others = new Map<number, { drama: Drama; lead: boolean }>();
    for (const row of rows) {
      if (row.role !== "actor" || !row.dramas || row.dramas.id === drama.drama_id) continue;
      others.set(row.dramas.id, {
        drama: catalogRowToDrama(row.dramas),
        lead: row.billing_order !== null && row.billing_order <= LEAD_BILLING,
      });
    }
    if (others.size < 2) continue;
    const dramas = [...others.values()]
      .sort((a, b) => Number(b.lead) - Number(a.lead) || (b.drama.watchers ?? 0) - (a.drama.watchers ?? 0))
      .slice(0, MORE_WITH)
      .map((item) => item.drama);
    return { name: person.name, slug, dramas };
  }
  return null;
}

/** People with at least `min` dramas, for the sitemap. */
export async function getListedPeople(min = 3): Promise<PersonEntry[]> {
  return [...(await getPeopleIndex()).values()].filter((person) => person.credits >= min);
}
