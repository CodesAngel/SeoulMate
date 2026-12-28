"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useApp } from "@/components/app-provider";
import { DramaPicker } from "@/components/drama-picker";
import { PosterImage } from "@/components/poster-image";
import { dramaHref, dramaSlug, firstYear, hoursText } from "@/lib/drama";
import type { Drama } from "@/lib/types";

export type CompareSide = { drama: Drama; minutes: number | null };

const words = (value?: string) => (value ?? "").split(",").map((word) => word.trim()).filter(Boolean);
const slugOf = (side: CompareSide | null) => (side ? dramaSlug(side.drama.Title, side.drama["Release Years"]) : "");

function years(aired?: string) {
  const [start, end] = (aired ?? "").split(" - ").map((day) => firstYear(day));
  return start && end && start !== end ? `${start} to ${end}` : start ?? "Not known";
}

const ROWS: { label: string; show: (side: CompareSide) => string }[] = [
  { label: "Rating", show: ({ drama }) => (drama.rating_value ? Number(drama.rating_value).toFixed(1) : "Not rated yet") },
  {
    label: "Length",
    show: ({ drama, minutes }) => {
      const episodes = Number(drama.episodes) || 0;
      if (!episodes) return "Not known";
      return `${episodes} episodes${minutes ? `, ${hoursText(episodes * minutes)}` : ""}`;
    },
  },
  { label: "Year", show: ({ drama }) => years(drama["Release Years"]) },
  { label: "Story", show: ({ drama }) => words(drama.Genre).slice(0, 3).join(", ") || "Not known" },
  { label: "Leads", show: ({ drama }) => words(drama.Cast).slice(0, 2).join(", ") || "Not known" },
  { label: "Shown on", show: ({ drama }) => words(drama.Network)[0] ?? "Not known" },
];

export function CompareDramas({ left, right }: { left: CompareSide | null; right: CompareSide | null }) {
  const router = useRouter();
  const { isSaved, toggleSaved } = useApp();
  const sides = [left, right];

  function choose(index: number, drama: Drama | null) {
    const slugs = sides.map(slugOf);
    slugs[index] = drama ? dramaSlug(drama.Title, drama["Release Years"]) : "";
    const params = new URLSearchParams();
    if (slugs[0]) params.set("a", slugs[0]);
    if (slugs[1]) params.set("b", slugs[1]);
    router.replace(`/compare?${params}`, { scroll: false });
  }

  const shared =
    left && right
      ? words(left.drama.keywords).filter((tag) => words(right.drama.keywords).includes(tag)).slice(0, 5)
      : [];

  return (
    <div className="shell screen screen-narrow compare">
      <h1>Which one next?</h1>
      <div className="compare-pair">
        {sides.map((side, index) => (
          <div key={index}>
            {side ? (
              <>
                <Link href={dramaHref(side.drama)} className="compare-poster">
                  <PosterImage src={side.drama.poster_thumbnail_url ?? side.drama.Image} alt={`${side.drama.Title} poster`} sizes="(max-width: 780px) 45vw, 320px" priority />
                </Link>
                <h2><Link href={dramaHref(side.drama)}>{side.drama.Title}</Link></h2>
                <button type="button" className="compare-change" onClick={() => choose(index, null)}>Change</button>
              </>
            ) : (
              <div className="compare-empty">
                <label htmlFor={`compare-${index}`}>{index ? "Second drama" : "First drama"}</label>
                <DramaPicker id={`compare-${index}`} onPick={(drama) => choose(index, drama)} />
              </div>
            )}
          </div>
        ))}
      </div>
      {(left || right) && (
        <dl>
          {ROWS.map((row) => (
            <div key={row.label}>
              <dt>{row.label}</dt>
              {sides.map((side, index) => <dd key={index}>{side ? row.show(side) : ""}</dd>)}
            </div>
          ))}
        </dl>
      )}
      {shared.length > 0 && <p className="compare-shared"><strong>Both have:</strong> {shared.join(", ")}</p>}
      {left && right && (
        <div className="compare-pair">
          {[left, right].map(({ drama }) => {
            const saved = isSaved(drama);
            return (
              <button
                key={drama.Title}
                type="button"
                className={saved ? "outline-button" : "primary-button"}
                aria-label={saved ? `${drama.Title} is in your list` : `Pick ${drama.Title}`}
                disabled={saved}
                onClick={() => toggleSaved(drama)}
              >
                {saved ? "In my list" : "Pick this"}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
