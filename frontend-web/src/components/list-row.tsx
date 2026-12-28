"use client";

import { MoreHorizontal } from "lucide-react";
import Link from "next/link";
import { useApp } from "@/components/app-provider";
import { EpisodeTracker } from "@/components/episode-tracker";
import { PosterImage } from "@/components/poster-image";
import { dramaHref } from "@/lib/drama";
import type { WatchlistEntry, WatchStatus } from "@/lib/types";

/** One drama of My list, with the button that fits where it is. */
export function ListRow({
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
