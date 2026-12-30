"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Bookmark,
  BookmarkCheck,
  Clapperboard,
  Film,
  Play,
  Share2,
  Sparkles,
  Star,
  Users,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useApp } from "@/components/app-provider";
import { useAuth } from "@/components/auth-provider";
import { DramaCard } from "@/components/drama-card";
import { DramaGridSkeleton } from "@/components/drama-grid-skeleton";
import { CastSection } from "@/components/cast-section";
import { DramaExtras, type MoreWith, MoreWithActor } from "@/components/drama-extras";
import { PosterGallery } from "@/components/poster-gallery";
import { PosterImage } from "@/components/poster-image";
import { StarRating } from "@/components/star-rating";
import { TrailerModal } from "@/components/trailer-modal";
import { WhereToWatch } from "@/components/where-to-watch";
import { getDrama, searchDramas, smallPosterUrl } from "@/lib/api";
import { dramaHref, dramaKey } from "@/lib/drama";
import { dramaSummarySentences } from "@/lib/drama-summary";
import { personPath } from "@/lib/people";
import type { TmdbCast, TmdbGallery, TmdbTrailer, TmdbWatch } from "@/lib/tmdb";
import type { Drama, WatchStatus } from "@/lib/types";

const WATCH_STATUS_OPTIONS: Array<{ value: WatchStatus; label: string }> = [
  { value: "planned", label: "Plan to watch" },
  { value: "watching", label: "Watching" },
  { value: "completed", label: "Watched" },
  { value: "paused", label: "Paused" },
  { value: "dropped", label: "Stopped" },
];

function list(value?: string, limit = 12) {
  return (value || "")
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean)
    .slice(0, limit);
}

export function DramaDetail({
  title,
  aired,
  initialDrama,
  initialSimilar,
  posterGallery,
  trailer,
  cast,
  watch,
  minutes = null,
  more,
}: {
  title: string;
  aired?: string;
  // Rendered on the server so search engines see the page content.
  initialDrama?: Drama;
  initialSimilar?: Drama[];
  // Extra posters from TMDB (fetched on the server, cached a week).
  posterGallery?: TmdbGallery;
  // Official trailer from TMDB; without it the modal offers a YouTube search.
  trailer?: TmdbTrailer;
  // Cast photos and characters from TMDB; without it the cast stays as name tags.
  cast?: TmdbCast;
  // Streaming services by country from TMDB.
  watch?: TmdbWatch;
  // Minutes per episode, when the catalog knows.
  minutes?: number | null;
  // Other dramas with the lead actor.
  more?: MoreWith;
}) {
  const { user } = useAuth();
  const {
    ready,
    userId,
    sessionId,
    isSaved,
    toggleSaved,
    getWatchStatus,
    setWatchStatus,
    getRating,
    saveRating,
    isHidden,
  } = useApp();

  const [ratingScore, setRatingScore] = useState<number | null>(null);
  const [message, setMessage] = useState("");
  const [trailerOpen, setTrailerOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  const dramaQuery = useQuery({
    queryKey: ["drama", title, aired],
    queryFn: ({ signal }) => getDrama(title, aired, signal),
    initialData: initialDrama,
  });

  const similarQuery = useQuery({
    queryKey: ["similar", title, userId],
    queryFn: ({ signal }) =>
      searchDramas(
        { query: `dramas like ${title}`, similarTo: title, topN: 5, userId, sessionId },
        signal,
      ),
    enabled: ready,
    // The server's non-personalised list shows until the visitor's own loads.
    placeholderData: initialSimilar?.length
      ? { query: { Title: title }, recommendations: initialSimilar }
      : undefined,
  });

  const drama = dramaQuery.data;
  const persistedRating = drama ? getRating(drama) : undefined;
  // 0 = not rated yet: no stars are filled until the user picks a score.
  const currentRating = ratingScore ?? persistedRating ?? 0;

  const ratingMutation = useMutation({
    mutationFn: async (score: number) => {
      if (!drama) throw new Error("Drama details are still loading.");
      await saveRating(drama, score);
    },
    onSuccess: (_, score) => {
      setRatingScore(score);
      setMessage(`Your ${score}/10 rating is saved to your account!`);
      setTimeout(() => setMessage(""), 4000);
    },
    onError: (error) =>
      setMessage(error instanceof Error ? error.message : "Could not save rating"),
  });

  function handleShare() {
    if (navigator.share) {
      void navigator
        .share({
          title: drama?.Title || "SeoulMate Drama",
          text: `Check out ${drama?.Title} on SeoulMate!`,
          url: window.location.href,
        })
        .catch(() => undefined);
    } else {
      void navigator.clipboard.writeText(window.location.href);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  }

  if (dramaQuery.isLoading)
    return (
      <div className="shell detail-shell">
        <DramaGridSkeleton count={4} />
      </div>
    );

  // A failed background refetch keeps showing the drama we already have.
  if (!drama)
    return (
      <div className="shell section">
        <div className="empty-state">
          <h2>We could not find this drama</h2>
          <p>
            {dramaQuery.error instanceof Error
              ? dramaQuery.error.message
              : "Try searching for it again."}
          </p>
        </div>
      </div>
    );

  const saved = isSaved(drama);
  const watchStatus = getWatchStatus(drama);
  const genres = list(drama.Genre, 8);
  const actors = list(drama.Cast, 10);
  const directors = list(drama.Director, 4);
  const keywords = list(drama.keywords, 16);
  const posterUrl = drama.poster_original_url ?? drama.Image;
  // The backdrop is heavily blurred, so the smallest copy looks the same and
  // does not compete with the main poster for bandwidth (mobile LCP).
  const backdropUrl = smallPosterUrl(drama.poster_thumbnail_url) ?? drama.poster_thumbnail_url ?? posterUrl;
  const similarTitles = (similarQuery.data?.recommendations || []).slice(0, 2);

  return (
    <>
      {/* Ambient Cinematic Backdrop Glow */}
      <div className="detail-ambient-wrapper">
        <div
          className="detail-ambient-bg"
          style={{ backgroundImage: backdropUrl ? `url(${backdropUrl})` : undefined }}
          aria-hidden="true"
        />
        <div className="detail-ambient-gradient" aria-hidden="true" />

        <div className="shell detail-shell">
          <section className="detail-hero">
            <div className="detail-poster-wrap">
              <div className="detail-poster">
                <PosterImage
                  src={posterUrl}
                  alt={`${drama.Title} poster`}
                  priority
                  sizes="(max-width: 780px) 76vw, 340px"
                />
              </div>

              {/* Mobile Quick Action Strip */}
              <div className="detail-quick-strip">
                <button
                  type="button"
                  className="quick-strip-btn"
                  onClick={() => setTrailerOpen(true)}
                >
                  <Play size={16} fill="currentColor" />
                  <span>Preview</span>
                </button>
                <button
                  type="button"
                  className="quick-strip-btn"
                  onClick={handleShare}
                >
                  <Share2 size={16} />
                  <span>{copied ? "Copied!" : "Share"}</span>
                </button>
              </div>
            </div>

            <div className="detail-copy">
              <div className="detail-badge-row">
                <span className="eyebrow network-pill">{drama.Network || "Korean Drama"}</span>
                {drama.rating_value && Number(drama.rating_value) >= 8.5 && (
                  <span className="top-rated-badge">
                    <Sparkles size={12} /> Top Rated
                  </span>
                )}
              </div>

              <h1
                className={`display${
                  drama.Title.length > 40 ? " title-xlong" : drama.Title.length > 22 ? " title-long" : ""
                }`}
              >
                {drama.Title}
              </h1>

              <div className="detail-meta">
                {drama.rating_value && (
                  <span className="meta-chip rating-chip">
                    <Star size={14} fill="currentColor" /> {drama.rating_value}
                    <small>/10</small>
                  </span>
                )}
                {drama.episodes && (
                  <span className="meta-chip">{drama.episodes} episodes</span>
                )}
                {drama["Release Years"] && (
                  <span className="meta-chip">{drama["Release Years"]}</span>
                )}
                {drama.watchers ? (
                  <span className="meta-chip">
                    <Users size={13} />{" "}
                    {Intl.NumberFormat("en", { notation: "compact" }).format(drama.watchers)}{" "}
                    fans
                  </span>
                ) : null}
              </div>

              <p className="detail-description">
                {drama.Description || "No synopsis is available yet."}
              </p>
              {drama.Description && (
                <p className="detail-source">Synopsis: MyDramaList</p>
              )}

              {/* Action Toolbar */}
              <div className="detail-actions">
                <button
                  className={`primary-button ${saved ? "saved-active" : ""}`}
                  onClick={() => toggleSaved(drama)}
                >
                  {saved ? <BookmarkCheck size={18} /> : <Bookmark size={18} />}
                  {saved ? "Saved to My List" : "Add to My List"}
                </button>

                <button
                  type="button"
                  className="secondary-button trailer-trigger-btn"
                  onClick={() => setTrailerOpen(true)}
                >
                  <Play size={17} fill="currentColor" />
                  Watch Trailer
                </button>

                {user && saved && (
                  <label className="status-control">
                    <span>Status</span>
                    <select
                      value={watchStatus ?? "planned"}
                      onChange={(event) =>
                        setWatchStatus(drama, event.target.value as WatchStatus)
                      }
                    >
                      {WATCH_STATUS_OPTIONS.map((option) => (
                        <option value={option.value} key={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </div>

              {/* Interactive Star Rating */}
              <div className="rating-box-interactive">
                <div className="rating-box-header">
                  <strong>Your Personal Rating</strong>
                  {!user && (
                    <Link className="text-link" href="/auth/login">
                      Sign in to sync ratings
                    </Link>
                  )}
                </div>

                <StarRating
                  value={currentRating}
                  disabled={!user || ratingMutation.isPending}
                  onChange={(score) => {
                    if (user) {
                      ratingMutation.mutate(score);
                    } else {
                      setMessage("Sign in to save your ratings permanently.");
                    }
                  }}
                />

                {message && (
                  <span className="rating-status-message" role="status">
                    {message}
                  </span>
                )}
              </div>
            </div>
          </section>

          {watch && <WhereToWatch watch={watch} title={drama.Title} />}

          <DramaExtras drama={drama} minutes={minutes} />

          {/* SeoulMate's own summary, built from the drama's data */}
          <section className="detail-glance">
            <h2>At a glance</h2>
            <p>
              {dramaSummarySentences(drama).join(" ")}
              {similarTitles.length > 0 && (
                <>
                  {" "}If you enjoyed it, try{" "}
                  {similarTitles.map((item, index) => (
                    <span key={dramaKey(item)}>
                      {index > 0 && " or "}
                      <Link href={dramaHref(item)}>{item.Title}</Link>
                    </span>
                  ))}
                  .
                </>
              )}
            </p>
          </section>

          {cast && <CastSection cast={cast} catalogNames={actors} />}

          {/* Metadata & Tag Sections */}
          <section className="detail-columns">
            <div className="detail-col-main">
              <h2>{cast ? "Production" : "Cast & Production"}</h2>
              <div className="detail-list">
                <div className="detail-row">
                  <strong>Genres</strong>
                  <div className="tag-list">
                    {genres.map((genre) => (
                      <Link
                        key={genre}
                        rel="nofollow" href={`/discover?genre=${encodeURIComponent(genre)}`}
                        className="tag tag-genre"
                        title={`Discover ${genre} dramas`}
                      >
                        {genre}
                      </Link>
                    ))}
                  </div>
                </div>

                {!cast && (
                  <div className="detail-row">
                    <strong>Cast</strong>
                    <div className="tag-list">
                      {actors.length ? (
                        actors.map((actor) => (
                          <Link
                            key={actor}
                            href={personPath(actor)}
                            className="tag tag-actor"
                            title={`All dramas with ${actor}`}
                          >
                            <Users size={12} />
                            <span>{actor}</span>
                          </Link>
                        ))
                      ) : (
                        <span className="muted">Not listed</span>
                      )}
                    </div>
                  </div>
                )}

                {directors.length > 0 && (
                  <div className="detail-row">
                    <strong>Director</strong>
                    <div className="tag-list">
                      {directors.map((director) => (
                        <Link
                          key={director}
                          href={personPath(director)}
                          className="tag tag-director"
                          title={`All dramas by ${director}`}
                        >
                          <Clapperboard size={12} />
                          <span>{director}</span>
                        </Link>
                      ))}
                    </div>
                  </div>
                )}

                {drama["Also Known As"] && (
                  <div className="detail-row">
                    <strong>Also known as</strong>
                    <span className="muted-text">{drama["Also Known As"]}</span>
                  </div>
                )}
              </div>
            </div>

            <div className="detail-col-side">
              <h2>Story Tropes & Themes</h2>
              <p className="tropes-intro">
                Click any theme tag to explore matching Korean dramas:
              </p>
              <div className="tag-list">
                {keywords.length ? (
                  keywords.map((keyword) => (
                    <Link
                      key={keyword}
                      rel="nofollow" href={`/discover?q=${encodeURIComponent(keyword)}`}
                      className="tag tag-trope"
                      title={`Search for #${keyword} dramas`}
                    >
                      <Film size={11} />
                      <span>#{keyword}</span>
                    </Link>
                  ))
                ) : (
                  <span className="muted">No story tags available.</span>
                )}
              </div>
            </div>
          </section>
        </div>
      </div>

      {posterGallery && <PosterGallery gallery={posterGallery} title={drama.Title} />}

      {more && <MoreWithActor more={more} />}

      {/* Similar Recommendations */}
      <section className="section alt">
        <div className="shell">
          <div className="section-heading">
            <div>
              <span className="eyebrow">Keep the feeling</span>
              <h2 className="display similar-title">More like {drama.Title}</h2>
            </div>
          </div>
          {similarQuery.isLoading ? (
            <DramaGridSkeleton count={5} />
          ) : (
            <div className="drama-grid">
              {(similarQuery.data?.recommendations || []).filter((item) => !isHidden(item)).map((item, index) => (
                <DramaCard
                  key={dramaKey(item)}
                  drama={item}
                  position={index + 1}
                />
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Trailer Modal */}
      <TrailerModal
        isOpen={trailerOpen}
        onClose={() => setTrailerOpen(false)}
        dramaTitle={drama.Title}
        youtubeKey={trailer?.youtubeKey}
      />
    </>
  );
}
