"use client";

import { ArrowLeftRight, ChevronRight, Link2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useApp } from "@/components/app-provider";
import { useAuth } from "@/components/auth-provider";
import { useCopy, whatsAppHref } from "@/components/clip";
import { DramaCard } from "@/components/drama-card";
import { getMyNote, saveMyNote } from "@/lib/api";
import { dramaHref, dramaKey, dramaSlug, hoursText } from "@/lib/drama";
import { absoluteUrl } from "@/lib/site";
import type { Drama } from "@/lib/types";

const NOTE_MAX = 1000;
const PACES = [1, 2, 4];
/** Used when the catalog doesn't know how long an episode is. */
const USUAL_MINUTES = 60;

function TimeToFinish({ drama, minutes }: { drama: Drama; minutes: number | null }) {
  const { watchlistEntries } = useApp();
  const [pace, setPace] = useState(2);
  const total = Number(drama.episodes) || 0;
  if (total < 2) return null;
  const entry = watchlistEntries.find((item) => item.drama.drama_id && item.drama.drama_id === drama.drama_id);
  const seen = entry?.status === "watching" || entry?.status === "paused" ? entry.episodes_watched ?? 0 : 0;
  const left = seen > 0 && seen < total ? total - seen : total;
  const days = Math.ceil(left / pace);
  return (
    <section className="finish-time" aria-labelledby="finish-time">
      <h2 id="finish-time">Time to finish</h2>
      <p aria-live="polite">
        {left < total ? `${left} episodes left, ` : ""}
        {hoursText(left * (minutes ?? USUAL_MINUTES))}. Done in <strong>{days} {days === 1 ? "day" : "days"}</strong>.
      </p>
      <div role="group" aria-label="Episodes a day">
        {PACES.map((count) => (
          <button key={count} type="button" aria-pressed={pace === count} onClick={() => setPace(count)}>{count} a day</button>
        ))}
      </div>
    </section>
  );
}

/** A note only its writer sees. Left out while it can't be loaded (an older server, or offline). */
function PrivateNote({ dramaId }: { dramaId: number }) {
  const { getAccessToken } = useAuth();
  const [saved, setSaved] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [state, setState] = useState<"" | "saving" | "saved" | "failed">("");

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const token = await getAccessToken();
        if (!token) return;
        const body = await getMyNote(token, dramaId, controller.signal);
        if (controller.signal.aborted) return;
        setSaved(body);
        setText(body);
      } catch {
        // Nothing to show.
      }
    })();
    return () => controller.abort();
  }, [dramaId, getAccessToken]);

  if (saved === null) return null;

  async function save() {
    setState("saving");
    try {
      const token = await getAccessToken();
      if (!token) throw new Error("Signed out");
      const body = await saveMyNote(token, dramaId, text);
      setSaved(body);
      setText(body);
      setState("saved");
    } catch {
      setState("failed");
    }
  }

  return (
    <section>
      <h2><label htmlFor="private-note">My private note</label></h2>
      <textarea
        id="private-note"
        className="text-input"
        rows={3}
        maxLength={NOTE_MAX}
        value={text}
        placeholder="Something to remember about this drama"
        onChange={(event) => {
          setText(event.target.value);
          setState("");
        }}
      />
      <div className="note-foot">
        <span role="status">
          {state === "failed" ? "Not saved. Please try again." : state === "saved" ? "Saved. Only you can see this." : "Only you can see this."}
        </span>
        {text.trim() !== saved && (
          <button type="button" className="outline-button" onClick={save} disabled={state === "saving"}>
            {state === "saving" ? "Saving…" : "Save note"}
          </button>
        )}
      </div>
    </section>
  );
}

export function DramaExtras({ drama, minutes }: { drama: Drama; minutes: number | null }) {
  const { user } = useAuth();
  const { copied, copy } = useCopy();
  const url = absoluteUrl(dramaHref(drama));
  const facts = [
    drama.rating_value ? `rated ${drama.rating_value}` : "",
    drama.episodes ? `${drama.episodes} episodes` : "",
  ].filter(Boolean).join(", ");
  return (
    <div className="drama-extras">
      <section>
        <h2>Tell a friend</h2>
        <div className="tell-friend">
          <a
            className="primary-button"
            href={whatsAppHref(`Watch ${drama.Title}${facts ? ` (${facts})` : ""}: ${url}`)}
            target="_blank"
            rel="noopener noreferrer"
          >
            WhatsApp
          </a>
          <button type="button" className="outline-button" onClick={() => copy(url)}>
            <Link2 size={18} aria-hidden="true" /> <span aria-live="polite">{copied ? "Link copied" : "Copy link"}</span>
          </button>
        </div>
        <Link href={`/compare?a=${dramaSlug(drama.Title, drama["Release Years"])}`} className="compare-link" rel="nofollow">
          <ArrowLeftRight size={20} aria-hidden="true" />
          <span><strong>Compare with another drama</strong><small>See two dramas side by side</small></span>
          <ChevronRight size={20} aria-hidden="true" />
        </Link>
      </section>
      <TimeToFinish drama={drama} minutes={minutes} />
      {user && drama.drama_id && <PrivateNote key={drama.drama_id} dramaId={drama.drama_id} />}
    </div>
  );
}

export type MoreWith = { name: string; slug: string; dramas: Drama[] };

/** Other dramas with the lead actor. */
export function MoreWithActor({ more }: { more: MoreWith }) {
  return (
    <section className="shell home-block" aria-labelledby="more-with">
      <div className="screen-head">
        <h2 id="more-with">More with {more.name}</h2>
        <Link className="text-link" href={`/people/${more.slug}`}>See all</Link>
      </div>
      <div className="airing-row">
        {more.dramas.map((drama) => <DramaCard key={dramaKey(drama)} drama={drama} />)}
      </div>
    </section>
  );
}
