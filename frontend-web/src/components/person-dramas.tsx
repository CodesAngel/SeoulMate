"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { useMemo, useState } from "react";
import { useApp } from "@/components/app-provider";
import { DramaCard } from "@/components/drama-card";
import { dramaHref, dramaKey, firstYear } from "@/lib/drama";
import type { PersonCredit, PersonRole } from "@/lib/people-server";

type Sort = "popular" | "newest" | "rating";

/** "Start here" skips little-known dramas when better-known ones exist. */
const START_MIN_WATCHERS = 5000;

function rating(credit: PersonCredit) {
  return Number(credit.drama.rating_value) || 0;
}

function year(credit: PersonCredit) {
  return Number(firstYear(credit.drama["Release Years"])) || 0;
}

function roleLabel(credit: PersonCredit) {
  const parts: string[] = [];
  if (credit.roles.includes("actor")) parts.push(credit.lead ? "Lead" : "Supporting");
  if (credit.roles.includes("director")) parts.push("Director");
  if (credit.roles.includes("screenwriter")) parts.push("Writer");
  return parts.join(" · ");
}

export function PersonDramas({
  name,
  role,
  credits,
}: {
  name: string;
  role: PersonRole;
  credits: PersonCredit[];
}) {
  const { getWatchStatus } = useApp();
  const [sort, setSort] = useState<Sort>("popular");
  const [leadOnly, setLeadOnly] = useState(false);

  const hasBothKinds =
    role === "actor" &&
    credits.some((credit) => credit.lead) &&
    credits.some((credit) => credit.roles.includes("actor") && !credit.lead);

  const watched = credits.filter((credit) => getWatchStatus(credit.drama) === "completed").length;

  // Their best-rated main work the visitor hasn't started (lead roles for actors).
  const startHere = useMemo(() => {
    const main = credits.filter((credit) => (role === "actor" ? credit.lead : credit.roles.includes(role)));
    const fresh = (main.length ? main : credits).filter((credit) => !getWatchStatus(credit.drama));
    const known = fresh.filter((credit) => (credit.drama.watchers ?? 0) >= START_MIN_WATCHERS);
    return [...(known.length ? known : fresh)].sort((a, b) => rating(b) - rating(a))[0];
  }, [credits, role, getWatchStatus]);

  const shown = useMemo(() => {
    const list = leadOnly ? credits.filter((credit) => credit.lead) : [...credits];
    if (sort === "newest") list.sort((a, b) => year(b) - year(a));
    if (sort === "rating") list.sort((a, b) => rating(b) - rating(a));
    return list;
  }, [credits, sort, leadOnly]);

  return (
    <>
      <section className="person-progress" aria-label="Your progress">
        {watched > 0 && (
          <div className="person-watched">
            <span>
              You&apos;ve watched <strong>{watched}</strong> of {credits.length}
            </span>
            <span className="person-bar" aria-hidden="true">
              <span style={{ width: `${(watched / credits.length) * 100}%` }} />
            </span>
          </div>
        )}
        {startHere && (
          <Link className="person-start" href={dramaHref(startHere.drama)}>
            <span className="eyebrow">{watched > 0 ? "Watch next" : "Start here"}</span>
            <strong>{startHere.drama.Title}</strong>
            {rating(startHere) > 0 && <span className="muted">★ {rating(startHere).toFixed(1)}</span>}
            <ArrowRight size={16} />
          </Link>
        )}
      </section>

      <section className="person-section" aria-labelledby="person-dramas-heading">
        <div className="person-dramas-head">
          <h2 id="person-dramas-heading">Dramas with {name}</h2>
          <div className="person-controls">
            {hasBothKinds && (
              <label className="person-lead-toggle">
                <input type="checkbox" checked={leadOnly} onChange={(e) => setLeadOnly(e.target.checked)} />
                Lead roles only
              </label>
            )}
            <select
              aria-label="Sort dramas"
              value={sort}
              onChange={(e) => setSort(e.target.value as Sort)}
            >
              <option value="popular">Most watched</option>
              <option value="newest">Newest</option>
              <option value="rating">Highest rated</option>
            </select>
          </div>
        </div>
        <div className="drama-grid person-grid">
          {shown.map((credit, index) => (
            <div key={dramaKey(credit.drama)} className="person-credit">
              <DramaCard drama={credit.drama} priority={index < 2} />
              <span className={`person-role ${credit.lead ? "is-lead" : ""}`}>{roleLabel(credit)}</span>
            </div>
          ))}
        </div>
      </section>
    </>
  );
}
