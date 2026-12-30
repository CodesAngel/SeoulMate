import type {
  Drama,
  InteractionType,
  ProfileResponse,
  RecommendationResponse,
  SearchFilters,
  Suggestions,
  RatingEntry,
  WatchlistEntry,
  WatchStatus,
  AccountProfileResponse,
  CommunityComment,
  CommunityKind,
  CommunityPost,
  CommunityPostsResponse,
  CreateCommentPayload,
  CreatePostPayload,
  ModerationQueue,
  PostType,
  ReportPayload,
  TrendingCommunityPost,
  UpdateCommentPayload,
  UpdatePostPayload,
  ListShare,
  SharedList,
  WatchStats,
} from "@/lib/types";
import type {
  MyWrappedResponse,
  PublicWrappedResponse,
  WrappedShareInfo,
} from "@/lib/wrapped";
import { z } from "zod";
import { IS_MOCK_MODE } from "@/lib/data-mode";
import * as mock from "@/lib/mock-data";
import { createClient } from "@/lib/supabase/client";

// Zod would try `eval` to go faster; the Content-Security-Policy refuses that.
z.config({ jitless: true });

const stringOrNumber = z.union([z.string(), z.number()]);
const dramaSchema = z
  .object({
    Title: z.string().min(1),
    Genre: z.string().optional(),
    Description: z.string().optional(),
    "Release Years": z.string().optional(),
    drama_id: z.number().optional(),
    rating_value: stringOrNumber.optional(),
    episodes: stringOrNumber.optional(),
    Image: z.string().optional(),
    image_id: z.string().optional(),
    poster_original_path: z.string().optional(),
    poster_thumbnail_path: z.string().optional(),
    poster_original_url: z.string().url().optional(),
    poster_thumbnail_url: z.string().url().optional(),
    watchers: z.number().optional(),
    // Why it is here, on "like X" searches: "Same writer: Park Hae Young"
    reason: z.string().nullish(),
  })
  .passthrough();
const recommendationSchema = z.object({
  query: z.object({
    Title: z.string(),
    expanded: z.string().optional(),
  }),
  recommendations: z.array(dramaSchema),
  matched_drama: dramaSchema
    .extend({ match_type: z.enum(["exact", "alias", "close", "loose"]).optional() })
    .optional(),
  similar_drama: dramaSchema.optional(),
  // Parts of the search that matched nothing; the API returned the closest dramas without them.
  no_exact_match: z
    .object({
      genres: z.array(z.string()),
      years: z.string().nullish(),
      episodes: z.string().nullish(),
      other: z.array(z.string()).optional(),
    })
    .optional(),
  search_id: z.string().optional(),
}).passthrough();
// Fields the catalog has no value for arrive as null.
const suggestionsSchema = z.object({
  dramas: z.array(
    z.object({ Title: z.string().min(1) }).passthrough().transform((drama) =>
      Object.fromEntries(Object.entries(drama).filter(([, value]) => value !== null)),
    ),
  ),
  people: z.array(z.object({ name: z.string(), role: z.string() })),
});
const watchStatusSchema = z.enum(["planned", "watching", "completed", "paused", "dropped"]);
const watchlistEntrySchema = z.object({
  drama: dramaSchema,
  status: watchStatusSchema,
  episodes_watched: z.number().int().nonnegative().nullable().optional(),
  completed_at: z.string().nullable().optional(),
  created_at: z.string().optional(),
  updated_at: z.string().optional(),
});
const ratingEntrySchema = z.object({
  drama: dramaSchema,
  rating: z.number().min(1).max(10),
  created_at: z.string().optional(),
  updated_at: z.string().optional(),
});
const accountProfileResponseSchema = z.object({
  profile: z.object({
    id: z.string().uuid(),
    display_name: z.string().nullable(),
    avatar_path: z.string().nullable(),
    avatar_url: z.string().url().nullable(),
    created_at: z.string(),
    updated_at: z.string(),
  }),
  statistics: z.object({
    saved_total: z.number().int().nonnegative(),
    active_total: z.number().int().nonnegative(),
    planned: z.number().int().nonnegative(),
    watching: z.number().int().nonnegative(),
    completed: z.number().int().nonnegative(),
    paused: z.number().int().nonnegative(),
    dropped: z.number().int().nonnegative(),
    ratings_total: z.number().int().nonnegative(),
    average_rating: z.number().nullable(),
  }),
});

export const API_URL = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8001"
).replace(/\/$/, "");
const SUPABASE_URL = (
  process.env.NEXT_PUBLIC_SUPABASE_URL ?? "http://127.0.0.1:54321"
).replace(/\/$/, "");
const POSTER_STORAGE_PREFIX = `${SUPABASE_URL}/storage/v1/object/public/drama-posters/`;

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly detail?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** What to show when a request failed: the API's own words for "too many requests", otherwise the page's text. */
export function limitMessage(error: unknown, text: string) {
  return error instanceof ApiError && error.status === 429 ? error.message : text;
}

/**
 * The website's own servers make requests for many visitors from a few addresses, so the API must not
 * limit them as one visitor. The variable has no NEXT_PUBLIC_ in its name: the browser never gets it.
 */
export function serverHeaders(): Record<string, string> {
  const key = typeof window === "undefined" ? process.env.SEOULMATE_TRUSTED_KEY : undefined;
  return key ? { "X-SeoulMate-Key": key } : {};
}

async function apiRequest<T>(
  path: string,
  init?: RequestInit,
  timeoutMs = 10_000,
): Promise<T> {
  const controller = new AbortController();
  const sourceSignal = init?.signal;
  const forwardAbort = () => controller.abort(sourceSignal?.reason);
  if (sourceSignal?.aborted) forwardAbort();
  else sourceSignal?.addEventListener("abort", forwardAbort, { once: true });
  const timeout = setTimeout(
    () => controller.abort(new DOMException("Request timed out", "TimeoutError")),
    timeoutMs,
  );

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...init,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        ...serverHeaders(),
        ...init?.headers,
      },
    });
  } catch (error) {
    if (controller.signal.aborted && !sourceSignal?.aborted) {
      throw new ApiError("The request timed out. Please try again.", 408);
    }
    throw error;
  } finally {
    clearTimeout(timeout);
    sourceSignal?.removeEventListener("abort", forwardAbort);
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body.detail) message = body.detail;
    } catch {
      // Keep the status-based message for non-JSON errors.
    }
    throw new ApiError(message, response.status, message);
  }

  if (response.status === 204) return undefined as T;

  return response.json() as Promise<T>;
}

function bearerHeaders(accessToken: string) {
  return { Authorization: `Bearer ${accessToken}` };
}

// The current visitor's token, if signed in. Server renders have no session and send none.
async function sessionHeaders(): Promise<Record<string, string>> {
  if (typeof window === "undefined") return {};
  const { data } = await createClient().auth.getSession();
  const token = data.session?.access_token;
  return token ? bearerHeaders(token) : {};
}

export function resolvePosterUrl(value?: string | null): string | null {
  if (!value) return null;
  if (IS_MOCK_MODE && value.startsWith("/mock-posters/")) return value;
  return value.startsWith(POSTER_STORAGE_PREFIX) ? value : null;
}

/**
 * The 240px copy of a card poster (480px), uploaded next to it by
 * scripts/upload_posters_to_storage.py. Null for anything that isn't a card poster.
 */
export function smallPosterUrl(value?: string | null): string | null {
  return value?.endsWith("/thumbnail.webp") ? value.replace(/thumbnail\.webp$/, "small.webp") : null;
}

// `cacheInit` lets server components pass Next.js cache options such as
// `{ next: { revalidate: 86400 } }`; the browser never sets it.
export async function searchDramas(
  filters: SearchFilters,
  signal?: AbortSignal,
  cacheInit?: RequestInit,
) {
  if (IS_MOCK_MODE) return mock.mockSearch(filters, signal);
  const params = new URLSearchParams({
    title: filters.query,
    top_n: String(filters.topN ?? 12),
  });

  if (filters.genre) params.set("genre", filters.genre);
  if (filters.year) params.set("year", filters.year);
  if (filters.minRating) params.set("rating_value", filters.minRating);
  if (filters.sortBy) params.set("sort_by", filters.sortBy);
  if (filters.sortOrder) params.set("sort_order", filters.sortOrder);
  if (filters.similarTo) params.set("similar_to", filters.similarTo);
  if (filters.network) params.set("network", filters.network);
  if (filters.minEpisodes) params.set("min_episodes", String(filters.minEpisodes));
  if (filters.maxEpisodes) params.set("max_episodes", String(filters.maxEpisodes));
  if (filters.completed) params.set("completed", "true");
  if (filters.origin) params.set("origin", filters.origin);
  if (filters.refresh) params.set("refresh", String(filters.refresh));
  if (filters.userId) params.set("user_id", filters.userId);
  if (filters.sessionId) params.set("session_id", filters.sessionId);

  const response = await apiRequest<RecommendationResponse>(`/recommend?${params}`, {
    ...cacheInit,
    // An account ID only personalizes the results when its token comes with it.
    headers: filters.userId ? await sessionHeaders() : undefined,
    signal,
  });
  recommendationSchema.parse(response);
  return response;
}

export async function getSuggestions(text: string, signal?: AbortSignal): Promise<Suggestions> {
  const q = text.trim().slice(0, 100);
  if (!q) return { dramas: [], people: [] };
  if (IS_MOCK_MODE) return mock.mockSuggest(q, signal);
  return suggestionsSchema.parse(await apiRequest(`/suggest?${new URLSearchParams({ q })}`, { signal }, 4_000)) as Suggestions;
}

export type SimilarActor = { name: string; known_for: Drama };

const similarActorsSchema = z.object({
  actors: z.array(
    z.object({
      name: z.string(),
      known_for: z.object({ Title: z.string(), "Release Years": z.string().nullish().transform((aired) => aired ?? undefined) }),
    }),
  ),
});

/** Actors who play in the same kinds of drama, most alike first. */
export async function getSimilarActors(name: string, cacheInit?: RequestInit): Promise<SimilarActor[]> {
  if (IS_MOCK_MODE) return [];
  const path = `/people/similar?${new URLSearchParams({ name })}`;
  return similarActorsSchema.parse(await apiRequest(path, cacheInit)).actors;
}

export async function getDrama(
  title: string,
  aired?: string,
  signal?: AbortSignal,
  cacheInit?: RequestInit,
) {
  if (IS_MOCK_MODE) return mock.mockGetDrama(title, signal);
  const query = aired ? `?aired=${encodeURIComponent(aired)}` : "";
  const response = await apiRequest<{ drama: Drama }>(
    `/dramas/${encodeURIComponent(title)}${query}`,
    { ...cacheInit, signal },
  );
  dramaSchema.parse(response.drama);
  return response.drama;
}

export async function getProfile(userId: string, signal?: AbortSignal) {
  if (IS_MOCK_MODE) return mock.mockGetProfile(userId, signal);
  return apiRequest<ProfileResponse>(`/profile/${encodeURIComponent(userId)}`, {
    headers: await sessionHeaders(),
    signal,
  });
}

export async function resetProfile(userId: string, signal?: AbortSignal) {
  if (IS_MOCK_MODE) return mock.mockResetProfile();
  return apiRequest<{ success: boolean; message: string }>(
    `/profile/${encodeURIComponent(userId)}`,
    { method: "DELETE", headers: await sessionHeaders(), signal },
  );
}

export async function getMyAccountProfile(
  accessToken: string,
  signal?: AbortSignal,
): Promise<AccountProfileResponse> {
  if (IS_MOCK_MODE) return mock.mockGetAccount(signal);
  const response = await apiRequest<AccountProfileResponse>("/me/profile", {
    headers: bearerHeaders(accessToken),
    signal,
  });
  return accountProfileResponseSchema.parse(response);
}

export async function updateMyAccountProfile(
  accessToken: string,
  update: { display_name?: string; avatar_path?: string | null },
): Promise<AccountProfileResponse> {
  if (IS_MOCK_MODE) return mock.mockUpdateAccount(update);
  const response = await apiRequest<AccountProfileResponse>("/me/profile", {
    method: "PATCH",
    headers: bearerHeaders(accessToken),
    body: JSON.stringify(update),
  });
  return accountProfileResponseSchema.parse(response);
}

export function deleteMyAccount(accessToken: string) {
  if (IS_MOCK_MODE) return mock.mockDeleteAccount();
  return apiRequest<void>("/me/account", {
    method: "DELETE",
    headers: bearerHeaders(accessToken),
  });
}

export async function getMyWatchlist(accessToken: string, signal?: AbortSignal) {
  if (IS_MOCK_MODE) return mock.mockGetWatchlist(signal);
  const response = await apiRequest<{ items: WatchlistEntry[] }>("/me/watchlist", {
    headers: bearerHeaders(accessToken),
    signal,
  });
  return { items: z.array(watchlistEntrySchema).parse(response.items) };
}

export async function mergeMyWatchlist(
  accessToken: string,
  items: Array<{ drama_id: number; status: WatchStatus }>,
) {
  if (IS_MOCK_MODE) return mock.mockMergeWatchlist(items);
  const response = await apiRequest<{ items: WatchlistEntry[] }>("/me/watchlist/merge", {
    method: "POST",
    headers: bearerHeaders(accessToken),
    body: JSON.stringify({ items }),
  });
  return { items: z.array(watchlistEntrySchema).parse(response.items) };
}

export async function saveMyWatchlistItem(
  accessToken: string,
  dramaId: number,
  status: WatchStatus,
) {
  if (IS_MOCK_MODE) return mock.mockSaveWatchlistItem(dramaId, status);
  const response = await apiRequest<{ item: WatchlistEntry }>(`/me/watchlist/${dramaId}`, {
    method: "PUT",
    headers: bearerHeaders(accessToken),
    body: JSON.stringify({ status }),
  });
  return { item: watchlistEntrySchema.parse(response.item) };
}

export async function saveMyEpisodeProgress(
  accessToken: string,
  dramaId: number,
  episodesWatched: number,
) {
  if (IS_MOCK_MODE) throw new ApiError("Episode sync is not available in mock mode.", 501);
  const response = await apiRequest<{ item: WatchlistEntry }>(
    `/me/watchlist/${dramaId}/progress`,
    {
      method: "PATCH",
      headers: bearerHeaders(accessToken),
      body: JSON.stringify({ episodes_watched: episodesWatched }),
    },
  );
  return { item: watchlistEntrySchema.parse(response.item) };
}

export function getMyWrapped(accessToken: string, year: number, signal?: AbortSignal) {
  if (IS_MOCK_MODE) return Promise.resolve(mock.mockWrapped(year));
  return apiRequest<MyWrappedResponse>(`/me/wrapped?year=${year}`, {
    headers: bearerHeaders(accessToken),
    signal,
  });
}

export function shareMyWrapped(accessToken: string, year: number, showName: boolean) {
  return apiRequest<{ share: WrappedShareInfo }>("/me/wrapped/share", {
    method: "POST",
    headers: bearerHeaders(accessToken),
    body: JSON.stringify({ year, show_name: showName }),
  });
}

export function deleteMyWrappedShare(accessToken: string, year: number) {
  return apiRequest<void>(`/me/wrapped/share?year=${year}`, {
    method: "DELETE",
    headers: bearerHeaders(accessToken),
  });
}

/** Public snapshot; null when the link was deleted or never existed. */
export async function getWrappedShare(id: string, cacheInit?: RequestInit) {
  try {
    return await apiRequest<PublicWrappedResponse>(
      `/wrapped/shares/${encodeURIComponent(id)}`,
      cacheInit,
    );
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

export function removeMyWatchlistItem(accessToken: string, dramaId: number) {
  if (IS_MOCK_MODE) return mock.mockRemoveWatchlistItem(dramaId);
  return apiRequest<void>(`/me/watchlist/${dramaId}`, {
    method: "DELETE",
    headers: bearerHeaders(accessToken),
  });
}

export async function getMyRatings(accessToken: string, signal?: AbortSignal) {
  if (IS_MOCK_MODE) return mock.mockGetRatings(signal);
  const response = await apiRequest<{ items: RatingEntry[] }>("/me/ratings", {
    headers: bearerHeaders(accessToken),
    signal,
  });
  return { items: z.array(ratingEntrySchema).parse(response.items) };
}

export async function saveMyRating(
  accessToken: string,
  dramaId: number,
  rating: number,
) {
  if (IS_MOCK_MODE) return mock.mockSaveRating(dramaId, rating);
  const response = await apiRequest<{
    item: RatingEntry;
    watchlist_item: WatchlistEntry;
    added_to_watchlist?: boolean;
  }>(`/me/ratings/${dramaId}`, {
    method: "PUT",
    headers: bearerHeaders(accessToken),
    body: JSON.stringify({ rating }),
  });
  return {
    item: ratingEntrySchema.parse(response.item),
    watchlist_item: watchlistEntrySchema.parse(response.watchlist_item),
    added_to_watchlist: response.added_to_watchlist === true,
  };
}

export async function logInteraction(input: {
  userId: string;
  sessionId: string;
  dramaTitle: string;
  type: InteractionType;
  position?: number;
  searchId?: string;
}) {
  if (IS_MOCK_MODE) return Promise.resolve({ status: "mocked" });
  // An account ID is only accepted with that account's token; guests send their viewer ID.
  const headers = input.userId.startsWith("viewer_") ? {} : await sessionHeaders();
  return apiRequest<{ status: string }>("/analytics/interaction", {
    method: "POST",
    keepalive: true,
    headers,
    body: JSON.stringify({
      user_id: input.userId,
      session_id: input.sessionId,
      search_id: input.searchId,
      drama_title: input.dramaTitle,
      interaction_type: input.type,
      position: input.position,
    }),
  });
}

// ==========================================
// COMMUNITY APIS
// ==========================================

export async function getCommunityPosts(
  filters?: {
    page?: number;
    limit?: number;
    post_type?: PostType;
    search?: string;
    drama_id?: number;
    sort?: "trending" | "recent";
  },
  accessToken?: string | null,
  signal?: AbortSignal,
  cacheInit?: RequestInit,
): Promise<CommunityPostsResponse> {
  if (IS_MOCK_MODE) return mock.mockGetCommunityPosts(filters, accessToken ? mock.MOCK_USER_ID : undefined, signal);
  const params = new URLSearchParams();
  if (filters?.page) params.set("page", String(filters.page));
  if (filters?.limit) params.set("limit", String(filters.limit));
  if (filters?.post_type) params.set("post_type", filters.post_type);
  if (filters?.search) params.set("search", filters.search);
  if (filters?.drama_id) params.set("drama_id", String(filters.drama_id));
  if (filters?.sort) params.set("sort", filters.sort);

  const headers = accessToken ? bearerHeaders(accessToken) : undefined;
  return apiRequest<CommunityPostsResponse>(`/community/posts?${params}`, {
    ...cacheInit,
    headers,
    signal,
  });
}

export async function getCommunityTrending(
  signal?: AbortSignal,
  cacheInit?: RequestInit,
): Promise<TrendingCommunityPost[]> {
  if (IS_MOCK_MODE) return mock.mockGetCommunityTrending(signal);
  return apiRequest<TrendingCommunityPost[]>("/community/trending", { ...cacheInit, signal });
}

export async function getHomepageCommunity(
  signal?: AbortSignal,
  cacheInit?: RequestInit,
): Promise<CommunityPost[]> {
  if (IS_MOCK_MODE) return mock.mockGetHomepageCommunity(signal);
  const res = await apiRequest<CommunityPostsResponse>("/community/posts?limit=3&sort=recent", {
    ...cacheInit,
    signal,
  });
  return res.posts;
}

export async function getCommunityPost(
  postId: string,
  accessToken?: string | null,
  signal?: AbortSignal,
): Promise<CommunityPost> {
  if (IS_MOCK_MODE) return mock.mockGetCommunityPost(postId, accessToken ? mock.MOCK_USER_ID : undefined, signal);
  const headers = accessToken ? bearerHeaders(accessToken) : undefined;
  return apiRequest<CommunityPost>(`/community/posts/${encodeURIComponent(postId)}`, {
    headers,
    signal,
  });
}

export async function getCommunityComments(
  postId: string,
  accessToken?: string | null,
  signal?: AbortSignal,
): Promise<CommunityComment[]> {
  if (IS_MOCK_MODE) return mock.mockGetCommunityComments(postId, accessToken ? mock.MOCK_USER_ID : undefined, signal);
  const headers = accessToken ? bearerHeaders(accessToken) : undefined;
  return apiRequest<CommunityComment[]>(`/community/posts/${encodeURIComponent(postId)}/comments`, {
    headers,
    signal,
  });
}

export async function createCommunityPost(
  payload: CreatePostPayload,
  accessToken: string,
): Promise<CommunityPost> {
  if (IS_MOCK_MODE) return mock.mockCreateCommunityPost(payload, mock.MOCK_USER_ID);
  return apiRequest<CommunityPost>("/community/posts", {
    method: "POST",
    headers: bearerHeaders(accessToken),
    body: JSON.stringify(payload),
  });
}

export async function updateCommunityPost(
  postId: string,
  payload: UpdatePostPayload,
  accessToken: string,
): Promise<CommunityPost> {
  if (IS_MOCK_MODE) return mock.mockUpdateCommunityPost(postId, payload, mock.MOCK_USER_ID);
  return apiRequest<CommunityPost>(`/community/posts/${encodeURIComponent(postId)}`, {
    method: "PATCH",
    headers: bearerHeaders(accessToken),
    body: JSON.stringify(payload),
  });
}

export async function deleteCommunityPost(
  postId: string,
  accessToken: string,
): Promise<void> {
  if (IS_MOCK_MODE) return mock.mockDeleteCommunityPost(postId, mock.MOCK_USER_ID);
  await apiRequest<void>(`/community/posts/${encodeURIComponent(postId)}`, {
    method: "DELETE",
    headers: bearerHeaders(accessToken),
  });
}

export async function createCommunityComment(
  postId: string,
  payload: CreateCommentPayload,
  accessToken: string,
): Promise<CommunityComment> {
  if (IS_MOCK_MODE) return mock.mockCreateCommunityComment(postId, payload, mock.MOCK_USER_ID);
  return apiRequest<CommunityComment>(`/community/posts/${encodeURIComponent(postId)}/comments`, {
    method: "POST",
    headers: bearerHeaders(accessToken),
    body: JSON.stringify(payload),
  });
}

export async function updateCommunityComment(
  commentId: string,
  payload: UpdateCommentPayload,
  accessToken: string,
): Promise<CommunityComment> {
  if (IS_MOCK_MODE) return mock.mockUpdateCommunityComment(commentId, payload, mock.MOCK_USER_ID);
  return apiRequest<CommunityComment>(`/community/comments/${encodeURIComponent(commentId)}`, {
    method: "PATCH",
    headers: bearerHeaders(accessToken),
    body: JSON.stringify(payload),
  });
}

export async function deleteCommunityComment(
  commentId: string,
  accessToken: string,
): Promise<void> {
  if (IS_MOCK_MODE) return mock.mockDeleteCommunityComment(commentId, mock.MOCK_USER_ID);
  await apiRequest<void>(`/community/comments/${encodeURIComponent(commentId)}`, {
    method: "DELETE",
    headers: bearerHeaders(accessToken),
  });
}

export async function likeCommunityPost(
  postId: string,
  accessToken: string,
): Promise<{ success: boolean; liked: boolean; like_count: number }> {
  if (IS_MOCK_MODE) return mock.mockLikeCommunityPost(postId);
  return apiRequest<{ success: boolean; liked: boolean; like_count: number }>(
    `/community/posts/${encodeURIComponent(postId)}/like`,
    {
      method: "PUT",
      headers: bearerHeaders(accessToken),
    },
  );
}

export async function unlikeCommunityPost(
  postId: string,
  accessToken: string,
): Promise<{ success: boolean; liked: boolean; like_count: number }> {
  if (IS_MOCK_MODE) return mock.mockUnlikeCommunityPost(postId);
  return apiRequest<{ success: boolean; liked: boolean; like_count: number }>(
    `/community/posts/${encodeURIComponent(postId)}/like`,
    {
      method: "DELETE",
      headers: bearerHeaders(accessToken),
    },
  );
}


// ==========================================
// REPORTS AND MODERATION
// ==========================================

export async function reportCommunityItem(kind: CommunityKind, id: string, payload: ReportPayload, accessToken: string) {
  if (IS_MOCK_MODE) return mock.mockReport(kind, id, payload);
  await apiRequest(`/community/${kind}/${encodeURIComponent(id)}/report`, {
    method: "POST",
    headers: bearerHeaders(accessToken),
    body: JSON.stringify(payload),
  });
}

export async function getIsModerator(accessToken: string, signal?: AbortSignal): Promise<boolean> {
  if (IS_MOCK_MODE) return true;
  const answer = await apiRequest<{ is_moderator: boolean }>("/community/moderation/me", {
    headers: bearerHeaders(accessToken),
    signal,
  });
  return answer.is_moderator;
}

export async function getModerationQueue(accessToken: string, signal?: AbortSignal): Promise<ModerationQueue> {
  if (IS_MOCK_MODE) return mock.mockModerationQueue(signal);
  return apiRequest<ModerationQueue>("/community/moderation/queue", { headers: bearerHeaders(accessToken), signal });
}

/** Hides a post or comment, which also closes its reports, or puts it back. */
export async function setCommunityItemHidden(
  kind: CommunityKind,
  id: string,
  hidden: boolean,
  reason: string | null,
  accessToken: string,
) {
  if (IS_MOCK_MODE) return mock.mockSetHidden(kind, id, hidden, reason);
  await apiRequest(`/community/moderation/${kind}/${encodeURIComponent(id)}/hidden`, {
    method: "PUT",
    headers: bearerHeaders(accessToken),
    body: JSON.stringify({ hidden, reason }),
  });
}

export async function dismissCommunityReports(kind: CommunityKind, id: string, accessToken: string) {
  if (IS_MOCK_MODE) return mock.mockDismissReports(kind, id);
  await apiRequest(`/community/moderation/${kind}/${encodeURIComponent(id)}/dismiss`, {
    method: "POST",
    headers: bearerHeaders(accessToken),
  });
}


// ==========================================
// NOTES, SHARED LISTS AND WATCH STATS
// ==========================================

export async function getMyNote(accessToken: string, dramaId: number, signal?: AbortSignal) {
  if (IS_MOCK_MODE) return mock.mockNote(dramaId);
  return (await apiRequest<{ body: string }>(`/me/notes/${dramaId}`, { headers: bearerHeaders(accessToken), signal })).body;
}

/** Saves the note; an empty one is deleted. Answers with the text as saved. */
export async function saveMyNote(accessToken: string, dramaId: number, body: string) {
  if (IS_MOCK_MODE) return mock.mockNote(dramaId, body);
  const saved = await apiRequest<{ body: string }>(`/me/notes/${dramaId}`, {
    method: "PUT",
    headers: bearerHeaders(accessToken),
    body: JSON.stringify({ body }),
  });
  return saved.body;
}

export async function getMyWatchStats(accessToken: string, signal?: AbortSignal): Promise<WatchStats> {
  if (IS_MOCK_MODE) return mock.MOCK_WATCH_STATS;
  return apiRequest<WatchStats>("/me/watch-stats", { headers: bearerHeaders(accessToken), signal });
}

export async function getMyListShare(accessToken: string, signal?: AbortSignal): Promise<ListShare | null> {
  if (IS_MOCK_MODE) return mock.mockListShare();
  return (await apiRequest<{ share: ListShare | null }>("/me/list-share", { headers: bearerHeaders(accessToken), signal })).share;
}

export async function shareMyList(accessToken: string, showName: boolean): Promise<ListShare> {
  if (IS_MOCK_MODE) return mock.mockListShare({ id: "sample", show_name: showName })!;
  const saved = await apiRequest<{ share: ListShare }>("/me/list-share", {
    method: "POST",
    headers: bearerHeaders(accessToken),
    body: JSON.stringify({ show_name: showName }),
  });
  return saved.share;
}

export async function stopSharingMyList(accessToken: string) {
  if (IS_MOCK_MODE) return void mock.mockListShare(null);
  return apiRequest<void>("/me/list-share", { method: "DELETE", headers: bearerHeaders(accessToken) });
}

/** Someone's shared list as it is now; null when they stopped sharing it. */
export async function getSharedList(id: string): Promise<SharedList | null> {
  if (IS_MOCK_MODE) return mock.mockSharedList();
  try {
    return await apiRequest<SharedList>(`/lists/shared/${encodeURIComponent(id)}`, { cache: "no-store" });
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}
