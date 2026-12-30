import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { DramaDetail } from "@/components/drama-detail";
import { JsonLd } from "@/components/json-ld";
import { getDramaServer, getSimilarServer, resolveDramaSlug } from "@/lib/catalog-server";
import { getEpisodeMinutes } from "@/lib/lists-server";
import { getMoreWith } from "@/lib/people-server";
import { dramaPath, firstYear } from "@/lib/drama";
import { dramaSummaryText } from "@/lib/drama-summary";
import { absoluteUrl, DEFAULT_OG_IMAGE, metaDescription } from "@/lib/site";
import { getTmdbMedia, tmdbIdFor } from "@/lib/tmdb";
import type { Drama } from "@/lib/types";

type Props = { params: Promise<{ slug: string }> };

// Render each drama page on its first visit, then serve it from Vercel's cache
// for a week. Without this the page re-renders on every request (bots included).
export const revalidate = 604800; // a week, same as the catalog fetch cache
export async function generateStaticParams() {
  return [];
}

function list(value?: string) {
  return (value || "").split(",").map((item) => item.trim()).filter(Boolean);
}

async function load(slug: string) {
  const entry = await resolveDramaSlug(slug).catch(() => undefined);
  if (!entry) notFound();
  const drama = await getDramaServer(entry.title, entry.aired);
  return { entry, drama, path: dramaPath(entry.title, entry.aired) };
}

// Search results show about 60 characters of a title and the site name above it, so
// drama titles leave out "— SeoulMate" and long names get the short suffix.
function searchTitle(name: string) {
  return name.length <= 30 ? `${name} K-Drama: Cast & Similar Shows` : `${name} K-Drama`;
}

// Lead with what people scan for in results (episodes, genre, leads, rating),
// then fill the rest of ~155 characters with the synopsis.
function searchDescription(name: string, drama: Drama | null) {
  if (!drama) return `${name}: cast, story themes and similar K-dramas on SeoulMate.`;
  const episodes = Number(drama.episodes) || 0;
  const genres = list(drama.Genre).slice(0, 2);
  const leads = list(drama.Cast).slice(0, 2);
  const rating = Number(drama.rating_value) || 0;
  let facts = `${name}: ${episodes ? `${episodes}-episode ` : ""}K-drama`;
  if (genres.length) facts += ` (${genres.join(", ")})`;
  if (leads.length) facts += ` starring ${leads.join(" and ")}`;
  facts += ".";
  if (rating) facts += ` Rated ${rating.toFixed(1)}/10.`;
  const room = 155 - facts.length - 1;
  const story = room >= 40 ? metaDescription(drama.Description || dramaSummaryText(drama), room) : "";
  return story ? `${facts} ${story}` : facts;
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const { entry, drama, path } = await load(slug);
  const year = firstYear(entry.aired);
  const title = year ? `${entry.title} (${year})` : entry.title;
  const description = searchDescription(title, drama);
  const image = drama?.poster_thumbnail_url ?? drama?.poster_original_url;

  return {
    title: { absolute: searchTitle(title) },
    description,
    alternates: { canonical: path },
    openGraph: {
      type: "video.tv_show",
      title,
      description,
      url: path,
      images: [image ? { url: image, alt: `${entry.title} poster` } : DEFAULT_OG_IMAGE],
    },
    twitter: { card: "summary_large_image", title, description, images: [image ?? DEFAULT_OG_IMAGE.url] },
  };
}

function tvSeriesJsonLd(drama: Drama, url: string) {
  const year = firstYear(drama["Release Years"]);
  const tmdbId = tmdbIdFor(drama.Title, drama["Release Years"]);
  return {
    "@context": "https://schema.org",
    "@type": "TVSeries",
    name: drama.Title,
    url,
    ...(drama["Also Known As"] ? { alternateName: list(drama["Also Known As"]) } : {}),
    ...(drama.Description ? { description: drama.Description } : {}),
    ...(year ? { datePublished: year } : {}),
    ...(drama.Genre ? { genre: list(drama.Genre) } : {}),
    ...(drama.Cast
      ? { actor: list(drama.Cast).slice(0, 10).map((name) => ({ "@type": "Person", name })) }
      : {}),
    ...(drama.Director
      ? { director: list(drama.Director).map((name) => ({ "@type": "Person", name })) }
      : {}),
    ...(drama.episodes ? { numberOfEpisodes: Number(drama.episodes) || undefined } : {}),
    ...(drama.Network
      ? { productionCompany: { "@type": "Organization", name: drama.Network } }
      : {}),
    ...(drama.poster_original_url ? { image: drama.poster_original_url } : {}),
    ...(tmdbId ? { sameAs: `https://www.themoviedb.org/tv/${tmdbId}` } : {}),
    countryOfOrigin: { "@type": "Country", name: "South Korea" },
    inLanguage: "ko",
  };
}

function breadcrumbJsonLd(title: string, url: string) {
  return {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: [
      { "@type": "ListItem", position: 1, name: "Home", item: absoluteUrl("/") },
      { "@type": "ListItem", position: 2, name: "Discover", item: absoluteUrl("/discover") },
      { "@type": "ListItem", position: 3, name: title, item: url },
    ],
  };
}

export default async function DramaPage({ params }: Props) {
  const { slug } = await params;
  const { entry, drama, path } = await load(slug);
  const [similar, media, minutes, more] = await Promise.all([
    drama ? getSimilarServer(entry.title) : Promise.resolve([]),
    drama ? getTmdbMedia(entry.title, entry.aired, list(drama.Cast)) : Promise.resolve(null),
    drama ? getEpisodeMinutes(drama.drama_id) : null,
    drama ? getMoreWith(list(drama.Cast), drama).catch(() => null) : null,
  ]);
  const url = absoluteUrl(path);

  return (
    <>
      {drama && <JsonLd data={[tvSeriesJsonLd(drama, url), breadcrumbJsonLd(drama.Title, url)]} />}
      <DramaDetail
        title={entry.title}
        aired={drama?.["Release Years"] ?? entry.aired ?? undefined}
        initialDrama={drama ?? undefined}
        initialSimilar={similar}
        posterGallery={media?.gallery ?? undefined}
        trailer={media?.trailer ?? undefined}
        cast={media?.cast ?? undefined}
        watch={media?.watch ?? undefined}
        minutes={minutes}
        more={more ?? undefined}
      />
    </>
  );
}
