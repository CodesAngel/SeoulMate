"use client";

import { useQuery } from "@tanstack/react-query";
import { BookOpen, Clock, Film, type LucideIcon, MessageCircle, Star, Trophy } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { getMyWatchStats } from "@/lib/api";
import type { WatchStats } from "@/lib/types";
import { hoursAsDays } from "@/lib/wrapped";

type Badge = { title: string; Icon: LucideIcon; have: number; need: number };

function badgesFor(stats: WatchStats): Badge[] {
  const genre = stats.top_genre;
  return [
    { title: "10 dramas finished", Icon: Trophy, have: stats.finished, need: 10 },
    { title: "100 hours watched", Icon: Clock, have: stats.hours, need: 100 },
    { title: genre ? `${genre.name} fan` : "Genre fan", Icon: Film, have: genre?.count ?? 0, need: 5 },
    { title: "10 ratings given", Icon: Star, have: stats.ratings, need: 10 },
    { title: "First review", Icon: MessageCircle, have: stats.reviews, need: 1 },
    { title: "A long one: 30 episodes", Icon: BookOpen, have: stats.longest_finished, need: 30 },
  ];
}

/** Hours watched and badges. Left out while the numbers can't be loaded. */
export function WatchLife() {
  const { user, getAccessToken } = useAuth();
  const { data: stats } = useQuery({
    queryKey: ["watch-stats", user?.id],
    enabled: Boolean(user),
    retry: false,
    queryFn: async ({ signal }) => {
      const token = await getAccessToken();
      if (!token) throw new Error("Signed out");
      return getMyWatchStats(token, signal);
    },
  });
  if (!stats) return null;
  return (
    <>
      <section className="watch-hours" aria-label="Hours watched">
        <strong>{stats.hours} {stats.hours === 1 ? "hour" : "hours"}</strong>
        <p>
          {stats.hours >= 24
            ? `of K-dramas. That is ${hoursAsDays(stats.hours)}.`
            : stats.hours
              ? "of K-dramas so far."
              : "Mark episodes in My list and your hours add up here."}
        </p>
      </section>
      <section aria-labelledby="badges">
        <h2 id="badges">Badges</h2>
        <ul className="badges">
          {badgesFor(stats).map(({ title, Icon, have, need }) => {
            const earned = have >= need;
            return (
              <li key={title} className={earned ? "earned" : ""}>
                <span><Icon size={28} aria-hidden="true" /></span>
                <strong>{title}</strong>
                <small>{earned ? "Earned" : need === 1 ? "Not yet" : `${have} of ${need}`}</small>
              </li>
            );
          })}
        </ul>
      </section>
    </>
  );
}
