"use client";

import { BookmarkCheck } from "lucide-react";
import Link from "next/link";
import { useSyncExternalStore } from "react";
import { useApp } from "@/components/app-provider";
import { PosterImage } from "@/components/poster-image";
import { dayText, episodesOn, isAiring, koreanDay, type Show, type SoonShow } from "@/lib/calendar";
import { dramaHref, dramaKey } from "@/lib/drama";

const never = () => () => undefined;
const WEEK = [0, 1, 2, 3, 4, 5, 6];

function episodeText({ numbers, last }: { numbers?: [number, number]; last: boolean }) {
  if (last) return "Last episode";
  if (!numbers) return "New episode";
  return numbers[0] === numbers[1] ? `Episode ${numbers[0]}` : `Episodes ${numbers[0]}\u2013${numbers[1]}`;
}

function ShowRow({ show, detail }: { show: Show; detail: string }) {
  const { isSaved } = useApp();
  const { drama } = show;
  return (
    <li>
      <span className="calendar-poster"><PosterImage src={drama.poster_thumbnail_url} alt="" sizes="60px" /></span>
      <span>
        <Link href={dramaHref(drama)}>{drama.Title}</Link>
        <small>{detail}</small>
        {isSaved(drama) && <small className="calendar-mine"><BookmarkCheck size={16} aria-hidden="true" /> On my list</small>}
      </span>
    </li>
  );
}

/** A drama that hasn't started: ours, or one only TMDB has. */
function SoonRow({ show, detail }: { show: SoonShow; detail: string }) {
  return (
    <li>
      <span className="calendar-poster">
        {show.poster?.startsWith("https://image.tmdb.org/")
          // eslint-disable-next-line @next/next/no-img-element
          ? <img src={show.poster} alt="" width={60} height={90} loading="lazy" />
          : <PosterImage src={show.poster} alt="" sizes="60px" />}
      </span>
      <span>
        {show.href.startsWith("/")
          ? <Link href={show.href}>{show.title}</Link>
          : <a href={show.href} target="_blank" rel="noopener noreferrer" aria-label={`${show.title} on TMDB`}>{show.title}</a>}
        <small>{detail}</small>
      </span>
    </li>
  );
}

/** `builtOn` is the day the page was made; the visitor's browser corrects it when the page is older. */
export function AiringCalendar({ shows, soon, builtOn }: { shows: Show[]; soon: SoonShow[]; builtOn: number }) {
  const today = useSyncExternalStore(never, () => koreanDay(Date.now()), () => builtOn);
  const unknownDay = shows.filter((show) => !show.weekdays.length && isAiring(show, today));
  const coming = soon.filter((show) => show.day >= today + WEEK.length);

  return (
    <>
      <div className="calendar-week">
        {WEEK.map((offset) => {
          const day = today + offset;
          const airing = shows.flatMap((show) => {
            const episodes = episodesOn(show, day);
            return episodes ? [{ show, detail: episodeText(episodes) }] : [];
          });
          // Skip the ones we already list with their weekdays.
          const starting = soon.filter((item) => item.day === day && !airing.some(({ show }) => show.drama.Title === item.title));
          return (
            <section key={offset} aria-labelledby={`day-${offset}`}>
              <h2 id={`day-${offset}`}>
                {offset === 0 ? "Today" : offset === 1 ? "Tomorrow" : dayText(day, { weekday: "long" })}
                <small>{dayText(day, { ...(offset < 2 && { weekday: "long" }), day: "numeric", month: "long" })}</small>
              </h2>
              {airing.length + starting.length ? (
                <ul className="calendar-list">
                  {airing.map(({ show, detail }) => <ShowRow key={dramaKey(show.drama)} show={show} detail={detail} />)}
                  {starting.map((show) => <SoonRow key={show.href} show={show} detail="First episode" />)}
                </ul>
              ) : (
                <p>No new episodes</p>
              )}
            </section>
          );
        })}
      </div>

      {unknownDay.length > 0 && (
        <section className="calendar-block" aria-labelledby="also-airing">
          <h2 id="also-airing">Also airing now</h2>
          <ul className="calendar-list">
            {unknownDay.map((show) => (
              <ShowRow key={dramaKey(show.drama)} show={show} detail={`Since ${dayText(show.start, { day: "numeric", month: "long" })}`} />
            ))}
          </ul>
        </section>
      )}

      <section className="calendar-block" aria-labelledby="coming-soon">
        <h2 id="coming-soon">Coming soon</h2>
        {coming.length ? (
          <ul className="calendar-list">
            {coming.map((show) => (
              <SoonRow key={show.href} show={show} detail={`Starts ${dayText(show.day, { weekday: "long", day: "numeric", month: "long" })}`} />
            ))}
          </ul>
        ) : (
          <p>No later start dates are known yet.</p>
        )}
      </section>
    </>
  );
}
