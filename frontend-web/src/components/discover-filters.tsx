"use client";

import { SlidersHorizontal, X } from "lucide-react";
import { useRef, useState } from "react";

/** Filter name in the page URL -> its chosen value ("" when off). */
export type FilterValues = Record<string, string>;

type Option = { value: string; label: string };
type Filter = { key: string; label: string; any: string; options: Option[] };

const same = (values: string[]): Option[] => values.map((value) => ({ value, label: value }));
const FIRST_YEAR = 2000;
const thisYear = new Date().getFullYear();
const years = Array.from({ length: thisYear - FIRST_YEAR + 1 }, (_, index) => String(thisYear - index));

const FILTERS: Filter[] = [
  {
    key: "genre",
    label: "Genre",
    any: "Any genre",
    options: same([
      "Romance", "Comedy", "Thriller", "Mystery", "Fantasy", "Historical", "Action", "Family", "Medical", "Law",
    ]),
  },
  {
    key: "rating",
    label: "Rating",
    any: "Any rating",
    options: ["7", "8", "8.5", "9"].map((value) => ({ value, label: `${Number(value).toFixed(1)}+` })),
  },
  { key: "year", label: "Year", any: "Any year", options: same(years) },
  {
    key: "network",
    label: "Network",
    any: "Any network",
    options: [
      ...same(["tvN", "SBS", "KBS2", "MBC"]),
      { value: "jTBC", label: "JTBC" },
      ...same(["Netflix", "OCN", "TVING", "Disney+", "ENA"]),
    ],
  },
  {
    key: "length",
    label: "Length",
    any: "Any length",
    options: [
      { value: "1-8", label: "Up to 8 episodes" },
      { value: "1-12", label: "Up to 12 episodes" },
      { value: "13-16", label: "13 to 16 episodes" },
      { value: "17-", label: "17 or more episodes" },
    ],
  },
  {
    key: "from",
    label: "Based on",
    any: "Any story",
    options: [
      { value: "webtoon", label: "From a webtoon" },
      { value: "novel", label: "From a novel" },
      { value: "true story", label: "True story" },
    ],
  },
];

export const FILTER_KEYS = [...FILTERS.map((filter) => filter.key), "completed"];

/** "13-16" -> the shortest and longest length to ask the API for. */
export function lengthRange(length: string) {
  const [low, high] = length.split("-").map(Number);
  return { minEpisodes: low > 1 ? low : undefined, maxEpisodes: high || undefined };
}

export function DiscoverFilters({
  values,
  onChange,
}: {
  values: FilterValues;
  onChange: (values: FilterValues) => void;
}) {
  const sheet = useRef<HTMLDialogElement>(null);
  // The phone sheet collects choices and applies them together.
  const [draft, setDraft] = useState(values);
  const active = FILTER_KEYS.filter((key) => values[key]).length;
  const toggleDraft = (key: string, value: string) =>
    setDraft({ ...draft, [key]: draft[key] === value ? "" : value });

  return (
    <>
      <div className="choice-row" role="group" aria-label="Filters">
        {FILTERS.map((filter) => (
          <select
            key={filter.key}
            className={`choice-pill ${values[filter.key] ? "on" : ""}`}
            aria-label={filter.label}
            value={values[filter.key]}
            onChange={(event) => onChange({ ...values, [filter.key]: event.target.value })}
          >
            <option value="">{values[filter.key] ? filter.any : filter.label}</option>
            {filter.options.map((option) => (
              <option key={option.value} value={option.value}>{option.label}</option>
            ))}
          </select>
        ))}
        <button
          type="button"
          className={`choice-pill ${values.completed ? "on" : ""}`}
          aria-pressed={Boolean(values.completed)}
          onClick={() => onChange({ ...values, completed: values.completed ? "" : "1" })}
        >
          Completed
        </button>
        {active > 0 && (
          <button type="button" className="filter-clear" onClick={() => onChange({})}>
            Clear filters
          </button>
        )}
      </div>

      <button
        type="button"
        className="filter-open choice-pill"
        onClick={() => {
          setDraft(values);
          sheet.current?.showModal();
        }}
      >
        <SlidersHorizontal size={17} aria-hidden="true" /> Filters{active > 0 && ` (${active})`}
      </button>

      {FILTERS.concat({ key: "completed", label: "", any: "", options: [{ value: "1", label: "Completed" }] })
        .filter((filter) => values[filter.key])
        .map((filter) => {
          const label = filter.options.find((option) => option.value === values[filter.key])?.label ?? values[filter.key];
          return (
            <button
              key={filter.key}
              type="button"
              className="filter-tag choice-pill on"
              aria-label={`Remove filter: ${label}`}
              onClick={() => onChange({ ...values, [filter.key]: "" })}
            >
              {label} <X size={16} aria-hidden="true" />
            </button>
          );
        })}

      <dialog ref={sheet} className="filter-sheet" aria-labelledby="filter-sheet-title">
        <div className="filter-sheet-head">
          <h2 id="filter-sheet-title">Filters</h2>
          <button type="button" aria-label="Close filters" onClick={() => sheet.current?.close()}>
            <X size={22} />
          </button>
        </div>
        <div className="filter-sheet-body">
          {FILTERS.map((filter) => (
            <fieldset key={filter.key}>
              <legend>{filter.label}</legend>
              {filter.key === "year" ? (
                <select
                  className="choice-pill"
                  aria-label={filter.label}
                  value={draft.year ?? ""}
                  onChange={(event) => setDraft({ ...draft, year: event.target.value })}
                >
                  <option value="">{filter.any}</option>
                  {filter.options.map((option) => (
                    <option key={option.value} value={option.value}>{option.label}</option>
                  ))}
                </select>
              ) : (
                filter.options.map((option) => (
                  <button
                    key={option.value}
                    type="button"
                    className={`choice-pill ${draft[filter.key] === option.value ? "on" : ""}`}
                    aria-pressed={draft[filter.key] === option.value}
                    onClick={() => toggleDraft(filter.key, option.value)}
                  >
                    {option.label}
                  </button>
                ))
              )}
            </fieldset>
          ))}
          <fieldset>
            <legend>Only show</legend>
            <button
              type="button"
              className={`choice-pill ${draft.completed ? "on" : ""}`}
              aria-pressed={Boolean(draft.completed)}
              onClick={() => toggleDraft("completed", "1")}
            >
              Completed
            </button>
          </fieldset>
        </div>
        <div className="filter-sheet-foot">
          <button type="button" className="secondary-button" onClick={() => setDraft({})}>Clear</button>
          <button
            type="button"
            className="primary-button"
            onClick={() => {
              onChange(draft);
              sheet.current?.close();
            }}
          >
            Show results
          </button>
        </div>
      </dialog>
    </>
  );
}
