"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, RefreshCw, SearchX } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useApp } from "@/components/app-provider";
import { DiscoverFilters, FILTER_KEYS, lengthRange, type FilterValues } from "@/components/discover-filters";
import { DramaCard } from "@/components/drama-card";
import { DramaGridSkeleton } from "@/components/drama-grid-skeleton";
import { SearchBox } from "@/components/search-box";
import { TopMatchCard } from "@/components/top-match-card";
import { VibeMatrix } from "@/components/vibe-matrix";
import { limitMessage, searchDramas } from "@/lib/api";
import { dramaHref, dramaKey } from "@/lib/drama";
import { personPath } from "@/lib/people";
import type { Drama } from "@/lib/types";

export const DEFAULT_DISCOVER_QUERY = "recommend me something great";

const PAGE = 20;
const MAX_RESULTS = 100; // the most the API returns

export function DiscoverClient({ initialResults = [] }: { initialResults?: Drama[] }) {
  const searchParams = useSearchParams();
  const router = useRouter();
  const { ready, userId, sessionId, isHidden, hiddenCount, showHidden } = useApp();
  const query = searchParams.get("q") || DEFAULT_DISCOVER_QUERY;
  const sortBy = searchParams.get("sort") || "";
  const refresh = Number(searchParams.get("refresh") || 0);
  const filters: FilterValues = Object.fromEntries(
    FILTER_KEYS.map((key) => [key, searchParams.get(key) || ""]),
  );
  const queryKey = ["discover", query, filters, sortBy, refresh, userId];
  // How many dramas "Show more" added to this search; a new search starts over.
  const searchKey = JSON.stringify(queryKey);
  const [more, setMore] = useState({ searchKey, count: 0 });
  const extra = more.searchKey === searchKey ? more.count : 0;

  const load = (topN: number) => ({ signal }: { signal: AbortSignal }) =>
      searchDramas(
        {
          query,
          genre: filters.genre,
          year: filters.year,
          minRating: filters.rating,
          network: filters.network,
          ...lengthRange(filters.length),
          completed: Boolean(filters.completed),
          origin: filters.from,
          sortBy,
          refresh,
          topN,
          userId,
          sessionId,
        },
        signal,
      );
  const result = useQuery({ queryKey, queryFn: load(PAGE), enabled: ready });
  const longer = useQuery({ queryKey: [...queryKey, "more"], queryFn: load(MAX_RESULTS), enabled: ready && extra > 0 });

  function open(changes: Record<string, string | undefined>) {
    const params = new URLSearchParams(searchParams.toString());
    for (const [key, value] of Object.entries({ refresh: "", ...changes })) {
      if (value) params.set(key, value);
      else params.delete(key);
    }
    router.push(`/discover?${params}`, { scroll: false });
  }

  const applyFilters = (values: FilterValues) =>
    open(Object.fromEntries(FILTER_KEYS.map((key) => [key, values[key]])));

  const first = result.data?.recommendations ?? [];
  const shown = new Set(first.map(dramaKey));
  // The longer list can order the first dramas differently: keep those as they are.
  const rest = (longer.data?.recommendations ?? []).filter((drama) => !shown.has(dramaKey(drama)));
  const dramas = [...first, ...rest.slice(0, extra)].filter((drama) => !isHidden(drama));
  const canShowMore =
    first.length === PAGE && PAGE + extra < MAX_RESULTS && !(longer.data && rest.length <= extra);
  const matched = result.data?.matched_drama;
  const analysis = result.data?.analysis;
  const liked = matched ?? result.data?.similar_drama;
  const missed = matched ? undefined : result.data?.no_exact_match;
  const missedParts = missed
    ? [
        missed.genres.length ? `tagged ${missed.genres.join(" or ")}` : "",
        missed.years ? `${/^(before|after|since)/.test(missed.years) ? "aired" : "from"} ${missed.years}` : "",
        missed.episodes ? `with ${missed.episodes}` : "",
        ...(missed.other ?? []),
      ].filter(Boolean)
    : [];
  const writers = liked ? [] : analysis?.writers ?? [];
  const directors = liked ? [] : analysis?.directors ?? [];
  const people = liked
    ? []
    : [...new Set([...writers, ...directors, ...(analysis?.actors ?? [])])].slice(0, 2);
  // Only broad searches have other dramas to mix in; for the rest the button did nothing.
  const canMix =
    !liked && !people.length && !sortBy &&
    ["genre_browse", "vague", "emotion_based"].includes(analysis?.intent ?? "");
  const heading = result.isPending
    ? "Finding your dramas…"
    : liked
      ? `Dramas like ${liked.Title}`
      : missedParts.length
        ? "The closest dramas"
        : writers.length
          ? `Written by ${writers.join(" and ")}`
          : directors.length
            ? `Directed by ${directors.join(" and ")}`
            : searchParams.get("q") && query !== DEFAULT_DISCOVER_QUERY
              ? `Results for “${query}”`
              : "Dramas to start with";

  return (
    <div className="shell discover">
      <SearchBox value={searchParams.get("q") || ""} onSearch={(q) => open({ q })} />

      <div className="discover-controls">
        <DiscoverFilters values={filters} onChange={applyFilters} />
        <select
          className="choice-pill sort-pill"
          aria-label="Sort by"
          value={sortBy}
          onChange={(event) => open({ sort: event.target.value })}
        >
          <option value="">Best match</option>
          <option value="rating_value">Highest rated</option>
          <option value="watchers">Most watched</option>
          <option value="release_year">Newest</option>
        </select>
      </div>

        <section className="discover-results" aria-busy={result.isFetching}>
          {!result.isPending && matched && <TopMatchCard drama={matched} />}
          <div className="results-toolbar">
            <div aria-live="polite">
              <h1>{heading}</h1>
              {missedParts.length > 0 && (
                <p>
                  No exact matches. No dramas {missedParts.join(" and ")} match, so these are the closest we have.
                </p>
              )}
              {!result.isPending && liked && !matched && (
                <Link href={dramaHref(liked)} className="person-search-link">
                  See {liked.Title} <ArrowRight size={15} />
                </Link>
              )}
              {!result.isPending &&
                people.map((name) => (
                  <Link key={name} href={personPath(name)} className="person-search-link">
                    See all of {name}&apos;s dramas <ArrowRight size={15} />
                  </Link>
                ))}
            </div>
            {canMix && (
              <button
                type="button"
                className="choice-pill"
                onClick={() => open({ refresh: String(refresh + 1) })}
                disabled={result.isFetching}
              >
                <RefreshCw className={result.isFetching ? "spinning" : ""} size={15} /> Show a different mix
              </button>
            )}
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
            <DramaGridSkeleton count={10} />
          ) : dramas.length ? (
            <>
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
            {canShowMore && (
              <button
                type="button"
                className="show-more"
                disabled={extra > 0 && longer.isFetching}
                onClick={() => setMore({ searchKey, count: extra + PAGE })}
              >
                {extra > 0 && longer.isFetching ? "Loading…" : "Show more dramas"}
              </button>
            )}
            {longer.isError && <p role="alert">{limitMessage(longer.error, "More dramas could not be loaded. Please try again.")}</p>}
            </>
          ) : (
            <div className="empty-state">
              <SearchX size={36} />
              <h2>No close matches yet</h2>
              <p>Try removing a filter, or tune the mood below.</p>
            </div>
          )}
          {hiddenCount > 0 && (
            <p className="hidden-note">
              {hiddenCount} {hiddenCount === 1 ? "drama is" : "dramas are"} hidden as “Not for me”.{" "}
              <button type="button" onClick={showHidden}>Show {hiddenCount === 1 ? "it" : "them"} again</button>
            </p>
          )}
        </section>

      <VibeMatrix onApplyVibe={(vibe) => router.push(`/discover?q=${encodeURIComponent(vibe)}`)} />
    </div>
  );
}
