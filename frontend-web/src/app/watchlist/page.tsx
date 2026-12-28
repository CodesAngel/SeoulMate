"use client";

import { BookmarkX, MoreHorizontal } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { STATUS_LABELS, useApp } from "@/components/app-provider";
import { useAuth } from "@/components/auth-provider";
import { EpisodeTracker } from "@/components/episode-tracker";
import { PosterImage } from "@/components/poster-image";
import { RateSheet } from "@/components/rate-sheet";
import { SaveSheet } from "@/components/save-sheet";
import { dramaHref, dramaKey } from "@/lib/drama";
import type { Drama, WatchlistEntry, WatchStatus } from "@/lib/types";

const TABS: { id: WatchStatus; holds: WatchStatus[]; empty: string }[] = [
  { id: "watching", holds: ["watching"], empty: "Nothing here yet. Start a drama from Plan to watch." },
  { id: "planned", holds: ["planned"], empty: "Nothing here yet. Save a drama you want to see." },
  { id: "completed", holds: ["completed"], empty: "Nothing here yet. Dramas you finish go here." },
  { id: "paused", holds: ["paused", "dropped"], empty: "Nothing here. Dramas you pause or stop go here." },
];

export default function WatchlistPage() {
  const { user } = useAuth();
  const { ready, libraryError, watchlistEntries, setWatchStatus, toggleSaved } = useApp();
  const [chosenTab, setChosenTab] = useState<WatchStatus | null>(null);
  const [moving, setMoving] = useState<WatchlistEntry | null>(null);
  const [rating, setRating] = useState<Drama | null>(null);

  const inTab = (tab: (typeof TABS)[number]) =>
    watchlistEntries.filter((entry) => tab.holds.includes(entry.status));
  // Until a tab is chosen: the first one that holds something.
  const tab = TABS.find((item) => item.id === chosenTab) ?? TABS.find((item) => inTab(item).length) ?? TABS[0];
  const entries = inTab(tab);

  function move(drama: Drama, status: WatchStatus) {
    setChosenTab(tab.id); // stay here when the last drama of a tab leaves it
    setWatchStatus(drama, status);
  }

  return (
    <div className="shell screen">
      <h1>My list</h1>
      {!user && (
        <p className="screen-note">
          Your list is saved in this browser only. <Link href="/auth/login?returnUrl=%2Fwatchlist">Sign in</Link> to keep it
          and to track episodes.
        </p>
      )}
      {libraryError && <div className="error-banner" role="alert">{libraryError}</div>}

      {!ready ? (
        <div className="list-grid" aria-busy="true" aria-label="Loading your list">
          {[1, 2, 3].map((key) => <div key={key} className="list-loading" />)}
        </div>
      ) : watchlistEntries.length === 0 ? (
        <div className="empty-state">
          <BookmarkX size={40} />
          <h2>Your list is empty</h2>
          <p>Save a drama and it will wait for you here.</p>
          <Link href="/discover" className="primary-button screen-button">Find a drama</Link>
        </div>
      ) : (
        <>
          <div className="pill-row" role="group" aria-label="Show">
            {TABS.map((item) => (
              <button
                key={item.id}
                type="button"
                className={`choice-pill ${item.id === tab.id ? "on" : ""}`}
                aria-pressed={item.id === tab.id}
                onClick={() => setChosenTab(item.id)}
              >
                {STATUS_LABELS[item.id]} {inTab(item).length}
              </button>
            ))}
          </div>
          {entries.length === 0 ? (
            <p className="screen-note">{tab.empty}</p>
          ) : (
            <ul className="list-grid">
              {entries.map((entry) => (
                <ListRow
                  key={dramaKey(entry.drama)}
                  entry={entry}
                  signedIn={Boolean(user)}
                  onMove={(status) => move(entry.drama, status)}
                  onRate={() => setRating(entry.drama)}
                  onMore={() => setMoving(entry)}
                />
              ))}
            </ul>
          )}
        </>
      )}

      {moving && (
        <SaveSheet
          drama={moving.drama}
          status={moving.status}
          signedIn={Boolean(user)}
          allPlaces
          onStatus={(status) => move(moving.drama, status)}
          onRemove={() => {
            setChosenTab(tab.id);
            toggleSaved(moving.drama);
          }}
          onClose={() => setMoving(null)}
        />
      )}
      {rating && <RateSheet drama={rating} onClose={() => setRating(null)} />}
    </div>
  );
}

function ListRow({
  entry,
  signedIn,
  onMove,
  onRate,
  onMore,
}: {
  entry: WatchlistEntry;
  signedIn: boolean;
  onMove: (status: WatchStatus) => void;
  onRate: () => void;
  onMore: () => void;
}) {
  const { getRating } = useApp();
  const { drama, status } = entry;
  const score = getRating(drama);
  const href = dramaHref(drama);
  const more = (
    <button type="button" className="list-button list-more" aria-label={`Move or remove ${drama.Title}`} onClick={onMore}>
      <MoreHorizontal size={20} aria-hidden="true" />
    </button>
  );

  const facts = [
    drama.rating_value ? `★ ${drama.rating_value}` : "",
    drama.episodes ? `${drama.episodes} episodes` : "",
  ].filter(Boolean).join(" · ");
  const watched = entry.episodes_watched;
  const detail = {
    planned: facts,
    watching: "",
    completed: score === undefined ? "Not rated yet" : `You gave it ${score}`,
    paused: watched ? `Paused at episode ${watched}${drama.episodes ? ` of ${drama.episodes}` : ""}` : "Paused",
    dropped: watched ? `Stopped at episode ${watched}` : "Stopped",
  }[status];

  return (
    <li className="list-row">
      <Link href={href} className="list-poster" tabIndex={-1} aria-hidden="true">
        <PosterImage src={drama.poster_thumbnail_url ?? drama.Image} alt="" sizes="96px" />
      </Link>
      <div className="list-info">
        <h2><Link href={href}>{drama.Title}</Link></h2>
        {status === "watching" ? (
          <EpisodeTracker drama={drama} onComplete={() => onMove("completed")}>{more}</EpisodeTracker>
        ) : (
          <>
            <p className="list-meta">{detail}</p>
            <div className="list-actions">
              {signedIn && (
                <button
                  type="button"
                  className="list-button"
                  onClick={status === "completed" ? onRate : () => onMove("watching")}
                >
                  {status === "planned"
                    ? "Start watching"
                    : status === "completed"
                      ? score === undefined ? "Rate it" : "Change rating"
                      : "Continue"}
                </button>
              )}
              {more}
            </div>
          </>
        )}
      </div>
    </li>
  );
}
