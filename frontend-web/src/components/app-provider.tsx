"use client";

import "@/lib/install";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useAuth } from "@/components/auth-provider";
import { SaveSheet } from "@/components/save-sheet";
import { dramaHref } from "@/lib/drama";
import {
  ApiError,
  getMyRatings,
  getMyWatchlist,
  logInteraction,
  mergeMyWatchlist,
  removeMyWatchlistItem,
  saveMyEpisodeProgress,
  saveMyRating,
  saveMyWatchlistItem,
} from "@/lib/api";
import type {
  Drama,
  RatingEntry,
  WatchlistEntry,
  WatchStatus,
} from "@/lib/types";

type AppContextValue = {
  ready: boolean;
  libraryError: string;
  userId: string;
  sessionId: string;
  watchlist: Drama[];
  watchlistEntries: WatchlistEntry[];
  ratingEntries: RatingEntry[];
  isSaved: (drama: Drama) => boolean;
  getWatchStatus: (drama: Drama) => WatchStatus | undefined;
  getRating: (drama: Drama) => number | undefined;
  toggleSaved: (drama: Drama) => void;
  /** Opens the save choices (plan, watching, watched, not for me). */
  openSaveSheet: (drama: Drama) => void;
  /** Dramas marked "Not for me" in this browser. */
  isHidden: (drama: Drama) => boolean;
  hiddenCount: number;
  showHidden: () => void;
  setWatchStatus: (drama: Drama, status: WatchStatus) => void;
  saveRating: (drama: Drama, rating: number) => Promise<void>;
  /** Saves episode progress to the account; returns false when it isn't saved there. */
  saveEpisodeProgress: (drama: Drama, episodes: number) => Promise<boolean>;
};

const HIDDEN_KEY = "seoulmate:hidden";
const AppContext = createContext<AppContextValue | null>(null);

/** Names of the places in My list. */
export const STATUS_LABELS: Record<WatchStatus, string> = {
  planned: "Plan to watch",
  watching: "Watching",
  completed: "Watched",
  paused: "Paused",
  dropped: "Stopped",
};

function createId(prefix: string) {
  return `${prefix}_${crypto.randomUUID().replaceAll("-", "").slice(0, 16)}`;
}

function sameDrama(left: Drama, right: Drama) {
  if (left.drama_id && right.drama_id) return left.drama_id === right.drama_id;
  return `${left.Title}::${left["Release Years"] || ""}` === `${right.Title}::${right["Release Years"] || ""}`;
}

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "Your library could not be updated.";
}

export function AppProvider({ children }: { children: React.ReactNode }) {
  const { user, loading: authLoading, getAccessToken } = useAuth();
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 1000 * 60 * 5,
            // Once, but not after a refusal (4xx): asking again gives the same answer, and more requests
            // are the last thing a 429 needs. 408 is our own timeout in lib/api.ts.
            retry: (failures, error) =>
              failures < 1 && !(error instanceof ApiError && error.status < 500 && error.status !== 408),
            refetchOnWindowFocus: false,
          },
        },
      }),
  );
  const [storageReady, setStorageReady] = useState(false);
  const [accountReady, setAccountReady] = useState(false);
  const [anonymousUserId, setAnonymousUserId] = useState("");
  const [sessionId, setSessionId] = useState("");
  const [guestWatchlist, setGuestWatchlist] = useState<Drama[]>([]);
  const [accountWatchlist, setAccountWatchlist] = useState<WatchlistEntry[]>([]);
  const [ratingEntries, setRatingEntries] = useState<RatingEntry[]>([]);
  const [libraryError, setLibraryError] = useState("");
  const [notice, setNotice] = useState("");
  const [sheetDrama, setSheetDrama] = useState<Drama | null>(null);
  const [hidden, setHidden] = useState<string[]>([]);
  // The drama just hidden, so the message can offer to bring it back.
  const [justHidden, setJustHidden] = useState("");

  useEffect(() => {
    const storedUser = localStorage.getItem("seoulmate:user") || createId("viewer");
    const storedSession = sessionStorage.getItem("seoulmate:session") || createId("session");
    localStorage.setItem("seoulmate:user", storedUser);
    sessionStorage.setItem("seoulmate:session", storedSession);
    // Browser storage is intentionally hydrated after SSR.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setAnonymousUserId(storedUser);
    setSessionId(storedSession);

    try {
      const storedList = JSON.parse(localStorage.getItem("seoulmate:watchlist") || "[]") as Drama[];
      setGuestWatchlist(Array.isArray(storedList) ? storedList : []);
    } catch {
      setGuestWatchlist([]);
    }
    try {
      const storedHidden: unknown = JSON.parse(localStorage.getItem(HIDDEN_KEY) || "[]");
      if (Array.isArray(storedHidden)) setHidden(storedHidden.filter((item) => typeof item === "string"));
    } catch {
      // Unreadable: nothing is hidden.
    }
    setStorageReady(true);
  }, []);

  useEffect(() => {
    if (storageReady) {
      localStorage.setItem("seoulmate:watchlist", JSON.stringify(guestWatchlist));
    }
  }, [guestWatchlist, storageReady]);

  useEffect(() => {
    if (storageReady) localStorage.setItem(HIDDEN_KEY, JSON.stringify(hidden));
  }, [hidden, storageReady]);

  useEffect(() => {
    if (!storageReady || authLoading) return;
    let active = true;
    const controller = new AbortController();

    if (!user) {
      // Account rows stay private after logout; signed-out visitors see only guest saves.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setAccountWatchlist([]);
      setRatingEntries([]);
      setLibraryError("");
      setAccountReady(true);
      return () => controller.abort();
    }

    setAccountReady(false);
    setLibraryError("");
    void (async () => {
      try {
        const accessToken = await getAccessToken();
        if (!accessToken) throw new Error("Your session has expired. Please sign in again.");
        const guestItems = guestWatchlist.flatMap((drama) =>
          drama.drama_id ? [{ drama_id: drama.drama_id, status: "planned" as const }] : [],
        );
        const [watchlistResponse, ratingsResponse] = await Promise.all([
          guestItems.length
            ? mergeMyWatchlist(accessToken, guestItems)
            : getMyWatchlist(accessToken, controller.signal),
          getMyRatings(accessToken, controller.signal),
        ]);
        if (!active) return;
        setAccountWatchlist(watchlistResponse.items);
        setRatingEntries(ratingsResponse.items);
        if (guestItems.length) {
          // Saves without a catalog id (older saves) cannot be merged: keep them on
          // this device instead of dropping them, and say so.
          const unmerged = guestWatchlist.filter((drama) => !drama.drama_id);
          setGuestWatchlist(unmerged);
          const added = `${guestItems.length} saved ${guestItems.length === 1 ? "drama was" : "dramas were"} added to your account`;
          setNotice(
            unmerged.length
              ? `${added}; ${unmerged.length} older ${unmerged.length === 1 ? "save" : "saves"} could not be moved and stay on this device`
              : added,
          );
        }
      } catch (error) {
        if (!active || controller.signal.aborted) return;
        const message = errorMessage(error);
        setLibraryError(message);
        setNotice(message);
      } finally {
        if (active) setAccountReady(true);
      }
    })();

    return () => {
      active = false;
      controller.abort();
    };
  }, [authLoading, getAccessToken, guestWatchlist, storageReady, user]);

  useEffect(() => {
    if (!notice) return;
    const timeout = setTimeout(() => {
      setNotice("");
      setJustHidden("");
    }, justHidden ? 6000 : 3200);
    return () => clearTimeout(timeout);
  }, [justHidden, notice]);

  const userId = user?.id ?? anonymousUserId;
  const watchlistEntries = useMemo<WatchlistEntry[]>(
    () => user ? accountWatchlist : guestWatchlist.map((drama) => ({ drama, status: "planned" })),
    [accountWatchlist, guestWatchlist, user],
  );
  const watchlist = useMemo(
    () => watchlistEntries.map((entry) => entry.drama),
    [watchlistEntries],
  );
  const ready = storageReady && !authLoading && (!user || accountReady);

  const isSaved = useCallback(
    (drama: Drama) => watchlist.some((item) => sameDrama(item, drama)),
    [watchlist],
  );

  const getWatchStatus = useCallback(
    (drama: Drama) => watchlistEntries.find((entry) => sameDrama(entry.drama, drama))?.status,
    [watchlistEntries],
  );

  const getRating = useCallback(
    (drama: Drama) => ratingEntries.find((entry) => sameDrama(entry.drama, drama))?.rating,
    [ratingEntries],
  );

  const toggleSaved = useCallback(
    (drama: Drama) => {
      const removing = isSaved(drama);
      if (!user) {
        setGuestWatchlist((current) =>
          removing
            ? current.filter((item) => !sameDrama(item, drama))
            : [drama, ...current],
        );
        setNotice(removing ? "Removed from your list" : "Saved in this browser");
      } else if (!drama.drama_id) {
        setNotice("This drama is missing its catalog ID.");
        return;
      } else {
        const previous = accountWatchlist;
        setAccountWatchlist((current) =>
          removing
            ? current.filter((entry) => !sameDrama(entry.drama, drama))
            : [{ drama, status: "planned" }, ...current],
        );
        setNotice(removing ? "Removed from your account" : "Saved to your account");
        void (async () => {
          try {
            const accessToken = await getAccessToken();
            if (!accessToken) throw new Error("Your session has expired. Please sign in again.");
            if (removing) {
              await removeMyWatchlistItem(accessToken, drama.drama_id!);
            } else {
              const response = await saveMyWatchlistItem(accessToken, drama.drama_id!, "planned");
              setAccountWatchlist((current) => [
                response.item,
                ...current.filter((entry) => !sameDrama(entry.drama, drama)),
              ]);
            }
          } catch (error) {
            setAccountWatchlist(previous);
            setNotice(errorMessage(error));
          }
        })();
      }

      if (userId && sessionId) {
        void logInteraction({
          userId,
          sessionId,
          dramaTitle: drama.Title,
          type: removing ? "watchlist_remove" : "watchlist_add",
        }).catch(() => undefined);
      }
    },
    [accountWatchlist, getAccessToken, isSaved, sessionId, user, userId],
  );

  const isHidden = useCallback((drama: Drama) => hidden.includes(dramaHref(drama)), [hidden]);
  const showHidden = useCallback(() => setHidden([]), []);
  const openSaveSheet = useCallback((drama: Drama) => setSheetDrama(drama), []);

  const setWatchStatus = useCallback(
    (drama: Drama, status: WatchStatus) => {
      if (!user || !drama.drama_id) {
        setNotice("Sign in to track your viewing status.");
        return;
      }
      const previous = accountWatchlist;
      setAccountWatchlist((current) => [
        { drama, status },
        ...current.filter((entry) => !sameDrama(entry.drama, drama)),
      ]);
      void (async () => {
        try {
          const accessToken = await getAccessToken();
          if (!accessToken) throw new Error("Your session has expired. Please sign in again.");
          const response = await saveMyWatchlistItem(accessToken, drama.drama_id!, status);
          setAccountWatchlist((current) => [
            response.item,
            ...current.filter((entry) => !sameDrama(entry.drama, drama)),
          ]);
          setNotice(`Moved to ${STATUS_LABELS[status]}`);
        } catch (error) {
          setAccountWatchlist(previous);
          setNotice(errorMessage(error));
        }
      })();
    },
    [accountWatchlist, getAccessToken, user],
  );

  const saveRating = useCallback(
    async (drama: Drama, rating: number) => {
      if (!user || !drama.drama_id) throw new Error("Sign in to save ratings.");
      const accessToken = await getAccessToken();
      if (!accessToken) throw new Error("Your session has expired. Please sign in again.");
      const response = await saveMyRating(accessToken, drama.drama_id, rating);
      setRatingEntries((current) => [
        response.item,
        ...current.filter((entry) => !sameDrama(entry.drama, drama)),
      ]);
      setAccountWatchlist((current) => [
        response.watchlist_item,
        ...current.filter((entry) => !sameDrama(entry.drama, drama)),
      ]);
      // The server says whether the rating put the drama on the list (the local
      // list may still be loading).
      setNotice(
        response.added_to_watchlist ? `Rated ${rating}/10 and added to Watched` : `Rated ${rating}/10`,
      );
    },
    [getAccessToken, user],
  );

  const saveEpisodeProgress = useCallback(
    async (drama: Drama, episodes: number) => {
      if (!user || !drama.drama_id) return false;
      if (!accountWatchlist.some((entry) => sameDrama(entry.drama, drama))) return false;
      try {
        const accessToken = await getAccessToken();
        if (!accessToken) throw new Error("Your session has expired. Please sign in again.");
        const response = await saveMyEpisodeProgress(accessToken, drama.drama_id, episodes);
        // Keep the list order; only the progress changes.
        setAccountWatchlist((current) =>
          current.map((entry) =>
            sameDrama(entry.drama, drama)
              ? { ...entry, episodes_watched: response.item.episodes_watched }
              : entry,
          ),
        );
        return true;
      } catch (error) {
        setNotice(errorMessage(error));
        return false;
      }
    },
    [accountWatchlist, getAccessToken, user],
  );

  const value = useMemo(
    () => ({
      ready,
      libraryError,
      userId,
      sessionId,
      watchlist,
      watchlistEntries,
      ratingEntries,
      isSaved,
      getWatchStatus,
      getRating,
      toggleSaved,
      openSaveSheet,
      isHidden,
      hiddenCount: hidden.length,
      showHidden,
      setWatchStatus,
      saveRating,
      saveEpisodeProgress,
    }),
    [
      getRating,
      getWatchStatus,
      hidden.length,
      isHidden,
      isSaved,
      libraryError,
      openSaveSheet,
      ratingEntries,
      ready,
      saveEpisodeProgress,
      saveRating,
      sessionId,
      setWatchStatus,
      showHidden,
      toggleSaved,
      userId,
      watchlist,
      watchlistEntries,
    ],
  );

  return (
    <QueryClientProvider client={queryClient}>
      <AppContext.Provider value={value}>
        {children}
        {sheetDrama && (
          <SaveSheet
            drama={sheetDrama}
            status={getWatchStatus(sheetDrama)}
            signedIn={Boolean(user)}
            onStatus={(status) => {
              if (user) setWatchStatus(sheetDrama, status);
              else if (!isSaved(sheetDrama)) toggleSaved(sheetDrama);
            }}
            onRemove={() => toggleSaved(sheetDrama)}
            onHide={() => {
              const key = dramaHref(sheetDrama);
              setHidden((current) => [...current.filter((item) => item !== key), key]);
              setJustHidden(key);
              setNotice(`${sheetDrama.Title} is hidden`);
            }}
            onClose={() => setSheetDrama(null)}
          />
        )}
        {notice && (
          <div key={notice} className={`app-toast ${justHidden ? "long" : ""}`} role="status" aria-live="polite">
            {notice}
            {justHidden && (
              <button
                type="button"
                onClick={() => {
                  setHidden((current) => current.filter((item) => item !== justHidden));
                  setJustHidden("");
                  setNotice("");
                }}
              >
                Undo
              </button>
            )}
          </div>
        )}
      </AppContext.Provider>
    </QueryClientProvider>
  );
}

export function useApp() {
  const context = useContext(AppContext);
  if (!context) throw new Error("useApp must be used inside AppProvider");
  return context;
}
