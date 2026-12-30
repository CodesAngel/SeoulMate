"use client";

import { Bookmark, BookmarkCheck } from "lucide-react";
import Link from "next/link";
import { useState, useSyncExternalStore } from "react";
import { useApp } from "@/components/app-provider";
import { PosterImage } from "@/components/poster-image";
import { dayText, episodesOn, isAiring, koreanDay, type Show, type SoonShow } from "@/lib/calendar";
import { dramaHref } from "@/lib/drama";
import type { Drama } from "@/lib/types";

const never = () => () => undefined;
const WEEK = [0, 1, 2, 3, 4, 5, 6];
const DAY_POSTERS = 3;

/** One drama on one day. `drama` is missing for a drama that isn't in the catalog yet. */
type Item = { title: string; href: string; poster?: string | null; text: string; episode?: number; drama?: Drama };

function toItem(show: Show, text: string, episode?: number): Item {
  const { drama } = show;
  return { title: drama.Title, href: dramaHref(drama), poster: drama.poster_thumbnail_url, text, episode, drama };
}

function episodeItem(show: Show, day: number): Item | null {
  const found = episodesOn(show, day);
  if (!found) return null;
  if (!found.numbers) return toItem(show, found.last ? "Last episode" : "New episode");
  const [from, to] = found.numbers;
  const text = `${from === to ? `Episode ${to}` : `Episodes ${from}\u2013${to}`} of ${show.episodes}`;
  return toItem(show, found.last ? `${text}, the last one` : text, to);
}

function Poster({ src, sizes }: { src?: string | null; sizes: string }) {
  return src?.startsWith("https://image.tmdb.org/")
    // eslint-disable-next-line @next/next/no-img-element
    ? <img src={src} alt="" loading="lazy" />
    : <PosterImage src={src} alt="" sizes={sizes} />;
}

function Card({ item }: { item: Item }) {
  const { isSaved, toggleSaved } = useApp();
  const { drama } = item;
  const saved = Boolean(drama && isSaved(drama));
  const total = Number(drama?.episodes) || 0;
  return (
    <li>
      <Link href={item.href} className="calendar-poster" tabIndex={-1} aria-hidden="true">
        <Poster src={item.poster} sizes="(max-width: 780px) 92px, 180px" />
      </Link>
      <div>
        <h3><Link href={item.href}>{item.title}</Link></h3>
        {drama?.Genre && <p>{drama.Genre.split(", ").filter((genre) => genre !== "Drama").slice(0, 2).join(", ")}</p>}
        {item.episode && total > 0 && (
          <div className="calendar-bar" aria-hidden="true"><span style={{ width: `${(item.episode / total) * 100}%` }} /></div>
        )}
        <p>{item.text}</p>
        {drama && (
          <button
            type="button"
            className="calendar-save"
            aria-pressed={saved}
            aria-label={`${item.title}: on my list`}
            onClick={() => toggleSaved(drama)}
          >
            {saved ? <BookmarkCheck size={17} aria-hidden="true" /> : <Bookmark size={17} aria-hidden="true" />}
            {saved ? "On my list" : "Add to my list"}
          </button>
        )}
      </div>
    </li>
  );
}

/** `builtOn` is the day the page was made; the visitor's browser corrects it when the page is older. */
export function AiringCalendar({ shows, soon, builtOn }: { shows: Show[]; soon: SoonShow[]; builtOn: number }) {
  const { isSaved } = useApp();
  const today = useSyncExternalStore(never, () => koreanDay(Date.now()), () => builtOn);
  const [chosen, setChosen] = useState(0);
  const [onlyMine, setOnlyMine] = useState(false);

  const isMine = (item: Item) => Boolean(item.drama && isSaved(item.drama));
  const mineFirst = (items: Item[]) =>
    onlyMine ? items.filter(isMine) : [...items].sort((a, b) => Number(isMine(b)) - Number(isMine(a)));
  const week = WEEK.map((offset) => {
    const day = today + offset;
    const airing = shows.flatMap((show) => episodeItem(show, day) ?? []);
    // Skip the ones that are already there with their weekdays.
    const starting = soon
      .filter((item) => item.day === day && !airing.some(({ title }) => title === item.title))
      .map((item) => ({ ...item, text: "First episode" }));
    return { day, items: mineFirst([...airing, ...starting]) };
  });
  const { day, items } = week[chosen];
  const unknownDay = mineFirst(
    shows
      .filter((show) => !show.weekdays.length && isAiring(show, today))
      .map((show) => toItem(show, `Since ${dayText(show.start, { day: "numeric", month: "long" })}`)),
  );
  const coming = soon.filter((show) => show.day >= today + WEEK.length);

  return (
    <>
      <div className="calendar-head">
        <div>
          <h1>K-drama calendar</h1>
          <p className="screen-note">New episodes this week, on Korean dates.</p>
        </div>
        <button type="button" className="calendar-mine" role="switch" aria-checked={onlyMine} onClick={() => setOnlyMine(!onlyMine)}>
          <i aria-hidden="true" /> Only my list
        </button>
      </div>

      <div className="calendar-week" role="group" aria-label="Choose a day">
        {week.map(({ day, items }, offset) => (
          <button
            key={offset}
            type="button"
            className={`calendar-day${items.some(isMine) ? " has-mine" : ""}`}
            aria-pressed={offset === chosen}
            aria-label={`${dayText(day, { weekday: "long", day: "numeric", month: "long" })}, ${items.length} ${items.length === 1 ? "drama" : "dramas"}`}
            onClick={() => setChosen(offset)}
          >
            <span>{offset === 0 ? "Today" : dayText(day, { weekday: "short" })}</span>
            <strong>{dayText(day, { day: "numeric" })}</strong>
            {items.length > 0 && <small>{items.length}</small>}
            <span className="calendar-day-posters">
              {items.slice(0, DAY_POSTERS).map((item) => <span key={item.href}><Poster src={item.poster} sizes="34px" /></span>)}
            </span>
          </button>
        ))}
      </div>

      <section className="calendar-chosen" aria-labelledby="calendar-chosen">
        <div aria-live="polite">
          <h2 id="calendar-chosen">{chosen === 0 ? "Today" : chosen === 1 ? "Tomorrow" : dayText(day, { weekday: "long" })}</h2>
          <span>
            {dayText(day, { ...(chosen < 2 && { weekday: "long" }), day: "numeric", month: "long" })}
            {items.length > 0 && `, ${items.length} ${items.length === 1 ? "drama" : "dramas"}`}
          </span>
        </div>
        {items.length ? (
          <ul className="calendar-cards">{items.map((item) => <Card key={item.href} item={item} />)}</ul>
        ) : (
          <div className="calendar-none">
            {onlyMine
              ? <>Nothing from your list on this day. <button type="button" onClick={() => setOnlyMine(false)}>Show all dramas</button></>
              : "No new episodes on this day."}
          </div>
        )}
      </section>

      {unknownDay.length > 0 && (
        <section className="calendar-block" aria-labelledby="also-airing">
          <h2 id="also-airing">Also airing now</h2>
          <ul className="calendar-cards">{unknownDay.map((item) => <Card key={item.href} item={item} />)}</ul>
        </section>
      )}

      {coming.length > 0 && (
        <section className="calendar-block" aria-labelledby="coming-soon">
          <h2 id="coming-soon">Coming soon</h2>
          <ul className="calendar-soon">
            {coming.map((show) => (
              <li key={show.href}>
                <Link href={show.href}>
                  <span className="calendar-poster"><Poster src={show.poster} sizes="180px" /></span>
                  <time dateTime={new Date(show.day * 86_400_000).toISOString().slice(0, 10)}>{dayText(show.day, { day: "numeric", month: "short" })}</time>
                  <h3>{show.title}</h3>
                  <p>In {show.day - today} days</p>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      <p className="calendar-note">These are expected days. A channel sometimes skips a week or moves an episode.</p>
    </>
  );
}
