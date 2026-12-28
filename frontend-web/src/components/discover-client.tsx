"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ChevronDown, RefreshCw, SearchX, SlidersHorizontal } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, useState } from "react";
import { useApp } from "@/components/app-provider";
import { DramaCard } from "@/components/drama-card";
import { DramaGridSkeleton } from "@/components/drama-grid-skeleton";
import { TopMatchCard } from "@/components/top-match-card";
import { VibeMatrix } from "@/components/vibe-matrix";
import { searchDramas } from "@/lib/api";
import { dramaHref, dramaKey } from "@/lib/drama";
import { personPath } from "@/lib/people";
import type { Drama } from "@/lib/types";

const genres = [
  "",
  "Romance",
  "Comedy",
  "Thriller",
  "Mystery",
  "Fantasy",
  "Historical",
  "Action",
  "Family",
  "Medical",
  "Law",
];

export const DEFAULT_DISCOVER_QUERY = "recommend me something great";

export function DiscoverClient({ initialResults = [] }: { initialResults?: Drama[] }) {
  const searchParams = useSearchParams();
  const router = useRouter();
  const { ready, userId, sessionId } = useApp();
  const query = searchParams.get("q") || DEFAULT_DISCOVER_QUERY;
  const genre = searchParams.get("genre") || "";
  const year = searchParams.get("year") || "";
  const minRating = searchParams.get("rating") || "";
  const sortBy = searchParams.get("sort") || "";
  const refresh = Number(searchParams.get("refresh") || 0);
  const urlFilterState = `${genre}\u0000${year}\u0000${minRating}\u0000${sortBy}`;
  const [form, setForm] = useState({ genre, year, minRating, sortBy });
  const [formSource, setFormSource] = useState(urlFilterState);
  const [filtersOpen, setFiltersOpen] = useState(false);

  if (formSource !== urlFilterState) {
    setFormSource(urlFilterState);
    setForm({ genre, year, minRating, sortBy });
  }

  const result = useQuery({
    queryKey: ["discover", query, genre, year, minRating, sortBy, refresh, userId],
    queryFn: ({ signal }) =>
      searchDramas(
        {
          query,
          genre,
          year,
          minRating,
          sortBy,
          refresh,
          topN: 16,
          userId,
          sessionId,
        },
        signal,
      ),
    enabled: ready,
  });

  function applyFilters(event: FormEvent) {
    event.preventDefault();
    const params = new URLSearchParams({ q: query });
    if (form.genre) params.set("genre", form.genre);
    if (form.year) params.set("year", form.year);
    if (form.minRating) params.set("rating", form.minRating);
    if (form.sortBy) params.set("sort", form.sortBy);
    router.push(`/discover?${params}`);
  }

  function clearFilters() {
    setForm({ genre: "", year: "", minRating: "", sortBy: "" });
    router.push(`/discover?q=${encodeURIComponent(query)}`);
  }

  function refreshResults() {
    const params = new URLSearchParams(searchParams.toString());
    params.set("refresh", String(refresh + 1));
    router.push(`/discover?${params}`);
  }

  const dramas = result.data?.recommendations ?? [];
  const matched = result.data?.matched_drama;
  const intent = result.data?.analysis?.intent?.replaceAll("_", " ");
  const missed = matched ? undefined : result.data?.no_exact_match;
  const missedParts = missed
    ? [
        missed.genres.length ? `tagged ${missed.genres.join(" or ")}` : "",
        missed.years ? `${/^(before|after|since)/.test(missed.years) ? "aired" : "from"} ${missed.years}` : "",
        missed.episodes ? `with ${missed.episodes}` : "",
        ...(missed.other ?? []),
      ].filter(Boolean)
    : [];
  const people = matched ? [] : [
    ...new Set([...(result.data?.analysis?.directors ?? []), ...(result.data?.analysis?.actors ?? [])]),
  ].slice(0, 2);

  return (
    <>
      <section className="page-hero">
        <div className="shell">
          <span className="eyebrow">Smart discovery</span>
          <h1 className="display">Find your next favorite.</h1>
          <p>
            Showing thoughtful matches for <strong>&ldquo;{query}&rdquo;</strong>. Refine them
            below or use the AI Vibe Tuner to calibrate the atmosphere.
          </p>

          <div style={{ marginTop: 24 }}>
            <VibeMatrix
              onApplyVibe={(vibeQuery) => {
                router.push(`/discover?q=${encodeURIComponent(vibeQuery)}`);
              }}
            />
          </div>
        </div>
      </section>

      <div className="shell discover-layout">
        <aside className="filter-panel">
          <button
            className="filter-toggle"
            type="button"
            onClick={() => setFiltersOpen((open) => !open)}
            aria-expanded={filtersOpen}
          >
            <SlidersHorizontal size={17} /> Refine your match{" "}
            <ChevronDown size={17} />
          </button>
          <h2 className="filter-title">Refine your match</h2>
          <form className={`filter-form ${filtersOpen ? "open" : ""}`} onSubmit={applyFilters}>
            <div className="filter-group">
              <label htmlFor="genre">Genre</label>
              <select
                id="genre"
                value={form.genre}
                onChange={(event) => setForm({ ...form, genre: event.target.value })}
              >
                {genres.map((item) => (
                  <option key={item} value={item}>
                    {item || "Any genre"}
                  </option>
                ))}
              </select>
            </div>
            <div className="filter-group">
              <label htmlFor="rating">Minimum rating</label>
              <select
                id="rating"
                value={form.minRating}
                onChange={(event) => setForm({ ...form, minRating: event.target.value })}
              >
                <option value="">Any rating</option>
                <option value="7">7.0+</option>
                <option value="8">8.0+</option>
                <option value="8.5">8.5+</option>
                <option value="9">9.0+</option>
              </select>
            </div>
            <div className="filter-group">
              <label htmlFor="year">Release year</label>
              <input
                id="year"
                type="number"
                min="1990"
                max="2030"
                placeholder="e.g. 2024"
                value={form.year}
                onChange={(event) => setForm({ ...form, year: event.target.value })}
              />
            </div>
            <div className="filter-group">
              <label htmlFor="sort">Sort by</label>
              <select
                id="sort"
                value={form.sortBy}
                onChange={(event) => setForm({ ...form, sortBy: event.target.value })}
              >
                <option value="">Best match</option>
                <option value="rating_value">Highest rated</option>
                <option value="watchers">Most watched</option>
                <option value="release_year">Newest</option>
              </select>
            </div>
            <div className="filter-actions">
              <button className="primary-button" type="submit">
                Apply filters
              </button>
              <button className="secondary-button" type="button" onClick={clearFilters}>
                Clear
              </button>
            </div>
          </form>
        </aside>

        <section className="discover-results">
          {!result.isPending && matched && <TopMatchCard drama={matched} />}
          <div className="results-toolbar">
            <div>
              <span className="eyebrow">
                {matched
                  ? `${dramas.length} similar dramas`
                  : missedParts.length
                    ? "No exact matches"
                    : intent
                      ? `Understood as ${intent}`
                      : "Your matches"}
              </span>
              <h2>
                {result.isPending
                  ? "Finding the right stories…"
                  : matched
                    ? `Dramas like ${matched.Title}`
                    : missedParts.length
                      ? "Closest dramas"
                      : `${dramas.length} dramas to explore`}
              </h2>
              {missedParts.length > 0 && (
                <p>
                  No dramas {missedParts.join(" and ")} match, so these are the closest we have.
                </p>
              )}
              {!matched && missedParts.length === 0 && result.data?.query.expanded && (
                <p>Expanded with: {result.data.query.expanded}</p>
              )}
              {!result.isPending &&
                people.map((name) => (
                  <Link key={name} href={personPath(name)} className="person-search-link">
                    See all of {name}&apos;s dramas <ArrowRight size={15} />
                  </Link>
                ))}
            </div>
            <button
              className="refresh-button"
              onClick={refreshResults}
              disabled={result.isFetching}
            >
              <RefreshCw className={result.isFetching ? "spinning" : ""} size={15} />{" "}
              {result.isFetching ? "Mixing…" : "Fresh mix"}
            </button>
          </div>

          {result.isError && (
            <div className="error-banner" role="alert">
              {result.error instanceof Error ? result.error.message : "Search failed"}{" "}
              <button type="button" onClick={() => result.refetch()}>
                Try again
              </button>
            </div>
          )}

          {/* Results are personalised per visitor, so the generic server-rendered
              list is not shown (it would visibly swap). Crawlers without
              JavaScript still get it as plain links. */}
          {initialResults.length > 0 && (
            <noscript>
              <ul className="drama-grid">
                {initialResults.map((drama) => (
                  <li key={dramaKey(drama)}><a href={dramaHref(drama)}>{drama.Title}</a></li>
                ))}
              </ul>
            </noscript>
          )}
          {result.isPending ? (
            <DramaGridSkeleton count={8} />
          ) : dramas.length ? (
            <div className="drama-grid">
              {dramas.map((drama, index) => (
                <DramaCard
                  key={dramaKey(drama)}
                  drama={drama}
                  position={index + 1}
                  searchId={result.data?.search_id}
                  priority={index < 2}
                />
              ))}
            </div>
          ) : (
            <div className="empty-state">
              <SearchX size={36} />
              <h2>No close matches yet</h2>
              <p>Try removing a filter or using the Vibe Tuner above.</p>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
