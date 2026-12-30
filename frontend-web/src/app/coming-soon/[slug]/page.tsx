import type { Metadata } from "next";
import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { cache } from "react";
import { CastSection } from "@/components/cast-section";
import { TrailerButton } from "@/components/trailer-button";
import { dayText, koreanDay } from "@/lib/calendar";
import { resolveDramaSlug } from "@/lib/catalog-server";
import { dramaPath, dramaSlug, slugify } from "@/lib/drama";
import { metaDescription, pageMetadata } from "@/lib/site";
import { catalogDramaFor, getTmdbShow } from "@/lib/tmdb";

type Props = { params: Promise<{ slug: string }> };

export const revalidate = 86400; // a day: start dates move
export async function generateStaticParams() {
  return [];
}

/** "/coming-soon/portraits-of-delusion-248334": the number at the end is the TMDB id. */
const load = cache(async (slug: string) => {
  const id = Number(slug.match(/-(\d{1,9})$/)?.[1]);
  if (!id) notFound();
  // Once the drama is in our catalog, its own page takes over.
  const matched = catalogDramaFor(id);
  if (matched) redirect(dramaPath(...matched));
  const show = await getTmdbShow(id);
  // One address per drama: otherwise any text before the number would be a page of its own.
  if (!show || slug !== `${slugify(show.title)}-${id}`) notFound();
  const entry = await resolveDramaSlug(dramaSlug(show.title, show.date)).catch(() => undefined);
  if (entry) redirect(dramaPath(entry.title, entry.aired));
  return { id, show };
});

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const { show } = await load(slug);
  return {
    ...pageMetadata({
      title: `${show.title}: start date, cast and trailer`,
      description: metaDescription(show.story || `${show.title} is a new Korean drama that starts soon.`, 155),
      path: `/coming-soon/${slug}`,
    }),
    // The story and pictures are TMDB's; the drama's own page is the one for search engines.
    robots: { index: false, follow: true },
  };
}

export default async function ComingSoonPage({ params }: Props) {
  const { slug } = await params;
  const { id, show } = await load(slug);
  const day = Date.parse(show.date) / 86_400_000;
  const facts = [...show.networks.slice(0, 1), ...show.genres];
  return (
    <div className="shell detail-shell">
      <section className="detail-hero">
        <div className="detail-poster coming-poster">
          {/* eslint-disable-next-line @next/next/no-img-element -- straight from TMDB, never stored */}
          {show.poster && <img src={show.poster} alt={`${show.title} poster`} fetchPriority="high" />}
        </div>
        <div className="detail-copy">
          <h1 className={`display${show.title.length > 22 ? " title-long" : ""}`}>{show.title}</h1>
          <p className="coming-date">
            {day > koreanDay(new Date().getTime()) ? "Starts" : "Started"}{" "}
            {dayText(day, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}
          </p>
          <div className="detail-meta">
            {show.koreanTitle !== show.title && <span className="meta-chip" lang="ko">{show.koreanTitle}</span>}
            {facts.map((fact) => <span key={fact} className="meta-chip">{fact}</span>)}
          </div>
          <p className="detail-description">{show.story || "We don’t have the story yet."}</p>
          <p className="detail-source">
            {show.story ? "Story and pictures: " : "Pictures: "}
            <a href={`https://www.themoviedb.org/tv/${id}`} target="_blank" rel="noopener noreferrer">TMDB</a>
            . You can save and rate this drama once it is in our catalog.
          </p>
          <div className="detail-actions">
            {show.trailer && <TrailerButton title={show.title} youtubeKey={show.trailer.youtubeKey} />}
            <Link href="/calendar" className="outline-button">Back to the calendar</Link>
          </div>
        </div>
      </section>
      {show.cast && <CastSection cast={show.cast} catalogNames={[]} />}
    </div>
  );
}
