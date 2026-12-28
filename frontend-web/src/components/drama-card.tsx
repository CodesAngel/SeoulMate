"use client";

import Link from "next/link";
import {
  Bookmark,
  BookmarkCheck,
  CheckCircle2,
  Eye,
  Play,
  Star,
} from "lucide-react";
import { MouseEvent, useState } from "react";
import { useApp } from "@/components/app-provider";
import { useAuth } from "@/components/auth-provider";
import { PosterImage } from "@/components/poster-image";
import { logInteraction } from "@/lib/api";
import { dramaHref, firstYear } from "@/lib/drama";
import type { Drama, WatchStatus } from "@/lib/types";

function shortGenres(value?: string) {
  const genres = (value ?? "").split(",").map((genre) => genre.trim()).filter(Boolean);
  return genres.filter((genre) => genre !== "Drama").slice(0, 2).join(", ") || genres[0] || "K-drama";
}

export function DramaCard({
  drama,
  position,
  searchId,
  priority = false,
}: {
  drama: Drama;
  position?: number;
  searchId?: string;
  priority?: boolean;
}) {
  const { user } = useAuth();
  const { userId, sessionId, isSaved, toggleSaved, getWatchStatus, setWatchStatus, openSaveSheet } =
    useApp();
  const [hovered, setHovered] = useState(false);

  const saved = isSaved(drama);
  const status = getWatchStatus(drama);

  const href = dramaHref(drama);

  function logClick() {
    if (!userId || !sessionId) return;
    void logInteraction({
      userId,
      sessionId,
      dramaTitle: drama.Title,
      type: "click",
      position,
      searchId,
    }).catch(() => undefined);
  }

  function handleQuickStatus(
    e: MouseEvent<HTMLButtonElement>,
    targetStatus: WatchStatus,
  ) {
    e.preventDefault();
    e.stopPropagation();

    if (!user) {
      toggleSaved(drama);
      return;
    }

    if (saved && status === targetStatus) {
      toggleSaved(drama);
    } else {
      setWatchStatus(drama, targetStatus);
    }
  }

  const facts = [
    firstYear(drama["Release Years"]),
    drama.episodes ? `${drama.episodes} eps` : "",
    drama.Network?.split(",")[0],
  ].filter(Boolean);

  return (
    <article
      className="drama-card group"
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <div className="poster-frame">
        <Link href={href} className="poster-link-wrap" onClick={logClick}>
          <PosterImage
            src={drama.poster_thumbnail_url ?? drama.Image}
            alt={`${drama.Title} poster`}
            priority={priority}
          />
        </Link>

        {/* Quick-action status bar: shown on hover, and on keyboard focus
            inside the card (CSS :focus-within), so it is never hidden from
            screen readers while its buttons can receive focus. */}
        <div className={`card-quick-actions ${hovered ? "active" : ""}`}>
          <button
            type="button"
            className={`quick-status-btn ${status === "watching" ? "active" : ""}`}
            onClick={(e) => handleQuickStatus(e, "watching")}
            title="Mark as Watching"
          >
            <Play size={13} fill="currentColor" />
            <span>Watching</span>
          </button>
          <button
            type="button"
            className={`quick-status-btn ${status === "planned" ? "active" : ""}`}
            onClick={(e) => handleQuickStatus(e, "planned")}
            title="Mark as Plan to Watch"
          >
            <Eye size={13} />
            <span>Plan</span>
          </button>
          <button
            type="button"
            className={`quick-status-btn ${status === "completed" ? "active" : ""}`}
            onClick={(e) => handleQuickStatus(e, "completed")}
            title="Mark as Completed"
          >
            <CheckCircle2 size={13} />
            <span>Done</span>
          </button>
        </div>
      </div>

      <div className="card-copy">
        <div className="card-head">
          <Link href={href} onClick={logClick} className="card-title-link">
            <h3 title={drama.Title}>{drama.Title}</h3>
          </Link>
          <button
            type="button"
            className={`save-button ${saved ? "saved" : ""}`}
            onClick={() => {
              // Touch screens have no hover, so the status buttons on the poster
              // can't be reached there: the save button opens all the choices.
              if (window.matchMedia("(hover: none), (max-width: 780px)").matches) openSaveSheet(drama);
              else toggleSaved(drama);
            }}
            aria-label={saved ? `${drama.Title}: change or remove from my list` : `Save ${drama.Title}`}
          >
            {saved ? <BookmarkCheck size={19} /> : <Bookmark size={19} />}
          </button>
        </div>
        <div className="card-meta">
          <span className="rating">
            <Star size={13} fill="currentColor" /> {drama.rating_value || "New"}
          </span>
          <span className="card-sub-info">{facts.join(" · ") || "Series"}</span>
        </div>
        <p className="card-reason">{drama.reason || shortGenres(drama.Genre)}</p>
      </div>
    </article>
  );
}
