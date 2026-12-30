// When episodes come out. Days are whole numbers (days since 1 January 1970) in Korean time.
import type { Drama } from "@/lib/types";

const DAY = 86_400_000;
const KOREA = 9 * 3_600_000;

export type Show = { drama: Drama; start: number; end: number | null; weekdays: number[]; episodes: number };
export type SoonShow = { title: string; day: number; href: string; poster: string | null };

export const koreanDay = (time: number) => Math.floor((time + KOREA) / DAY);
/** 0 = Sunday; 1 January 1970 was a Thursday. */
export const weekdayOf = (day: number) => (day + 4) % 7;
export const dayText = (day: number, options: Intl.DateTimeFormatOptions) =>
  new Date(day * DAY).toLocaleDateString("en-GB", { ...options, timeZone: "UTC" });

function airDaysUntil({ start, weekdays }: Pick<Show, "start" | "weekdays">, last: number) {
  let count = 0;
  for (let day = start; day <= last; day += 1) if (weekdays.includes(weekdayOf(day))) count += 1;
  return count;
}

/** The last day, or a guess of one episode per air day when it isn't known. Null when there is nothing to go on. */
export function lastDay({ start, end, weekdays, episodes }: Omit<Show, "drama">) {
  if (end !== null) return end;
  if (!weekdays.length || !episodes) return null;
  let left = episodes;
  let day = start;
  for (; ; day += 1) if (weekdays.includes(weekdayOf(day)) && (left -= 1) <= 0) return day;
}

export function isAiring(show: Omit<Show, "drama">, today: number) {
  const last = lastDay(show);
  return show.start <= today && (last === null || last >= today);
}

/**
 * What comes out on a day: null for nothing. The numbers are only given when the end date is known and
 * the episodes divide evenly over the air days; otherwise a week off or a double episode would make them wrong.
 */
export function episodesOn(show: Omit<Show, "drama">, day: number): { numbers?: [number, number]; last: boolean } | null {
  const final = lastDay(show);
  if (day < show.start || (final !== null && day > final) || !show.weekdays.includes(weekdayOf(day))) return null;
  const last = day === show.end;
  const perDay = show.end === null ? 0 : show.episodes / airDaysUntil(show, show.end);
  if (!perDay || !Number.isInteger(perDay)) return { last };
  const to = airDaysUntil(show, day) * perDay;
  return { numbers: [to - perDay + 1, to], last };
}
