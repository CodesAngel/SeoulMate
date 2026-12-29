"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowRight, PenLine, Search, ShieldCheck, X } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { deleteCommunityPost, getCommunityPosts } from "@/lib/api";
import type { CommunityPostsResponse, PostType } from "@/lib/types";
import { useIsModerator } from "@/components/community-moderation";
import { CommunityPostCard } from "@/components/community-post-card";
import { CommunitySkeleton } from "@/components/community-skeleton";

const TABS = [
  { id: "trending", label: "Popular" },
  { id: "recent", label: "New" },
  { id: "review", label: "Reviews" },
  { id: "recommendation", label: "Recommendations" },
] as const;

export function CommunityClient({ initialPosts }: { initialPosts?: CommunityPostsResponse }) {
  const searchParams = useSearchParams();
  const initialSearch = searchParams.get("q") || "";
  const initialTab = searchParams.get("tab") || "trending";
  const initialDrama = searchParams.get("drama_id") || "";

  const { user, getAccessToken } = useAuth();
  const isModerator = useIsModerator();
  const [activeTab, setActiveTab] = useState<string>(initialTab);
  const [searchInput, setSearchInput] = useState(initialSearch);
  const [searchQuery, setSearchQuery] = useState(initialSearch);
  const [selectedDramaId, setSelectedDramaId] = useState<string>(initialDrama);

  // Map activeTab to filters
  const sortParam: "trending" | "recent" = activeTab === "recent" ? "recent" : "trending";
  const postTypeParam: PostType | undefined =
    activeTab === "review"
      ? "review"
      : activeTab === "recommendation"
      ? "recommendation"
      : undefined;

  const isDefaultView = activeTab === "trending" && !searchQuery && !selectedDramaId;
  const {
    data,
    isLoading,
    isError,
    error,
    refetch,
    isFetching,
    fetchNextPage,
    hasNextPage,
    isFetchingNextPage,
  } = useInfiniteQuery({
    queryKey: ["community-feed", activeTab, searchQuery, selectedDramaId, user?.id],
    initialPageParam: 1,
    getNextPageParam: (lastPage) => (lastPage.has_more ? lastPage.page + 1 : undefined),
    queryFn: async ({ signal, pageParam }) => {
      const token = user ? await getAccessToken() : null;
      return getCommunityPosts(
        {
          page: pageParam,
          limit: 10,
          post_type: postTypeParam,
          search: searchQuery || undefined,
          drama_id: selectedDramaId ? Number(selectedDramaId) : undefined,
          sort: sortParam,
        },
        token,
        signal,
      );
    },
    staleTime: 1000 * 60 * 2,
    // Server-rendered first page, only for the default view it was fetched for.
    placeholderData:
      isDefaultView && initialPosts ? { pages: [initialPosts], pageParams: [1] } : undefined,
  });

  function handleSearchSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSearchQuery(searchInput.trim());
  }

  async function handleDeletePost(postId: string) {
    if (!user) return;
    const token = await getAccessToken();
    if (!token) return;
    await deleteCommunityPost(postId, token);
    refetch();
  }

  // Pages can overlap when new posts arrive in between; show each post once.
  const posts = Array.from(
    new Map((data?.pages ?? []).flatMap((p) => p.posts).map((post) => [post.id, post])).values(),
  );
  const selectedTitle = posts.find((post) => String(post.drama?.drama_id) === selectedDramaId)?.drama?.title;

  return (
    <div className="shell screen feed-screen">
      <div className="screen-head">
        <h1>Community</h1>
        <div className="head-actions">
          {isModerator && (
            <Link href="/community/moderation" className="outline-button">
              <ShieldCheck size={18} aria-hidden="true" /> <span>Moderation</span>
            </Link>
          )}
          <Link href="/community/new" className="primary-button screen-button">
            <PenLine size={18} aria-hidden="true" /> Write
          </Link>
        </div>
      </div>

      <form className="search-field feed-search" role="search" onSubmit={handleSearchSubmit}>
        <Search className="search-icon" size={20} aria-hidden="true" />
        <input
          type="search"
          placeholder="Search posts or dramas"
          value={searchInput}
          onChange={(e) => {
            setSearchInput(e.target.value);
            // Emptying the field shows every post again.
            if (!e.target.value) setSearchQuery("");
          }}
          maxLength={100}
          aria-label="Search posts or dramas"
        />
        <button type="submit" className="search-submit" aria-label="Search">
          <span>Search</span>
          <ArrowRight size={20} aria-hidden="true" />
        </button>
      </form>

      <div className="pill-row" role="group" aria-label="Show">
        {selectedDramaId && (
          <button type="button" className="choice-pill on" onClick={() => setSelectedDramaId("")}>
            {selectedTitle ? `About ${selectedTitle}` : "About one drama"}
            <X size={16} aria-label="Remove" />
          </button>
        )}
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            className={`choice-pill ${activeTab === tab.id ? "on" : ""}`}
            aria-pressed={activeTab === tab.id}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Main Feed Content */}
      <div className="feed">
        {isLoading ? (
          <CommunitySkeleton count={4} />
        ) : isError ? (
          <div className="error-banner" role="alert">
            {error instanceof Error ? error.message : "The posts didn’t load."}
            <button type="button" onClick={() => refetch()} disabled={isFetching}>Try again</button>
          </div>
        ) : posts.length === 0 ? (
          <div className="empty-state">
            <h2>No posts found</h2>
            <p>{searchQuery ? `Nothing about “${searchQuery}” yet.` : "Be the first to write one."}</p>
            <Link href="/community/new" className="primary-button screen-button">Write a post</Link>
          </div>
        ) : (
          <>
            {posts.map((post) => (
              <CommunityPostCard key={post.id} post={post} onDelete={handleDeletePost} />
            ))}
            {hasNextPage && (
              <button
                type="button"
                className="outline-button feed-more"
                onClick={() => void fetchNextPage()}
                disabled={isFetchingNextPage}
              >
                {isFetchingNextPage ? "Loading…" : "Show more posts"}
              </button>
            )}
          </>
        )}
      </div>
    </div>
  );
}
