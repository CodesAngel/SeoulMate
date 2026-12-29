"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useApp } from "@/components/app-provider";
import { useAuth } from "@/components/auth-provider";
import { DramaPicker } from "@/components/drama-picker";
import { PosterImage } from "@/components/poster-image";
import { RateSheet } from "@/components/rate-sheet";
import { getProfile, limitMessage, resetProfile } from "@/lib/api";
import { dramaKey } from "@/lib/drama";
import type { Drama, WatchlistEntry } from "@/lib/types";
import { defaultWrappedYear, WRAPPED_FIRST_YEAR } from "@/lib/wrapped";

const WRAPPED_NEEDS = 3;

function Loves({ title, items }: { title: string; items?: [string, number][] }) {
  if (!items?.length) return null;
  return (
    <section>
      <h2>{title}</h2>
      <div className="taste-chips">
        {items.slice(0, 8).map(([label]) => (
          <Link key={label} href={`/discover?q=${encodeURIComponent(label)}`}>{label}</Link>
        ))}
      </div>
    </section>
  );
}

function wrappedLine(entries: WatchlistEntry[], ready: boolean, year: number) {
  if (!ready) return "Your year in K-dramas";
  const finished = entries.filter(
    (entry) =>
      entry.status === "completed" && entry.completed_at && new Date(entry.completed_at).getUTCFullYear() === year,
  ).length;
  const left = WRAPPED_NEEDS - finished;
  return left > 0
    ? `Finish ${left} more ${left === 1 ? "drama" : "dramas"} this year to open it`
    : `Your year in K-dramas: ${finished} finished`;
}

export default function ProfilePage() {
  const { user, loading } = useAuth();
  const { ready, userId, watchlistEntries, getRating } = useApp();
  const queryClient = useQueryClient();
  const [rating, setRating] = useState<Drama | null>(null);
  const wrappedYear = defaultWrappedYear();

  const profile = useQuery({
    queryKey: ["profile", userId],
    queryFn: ({ signal }) => getProfile(userId, signal),
    // The server profile is tied to the account token; signed-out visitors don't call it.
    enabled: ready && Boolean(user) && Boolean(userId),
    retry: false,
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["profile", userId] });
  const reset = useMutation({ mutationFn: () => resetProfile(userId), onSuccess: refresh });

  if (!user) {
    return (
      <div className="shell screen screen-narrow">
        <h1>Your taste</h1>
        {!loading && (
          <>
            <p className="screen-note">Sign in and rate a few dramas. SeoulMate then learns which stories you love.</p>
            <Link className="primary-button screen-button" href="/auth/login?returnUrl=%2Fprofile">Sign in</Link>
          </>
        )}
      </div>
    );
  }

  const data = profile.data;
  const loves = data?.top_preferences;
  // The API can send an empty list for someone new.
  const personas = (Array.isArray(data?.persona) ? data.persona : [data?.persona]).filter(
    (persona): persona is string => typeof persona === "string" && persona.trim() !== "",
  );
  const genres = (loves?.genres ?? []).slice(0, 5);
  const known = Boolean(genres.length || loves?.actors?.length || loves?.themes?.length || loves?.directors?.length);
  const unrated = watchlistEntries
    .filter((entry) => entry.status === "completed" && getRating(entry.drama) === undefined)
    .slice(0, 3);

  return (
    <div className="shell screen">
      <h1>Your taste</h1>
      <div className="taste-layout">
        <div className="taste-main">
          <section className="taste-type">
            <span>Your viewer type</span>
            <strong>{profile.isLoading ? "…" : personas[0] ?? "K-Drama Explorer"}</strong>
            <p>{personas.length > 1 ? `Also: ${personas.slice(1).join(", ")}` : "It comes from the dramas you save, watch and rate."}</p>
          </section>
          {profile.isLoading ? (
            <div className="profile-loading" aria-busy="true" aria-label="Loading your taste"><span /><span /><span /></div>
          ) : profile.isError ? (
            <div className="error-banner" role="alert">
              {profile.error instanceof Error ? profile.error.message : "Your taste didn’t load."}{" "}
              <button type="button" onClick={() => profile.refetch()}>Try again</button>
            </div>
          ) : !known ? (
            <p className="screen-note">Rate three dramas and your favourite genres, actors and stories show up here.</p>
          ) : (
            <>
              {genres.length > 0 && (
                <section>
                  <h2>Genres you love</h2>
                  <ul className="taste-bars">
                    {genres.map(([genre, score]) => (
                      <li key={genre}>
                        <Link href={`/discover?q=${encodeURIComponent(genre)}`}>{genre}</Link>
                        <span aria-hidden="true"><i style={{ width: `${Math.max(6, Math.min(100, score * 100))}%` }} /></span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              <Loves title="Actors you love" items={loves?.actors} />
              <Loves title="Stories you love" items={loves?.themes} />
              <Loves title="Directors you love" items={loves?.directors} />
            </>
          )}
        </div>

        <div className="taste-side">
          <section className="taste-rate">
            <h2>Rate a drama</h2>
            <p>Each rating makes your picks better.</p>
            {unrated.map(({ drama }) => (
              <div key={dramaKey(drama)} className="taste-rate-row">
                <span className="taste-rate-poster">
                  <PosterImage src={drama.poster_thumbnail_url ?? drama.Image} alt="" sizes="52px" />
                </span>
                <strong>{drama.Title}</strong>
                <button type="button" className="list-button" aria-label={`Rate ${drama.Title}`} onClick={() => setRating(drama)}>
                  Rate it
                </button>
              </div>
            ))}
            <label htmlFor="rate-drama">{unrated.length ? "Or another one" : "Which one?"}</label>
            <DramaPicker id="rate-drama" onPick={setRating} />
          </section>
          <nav className="menu-list" aria-label="More about you">
            {wrappedYear >= WRAPPED_FIRST_YEAR && (
              <Link href={`/wrapped/${wrappedYear}`}>
                <span><strong>My {wrappedYear} Wrapped</strong><small>{wrappedLine(watchlistEntries, ready, wrappedYear)}</small></span>
                <ChevronRight size={20} aria-hidden="true" />
              </Link>
            )}
            <button
              type="button"
              disabled={reset.isPending}
              onClick={() => {
                if (window.confirm("Clear everything SeoulMate has learned about your taste? Your list and ratings stay.")) {
                  reset.mutate();
                }
              }}
            >
              <span>
                <strong>{reset.isPending ? "Clearing…" : "Start my taste again"}</strong>
                <small role="status">
                  {reset.isError ? limitMessage(reset.error, "That didn’t work. Please try again.") : reset.isSuccess ? "Done. Your taste starts fresh." : "Clears what SeoulMate learned"}
                </small>
              </span>
              <ChevronRight size={20} aria-hidden="true" />
            </button>
          </nav>
        </div>
      </div>
      {rating && <RateSheet drama={rating} onSaved={refresh} onClose={() => setRating(null)} />}
    </div>
  );
}
