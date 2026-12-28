"use client";

import { useEffect, useState } from "react";
import { PosterImage } from "@/components/poster-image";
import { searchDramas } from "@/lib/api";
import { firstYear } from "@/lib/drama";
import type { Drama } from "@/lib/types";

const TYPING_PAUSE = 250;

/** Field that finds one drama in the catalog. */
export function DramaPicker({
  id,
  placeholder = "Search a drama",
  onPick,
}: {
  id: string;
  placeholder?: string;
  onPick: (drama: Drama) => void;
}) {
  const [text, setText] = useState("");
  const [found, setFound] = useState<{ query: string; dramas: Drama[] }>({ query: "", dramas: [] });
  const query = text.trim();

  useEffect(() => {
    if (!query) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      searchDramas({ query, topN: 5 }, controller.signal)
        .then((response) => setFound({ query, dramas: response.recommendations }))
        .catch(() => {
          if (!controller.signal.aborted) setFound({ query, dramas: [] });
        });
    }, TYPING_PAUSE);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query]);

  const done = Boolean(query) && found.query === query;
  return (
    <div className="drama-picker">
      <input
        id={id}
        type="search"
        className="text-input"
        value={text}
        placeholder={placeholder}
        autoComplete="off"
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          // Enter would send the form around this field.
          if (event.key === "Enter") event.preventDefault();
        }}
      />
      {query && (
        <ul className="drama-picker-list" aria-label="Dramas found" aria-busy={!done}>
          {done && !found.dramas.length && <li className="drama-picker-none">No drama found</li>}
          {(done ? found.dramas : []).map((drama) => (
            <li key={drama.drama_id ?? drama.Title}>
              <button
                type="button"
                onClick={() => {
                  setText("");
                  onPick(drama);
                }}
              >
                <span className="drama-picker-poster">
                  <PosterImage src={drama.poster_thumbnail_url ?? drama.Image} alt="" sizes="36px" />
                </span>
                <span>
                  <strong>{drama.Title}</strong>
                  <small>{firstYear(drama["Release Years"])}</small>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
