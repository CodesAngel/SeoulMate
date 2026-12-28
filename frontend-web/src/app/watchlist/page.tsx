"use client";

import { BookmarkX } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { STATUS_LABELS, useApp } from "@/components/app-provider";
import { useAuth } from "@/components/auth-provider";
import { ListRow } from "@/components/list-row";
import { ShareList } from "@/components/share-list";
import { RateSheet } from "@/components/rate-sheet";
import { SaveSheet } from "@/components/save-sheet";
import { dramaKey } from "@/lib/drama";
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
      <div className="screen-head">
        <h1>My list</h1>
        {user && watchlistEntries.length > 0 && <ShareList />}
      </div>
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
