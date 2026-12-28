"use client";

import { Cake } from "lucide-react";
import { useSyncExternalStore } from "react";
import type { TmdbPerson } from "@/lib/tmdb";

/** Days before a birthday that the page starts to mention it. */
const SOON = 14;
const DAY = 86_400_000;

type Day = { year: number; month: number; day: number };

function parse(date: string): Day {
  const [year, month, day] = date.split("-").map(Number);
  return { year, month, day };
}

const show = ({ year, month, day }: Day) =>
  new Date(Date.UTC(year, month - 1, day)).toLocaleDateString("en-GB", {
    day: "numeric", month: "long", year: "numeric", timeZone: "UTC",
  });

/** Age today and days until the next birthday. 29 February counts as 1 March in other years. */
export function birthdayFacts(born: Day, today: Day) {
  const now = Date.UTC(today.year, today.month - 1, today.day);
  const thisYear = Date.UTC(today.year, born.month - 1, born.day);
  const passed = now >= thisYear;
  const next = passed && now !== thisYear ? Date.UTC(today.year + 1, born.month - 1, born.day) : thisYear;
  return { age: today.year - born.year - (passed ? 0 : 1), daysUntil: Math.round((next - now) / DAY) };
}

const never = () => () => undefined;
function todayKey() {
  const now = new Date();
  return `${now.getFullYear()}-${now.getMonth() + 1}-${now.getDate()}`;
}

/** Birthday line. The page is cached for a week, so the age is worked out in the browser. */
export function PersonLife({ name, life }: { name: string; life: TmdbPerson }) {
  const today = useSyncExternalStore(never, todayKey, () => "");
  if (!life.birthday && !life.birthplace) return null;
  const born = life.birthday ? parse(life.birthday) : null;

  if (life.deathday) {
    return (
      <p className="person-life">
        {[born && `Born ${show(born)}`, `Died ${show(parse(life.deathday))}`, life.birthplace].filter(Boolean).join(" · ")}
      </p>
    );
  }

  const facts = born && today ? birthdayFacts(born, parse(today)) : null;
  return (
    <>
      <p className="person-life">
        {[born && `Born ${show(born)}${facts ? ` (age ${facts.age})` : ""}`, life.birthplace].filter(Boolean).join(" · ")}
      </p>
      {facts && facts.daysUntil <= SOON && (
        <p className="person-birthday">
          <Cake size={19} aria-hidden="true" />
          {facts.daysUntil === 0
            ? `It’s ${name}’s birthday today!`
            : `Birthday ${facts.daysUntil === 1 ? "tomorrow" : `in ${facts.daysUntil} days`}`}
        </p>
      )}
    </>
  );
}
