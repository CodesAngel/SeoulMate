"use client";

import Image from "next/image";
import { useSyncExternalStore, useState } from "react";
import type { TmdbWatch } from "@/lib/tmdb";

const KEY = "seoulmate:country";
const KINDS = { stream: "With subscription", free: "Free", ads: "Free with ads", rent: "Rent", buy: "Buy" } as const;

/** The country picked before, else the one in the browser's language ("en-PK"). */
function visitorCountry() {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved) return saved;
  } catch {
    // Storage is turned off.
  }
  for (const language of navigator.languages ?? [navigator.language]) {
    const region = new Intl.Locale(language).region;
    if (region) return region;
  }
  return "US";
}

const never = () => () => undefined;

/** Streaming services by country, from TMDB (whose data comes from JustWatch). */
export function WhereToWatch({ watch, title }: { watch: TmdbWatch; title: string }) {
  // The page is cached for everyone, so the country is only known in the browser.
  const detected = useSyncExternalStore(never, visitorCountry, () => "");
  const [picked, setPicked] = useState("");
  const country = picked || detected;
  if (!country) return <section className="where-to-watch" aria-hidden="true" />;

  const names = new Intl.DisplayNames(["en"], { type: "region" });
  const nameOf = (code: string) => names.of(code) ?? code;
  const codes = [...new Set([country, ...Object.keys(watch)])].sort((a, b) => nameOf(a).localeCompare(nameOf(b)));
  const here = watch[country];

  return (
    <section className="where-to-watch" aria-labelledby="where-heading">
      <div className="where-head">
        <h2 id="where-heading">Where to watch</h2>
        <select
          className="choice-pill"
          aria-label="Country"
          value={country}
          onChange={(event) => {
            setPicked(event.target.value);
            try {
              localStorage.setItem(KEY, event.target.value);
            } catch {
              // Storage is turned off: the choice lasts for this page.
            }
          }}
        >
          {codes.map((code) => <option key={code} value={code}>{nameOf(code)}</option>)}
        </select>
      </div>
      {here ? (
        <ul>
          {here.services.map((service) => (
            <li key={service.name}>
              <strong>{service.name}</strong>
              <span>{service.kinds.map((kind) => KINDS[kind]).join(", ")}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p>No service is listed for {title} in {nameOf(country)}. Try another country.</p>
      )}
      <p className="where-credit">
        {here?.link && (
          <a href={here.link} target="_blank" rel="noopener noreferrer">See the links on TMDB</a>
        )}
        <span>
          Data from JustWatch through{" "}
          {/* Official TMDB logo, unmodified (TMDB attribution rules). */}
          <Image src="/tmdb-logo.svg" alt="TMDB" width={78} height={10} unoptimized style={{ width: "auto", height: 9 }} />
        </span>
      </p>
    </section>
  );
}
