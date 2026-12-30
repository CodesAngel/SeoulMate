import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { notFound, permanentRedirect } from "next/navigation";
import { JsonLd } from "@/components/json-ld";
import { PersonDramas } from "@/components/person-dramas";
import { PersonLife } from "@/components/person-life";
import { PosterImage } from "@/components/poster-image";
import { dramaHref } from "@/lib/drama";
import { aliasRedirect, personPath } from "@/lib/people";
import { type CoWorker, getPersonPage, type PersonPageData, type PersonRole, type SimilarPerson } from "@/lib/people-server";
import { absoluteUrl, DEFAULT_OG_IMAGE, metaDescription } from "@/lib/site";

type Props = { params: Promise<{ slug: string }> };

// Rendered on the first visit, then served from cache for a week (like drama pages).
export const revalidate = 604800; // a week, same as the catalog fetch cache
export async function generateStaticParams() {
  return [];
}

const ROLE_LABEL: Record<PersonRole, string> = {
  actor: "Actor",
  director: "Director",
  screenwriter: "Screenwriter",
};
const TMDB_PHOTO = "https://image.tmdb.org/t/p/w300";
const TMDB_FACE = "https://image.tmdb.org/t/p/w185";

async function load(slug: string) {
  const page = await getPersonPage(slug).catch(() => null);
  if (page) return page;
  const moved = aliasRedirect(slug);
  if (moved) permanentRedirect(moved);
  notFound();
}

function knownFor(page: PersonPageData) {
  return page.credits.slice(0, 3).map((credit) => credit.drama);
}

function joinTitles(titles: string[]) {
  if (titles.length < 2) return titles.join("");
  return `${titles.slice(0, -1).join(", ")} and ${titles.at(-1)}`;
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const page = await load(slug);
  const count = page.credits.length;
  const noun = count === 1 ? "drama" : "dramas";
  const title = `${page.name} ${noun} (${count})`;
  const titles = joinTitles(knownFor(page).map((drama) => drama.Title));
  const description = metaDescription(
    `${count === 1 ? "The K-drama" : `All ${count} K-dramas`} with ${page.name}${count > 3 ? ", including" : ":"} ${titles}. ` +
      `Roles, ratings and frequent co-stars.`,
  );
  const path = personPath(page.name);
  const image = page.photo ? `${TMDB_PHOTO}${page.photo}` : DEFAULT_OG_IMAGE.url;

  return {
    title,
    description,
    alternates: { canonical: path },
    openGraph: { type: "profile", title, description, url: path, images: [image] },
    twitter: { card: "summary", title, description, images: [image] },
  };
}

function personJsonLd(page: PersonPageData, url: string) {
  return [
    {
      "@context": "https://schema.org",
      "@type": "Person",
      name: page.name,
      url,
      jobTitle: ROLE_LABEL[page.role],
      ...(page.photo ? { image: `${TMDB_PHOTO}${page.photo}` } : {}),
      ...(page.tmdbId ? { sameAs: `https://www.themoviedb.org/person/${page.tmdbId}` } : {}),
      ...(page.life?.birthday ? { birthDate: page.life.birthday } : {}),
      ...(page.life?.deathday ? { deathDate: page.life.deathday } : {}),
    },
    {
      "@context": "https://schema.org",
      "@type": "BreadcrumbList",
      itemListElement: [
        { "@type": "ListItem", position: 1, name: "Home", item: absoluteUrl("/") },
        { "@type": "ListItem", position: 2, name: page.name, item: url },
      ],
    },
  ];
}

function PeopleList({ title, people }: { title: string; people: CoWorker[] }) {
  if (!people.length) return null;
  return (
    <section className="person-section">
      <h2>{title}</h2>
      <div className="tag-list">
        {people.map((person) => (
          <Link
            key={person.slug}
            href={`/people/${person.slug}`}
            className={`tag ${person.role === "actor" ? "tag-actor" : "tag-director"}`}
            title={`${person.shared} dramas together`}
          >
            <span>{person.name}</span>
            <span className="person-shared">×{person.shared}</span>
          </Link>
        ))}
      </div>
    </section>
  );
}

function SimilarActors({ name, people }: { name: string; people: SimilarPerson[] }) {
  if (!people.length) return null;
  return (
    <section className="person-section" aria-labelledby="similar-actors">
      <h2 id="similar-actors">Actors like {name}</h2>
      <ul className="similar-people">
        {people.map((person) => (
          <li key={person.slug}>
            <Link href={`/people/${person.slug}`}>
              <span className="similar-photo" aria-hidden="true">
                {person.photo ? (
                  <Image src={`${TMDB_FACE}${person.photo}`} alt="" width={185} height={278} loading="lazy" unoptimized />
                ) : (
                  person.name.split(/\s+/).slice(0, 2).map((word) => word[0]).join("")
                )}
              </span>
              <strong>{person.name}</strong>
              <small>{person.knownFor}</small>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default async function PersonPage({ params }: Props) {
  const { slug } = await params;
  const page = await load(slug);
  const url = absoluteUrl(personPath(page.name));
  const count = page.credits.length;
  const top = knownFor(page);

  return (
    <div className="shell person-shell">
      <JsonLd data={personJsonLd(page, url)} />

      <header className="person-hero">
        {page.photo ? (
          <div className="person-photo">
            <Image
              src={`${TMDB_PHOTO}${page.photo}`}
              alt={page.name}
              width={300}
              height={450}
              priority
              unoptimized
            />
          </div>
        ) : (
          <div className="person-collage" aria-hidden="true">
            {top.map((drama) => (
              <div key={drama.drama_id} className="person-collage-poster">
                <PosterImage src={drama.poster_thumbnail_url} alt="" sizes="120px" />
              </div>
            ))}
          </div>
        )}

        <div className="person-intro">
          <span className="eyebrow">
            {ROLE_LABEL[page.role]} · {count} {count === 1 ? "drama" : "dramas"}
          </span>
          <h1>{page.name}</h1>
          <p>
            Known for{" "}
            {top.map((drama, index) => (
              <span key={drama.drama_id}>
                {index > 0 && (index === top.length - 1 ? " and " : ", ")}
                <Link href={dramaHref(drama)}>{drama.Title}</Link>
              </span>
            ))}
            .
          </p>
          {page.life && <PersonLife name={page.name} life={page.life} />}
          {(page.photo || page.life?.birthday) && (
            <a className="tmdb-credit" href="https://www.themoviedb.org" target="_blank" rel="noopener noreferrer">
              <span>{page.photo ? (page.life?.birthday ? "Photo and birthday" : "Photo") : "Birthday"} from</span>
              {/* Official TMDB logo, unmodified (TMDB attribution rules). */}
              <Image src="/tmdb-logo.svg" alt="TMDB" width={78} height={10} unoptimized style={{ width: "auto", height: 10 }} />
            </a>
          )}
        </div>
      </header>

      <PersonDramas name={page.name} role={page.role} credits={page.credits} />

      <SimilarActors name={page.name} people={page.similar} />
      <PeopleList title="Often works with" people={page.coStars} />
      <PeopleList
        title={page.role === "actor" ? "Directors and writers" : "Directors and writers they work with"}
        people={page.crew}
      />
    </div>
  );
}
