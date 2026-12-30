"use client";

import { Dices } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useApp } from "@/components/app-provider";
import { useAuth } from "@/components/auth-provider";
import { DramaCard } from "@/components/drama-card";
import { ListRow } from "@/components/list-row";
import { PosterImage } from "@/components/poster-image";
import { dramaHref, dramaKey } from "@/lib/drama";
import type { ListTile } from "@/lib/lists-server";
import type { Drama } from "@/lib/types";

const CONTINUE_MAX = 3;

function facts(drama: Drama) {
  return [
    drama.rating_value ? `★ ${Number(drama.rating_value).toFixed(1)}` : "",
    drama.episodes ? `${drama.episodes} episodes` : "",
    drama.Network?.split(",")[0] ?? "",
  ].filter(Boolean).join(" · ");
}

/** The dramas a signed-in visitor is watching. */
export function ContinueWatching() {
  const { user } = useAuth();
  const { ready, watchlistEntries, setWatchStatus, openSaveSheet } = useApp();
  const watching = watchlistEntries.filter((entry) => entry.status === "watching").slice(0, CONTINUE_MAX);
  if (!user || !ready || !watching.length) return null;
  return (
    <section className="shell home-block" aria-labelledby="continue-watching">
      <h2 id="continue-watching">Continue watching</h2>
      <ul className="list-grid">
        {watching.map((entry) => (
          <ListRow
            key={dramaKey(entry.drama)}
            entry={entry}
            signedIn
            onMove={(status) => setWatchStatus(entry.drama, status)}
            onRate={() => undefined}
            onMore={() => openSaveSheet(entry.drama)}
          />
        ))}
      </ul>
    </section>
  );
}

/** A random well-known drama, and today's pick (the same one for everybody). */
export function QuickPicks({ pool, start, today }: { pool: Drama[]; start?: Drama; today?: Drama }) {
  const [picked, setPicked] = useState<Drama>();
  const drama = picked ?? start;
  if (!drama) return <div className="shell quick-picks quick-picks-loading" aria-hidden="true" />;

  function surprise() {
    const others = pool.filter((item) => item.Title !== drama?.Title);
    if (others.length) setPicked(others[Math.floor(Math.random() * others.length)]);
  }

  return (
    <div className="shell quick-picks">
      <section className="surprise" aria-labelledby="surprise">
        <div aria-live="polite">
          <Link href={dramaHref(drama)} className="quick-poster" tabIndex={-1} aria-hidden="true">
            <PosterImage src={drama.poster_thumbnail_url} alt="" sizes="120px" />
          </Link>
          <div>
            <h2 id="surprise">Can’t decide?</h2>
            <Link href={dramaHref(drama)}>{drama.Title}</Link>
            <p>{facts(drama)}</p>
          </div>
        </div>
        <button type="button" onClick={surprise}><Dices size={20} aria-hidden="true" /> Surprise me</button>
      </section>
      {today && (
        <section className="today-pick" aria-labelledby="today-pick">
          <Link href={dramaHref(today)} className="quick-poster" tabIndex={-1} aria-hidden="true">
            <PosterImage src={today.poster_thumbnail_url} alt="" sizes="120px" />
          </Link>
          <div>
            <h2 id="today-pick">Drama of the day</h2>
            <Link href={dramaHref(today)}>{today.Title}</Link>
            <p>{facts(today)}</p>
            <p>{today.Genre?.split(",").slice(0, 3).join(",")}</p>
          </div>
        </section>
      )}
    </div>
  );
}

export function AiringNow({ dramas }: { dramas: Drama[] }) {
  if (!dramas.length) return null;
  return (
    <section className="shell home-block" aria-labelledby="airing-now">
      <h2 id="airing-now">Airing now</h2>
      <div className="airing-row">
        {dramas.map((drama) => <DramaCard key={dramaKey(drama)} drama={drama} />)}
      </div>
      <Link href="/calendar" className="calendar-link">See this week’s episodes</Link>
    </section>
  );
}

export function ListTiles({ lists }: { lists: ListTile[] }) {
  return (
    <ul className="list-tiles">
      {lists.map((list) => (
        <li key={list.slug}>
          <Link href={`/lists/${list.slug}`} style={{ background: list.color }}>
            <span><strong>{list.title}</strong><small>{list.note}</small></span>
            <span className="list-tile-posters" aria-hidden="true">
              {list.posters.map((poster, index) => (
                <span key={index}><PosterImage src={poster} alt="" sizes="70px" /></span>
              ))}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
