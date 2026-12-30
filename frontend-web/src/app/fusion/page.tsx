"use client";

import { useQuery } from "@tanstack/react-query";
import { Share2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { useApp } from "@/components/app-provider";
import { DramaCard } from "@/components/drama-card";
import { DramaGridSkeleton } from "@/components/drama-grid-skeleton";
import { DramaPicker } from "@/components/drama-picker";
import { limitMessage, searchDramas } from "@/lib/api";
import { dramaKey } from "@/lib/drama";
import type { Drama, RatingEntry } from "@/lib/types";

type Friend = { id: string; name: string; genres: Record<string, number>; tropes: string[]; sample: string };

const FRIENDS: Friend[] = [
  { id: "romcom", name: "Rom-com fan", genres: { Romance: 0.95, Comedy: 0.85, Melodrama: 0.4 }, tropes: ["fluffy romance", "enemies to lovers", "workplace banter", "feel-good"], sample: "Crash Landing on You" },
  { id: "thriller", name: "Mystery fan", genres: { Thriller: 0.95, Mystery: 0.9, Law: 0.75, Action: 0.6 }, tropes: ["dark revenge", "serial killer mystery", "legal thriller", "unpredictable twists"], sample: "Signal" },
  { id: "sageuk", name: "History fan", genres: { Historical: 0.95, Drama: 0.85, Romance: 0.6, Action: 0.65 }, tropes: ["historical palace intrigue", "royal conspiracies", "swordsman honor", "forbidden love"], sample: "The Red Sleeve" },
  { id: "healing", name: "Healing fan", genres: { "Slice of Life": 0.95, Family: 0.85, Melodrama: 0.7, Romance: 0.5 }, tropes: ["slow-burn slice of life", "found family", "heartwarming comfort", "poetic life journey"], sample: "My Mister" },
  { id: "action", name: "Action fan", genres: { Action: 0.95, Supernatural: 0.85, Fantasy: 0.75, Thriller: 0.7 }, tropes: ["high-octane action", "supernatural martial arts", "vigilante justice", "dark fantasy"], sample: "Moving" },
  { id: "youth", name: "Campus fan", genres: { Youth: 0.9, Comedy: 0.8, Food: 0.85, Romance: 0.6 }, tropes: ["campus youth", "wholesome squad", "food adventures", "optimistic coming of age"], sample: "Weightlifting Fairy Kim Bok-joo" },
];
// For someone who hasn't saved or rated anything yet.
const STARTER_GENRES = { Romance: 0.85, Mystery: 0.7, "Slice of Life": 0.65, Comedy: 0.6 };
/** How far the slider must move from the middle before one side leads. */
const LEAD = 10;

function genresOf(drama: Drama) {
  return (drama.Genre ?? "").split(",").map((genre) => genre.trim()).filter(Boolean);
}

/** Genre -> how much the visitor likes it, from their list and ratings (best = 1). */
function tasteOf(saved: Drama[], ratings: RatingEntry[]): Record<string, number> {
  const counts: Record<string, number> = {};
  const add = (drama: Drama, weight: number) => {
    for (const genre of genresOf(drama)) counts[genre] = (counts[genre] ?? 0) + weight;
  };
  saved.forEach((drama) => add(drama, 1));
  ratings.forEach((entry) => add(entry.drama, (entry.rating || 7) / 10));
  const best = Math.max(...Object.values(counts), 0);
  if (!best) return STARTER_GENRES;
  return Object.fromEntries(Object.entries(counts).map(([genre, count]) => [genre, count / best]));
}

const favourites = (genres: Record<string, number>) =>
  Object.entries(genres).sort((a, b) => b[1] - a[1]).map(([genre]) => genre);

/** The search that finds dramas for both. `balance`: 10 = mostly the friend, 90 = mostly you. */
function searchFor(mine: Record<string, number>, friend: Friend, loved: string, balance: number) {
  const myBest = favourites(mine)[0];
  const youLead = balance > 50 + LEAD;
  const friendLeads = balance < 50 - LEAD;
  if (loved) return friendLeads ? `dramas like ${loved}` : `${myBest} dramas like ${loved}`;
  if (youLead) return [myBest, ...friend.tropes.slice(0, 2)].join(" ");
  if (friendLeads) return [favourites(friend.genres)[0], friend.sample].join(" ");
  const both = favourites(mine)
    .filter((genre) => friend.genres[genre])
    .sort((a, b) => Math.min(mine[b], friend.genres[b]) - Math.min(mine[a], friend.genres[a]));
  return [...both.slice(0, 2), ...friend.tropes.slice(0, 2)].join(" ");
}

function Together() {
  const params = useSearchParams();
  const { watchlist, ratingEntries, userId, sessionId } = useApp();
  // A shared link opens with the same friend, drama and balance.
  const [friendId, setFriendId] = useState(params.get("friend") ?? FRIENDS[0].id);
  const [loved, setLoved] = useState((params.get("loves") ?? "").slice(0, 120));
  const [balance, setBalance] = useState(() => {
    const shared = Number(params.get("balance"));
    return shared >= 10 && shared <= 90 ? shared : 50;
  });
  const [note, setNote] = useState("");

  const friend = FRIENDS.find((item) => item.id === friendId) ?? FRIENDS[0];
  const mine = useMemo(() => tasteOf(watchlist, ratingEntries), [watchlist, ratingEntries]);
  const query = searchFor(mine, friend, loved, balance);
  const results = useQuery({
    queryKey: ["watch-together", query, userId],
    queryFn: ({ signal }) => searchDramas({ query, topN: 12, userId, sessionId }, signal),
  });
  const dramas = results.data?.recommendations ?? [];

  async function share() {
    const url = new URL("/fusion", window.location.origin);
    if (loved) url.searchParams.set("loves", loved);
    else url.searchParams.set("friend", friend.id);
    url.searchParams.set("balance", String(balance));
    try {
      if (navigator.share) {
        await navigator.share({ title: "Watch together on SeoulMate", url: url.toString() });
        return;
      }
      await navigator.clipboard.writeText(url.toString());
      setNote("Link copied");
    } catch (reason) {
      // Closing the share window is not a fault.
      if (reason instanceof DOMException && reason.name === "AbortError") return;
      setNote("Copy this link: " + url.toString());
    }
  }

  return (
    <div className="shell screen">
      <h1>Watch together</h1>
      <p className="screen-note">Find a drama you will both like.</p>

      <div className="together-setup">
        <section>
          <h2>Your friend is a</h2>
          <div className="pill-wrap">
            {FRIENDS.map((item) => {
              const on = !loved && item.id === friend.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`choice-pill ${on ? "on" : ""}`}
                  aria-pressed={on}
                  onClick={() => {
                    setFriendId(item.id);
                    setLoved("");
                  }}
                >
                  {item.name}
                </button>
              );
            })}
          </div>
        </section>
        <div className="together-more">
          <div className="form-field">
            <label htmlFor="friend-drama">Or a drama they love</label>
            {loved ? (
              <div className="picked-drama">
                <strong>{loved}</strong>
                <button type="button" onClick={() => setLoved("")}>Remove</button>
              </div>
            ) : (
              <DramaPicker id="friend-drama" onPick={(drama) => setLoved(drama.Title)} />
            )}
          </div>
          <div className="form-field">
            <label htmlFor="balance">Whose taste counts more?</label>
            <input
              id="balance"
              type="range"
              min={10}
              max={90}
              step={5}
              value={balance}
              aria-valuetext={balance > 50 + LEAD ? "Mostly you" : balance < 50 - LEAD ? "Mostly your friend" : "Both the same"}
              onChange={(event) => setBalance(Number(event.target.value))}
            />
            <div className="together-ends" aria-hidden="true"><span>Your friend</span><span>You</span></div>
          </div>
        </div>
      </div>

      <section aria-labelledby="together-results">
        <div className="screen-head">
          <h2 id="together-results">You will both like</h2>
          <button type="button" className="outline-button" onClick={share}><Share2 size={18} aria-hidden="true" /> Share</button>
        </div>
        <p className="together-note" role="status">{note}</p>
        {results.isLoading ? (
          <DramaGridSkeleton count={8} />
        ) : results.isError ? (
          <div className="error-banner" role="alert">
            {limitMessage(results.error, "The dramas didn’t load.")}{" "}
            <button type="button" onClick={() => results.refetch()}>Try again</button>
          </div>
        ) : dramas.length === 0 ? (
          <p className="screen-note">Nothing found. Try another kind of friend.</p>
        ) : (
          <div className="drama-grid">
            {dramas.map((drama, index) => <DramaCard key={dramaKey(drama)} drama={drama} priority={index < 4} />)}
          </div>
        )}
      </section>
    </div>
  );
}

export default function TogetherPage() {
  return (
    // As tall as the screen, so the footer doesn't jump when the choices appear.
    <Suspense
      fallback={
        <div className="shell screen" style={{ minHeight: "100vh" }}>
          <h1>Watch together</h1>
          <p className="screen-note">Find a drama you will both like.</p>
        </div>
      }
    >
      <Together />
    </Suspense>
  );
}
