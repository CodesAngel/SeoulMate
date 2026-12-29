"use client";

import { ArrowLeft, ArrowRight, Clock, Search, UserRound } from "lucide-react";
import { useRouter } from "next/navigation";
import { type FormEvent, type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { PosterImage } from "@/components/poster-image";
import { getSuggestions } from "@/lib/api";
import { dramaHref, firstYear } from "@/lib/drama";
import { personPath } from "@/lib/people";
import { addRecentSearch, readRecentSearches } from "@/lib/recent-searches";
import type { Drama, Suggestions } from "@/lib/types";

type Choice = {
  key: string;
  group: string;
  label: string;
  detail: string;
  href: string;
  drama?: Drama;
  icon: "person" | "recent" | "drama";
};

const TYPING_PAUSE = 160;
const EMPTY: Suggestions = { dramas: [], people: [] };

function choicesFor(text: string, found: Suggestions, recent: string[]): Choice[] {
  const typed = text.trim().toLowerCase();
  const people = new Map(found.people.map((person) => [personPath(person.name), person]));
  return [
    ...[...people].map(([href, person]): Choice => ({
      key: `person:${href}`, group: "Actors and makers", label: person.name, detail: person.role, href, icon: "person",
    })),
    ...found.dramas.map((drama): Choice => ({
      key: `drama:${dramaHref(drama)}`,
      group: "Dramas",
      label: drama.Title,
      detail: [firstYear(drama["Release Years"]), drama.episodes ? `${drama.episodes} episodes` : ""].filter(Boolean).join(" · "),
      href: dramaHref(drama),
      drama,
      icon: "drama",
    })),
    ...recent
      .filter((search) => search.toLowerCase().includes(typed) && search.toLowerCase() !== typed)
      .slice(0, typed ? 2 : 6)
      .map((search): Choice => ({
        key: `recent:${search}`,
        group: "Your recent searches",
        label: search,
        detail: "",
        href: `/discover?q=${encodeURIComponent(search)}`,
        icon: "recent",
      })),
  ];
}

/** Search field with suggestions while typing. On phones it fills the screen once opened. */
export function SearchBox({
  value,
  onSearch,
  className = "",
  placeholder = "Try “a funny fantasy with found family”",
}: {
  /** The search now shown; the field follows it. */
  value: string;
  onSearch: (query: string) => void;
  className?: string;
  placeholder?: string;
}) {
  const router = useRouter();
  const listId = useId();
  const input = useRef<HTMLInputElement>(null);
  const box = useRef<HTMLFormElement>(null);
  const [text, setText] = useState(value);
  const [source, setSource] = useState(value);
  const [open, setOpen] = useState(false);
  const [found, setFound] = useState<Suggestions>(EMPTY);
  const [recent, setRecent] = useState<string[]>([]);
  const [active, setActive] = useState(-1);
  if (source !== value) {
    setSource(value);
    setText(value);
  }

  useEffect(() => {
    if (!open || !text.trim()) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      getSuggestions(text, controller.signal)
        .then((next) => {
          setFound(next);
          setActive(-1);
        })
        // Suggestions are an extra: without them (offline, or too many requests) the search still works.
        // The old ones go, because they belong to what was typed before.
        .catch(() => {
          if (!controller.signal.aborted) setFound(EMPTY);
        });
    }, TYPING_PAUSE);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [open, text]);

  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);

  const choices = open ? choicesFor(text, text.trim() ? found : EMPTY, recent) : [];

  function show() {
    if (open) return;
    setRecent(readRecentSearches());
    setOpen(true);
  }

  function close() {
    setOpen(false);
    setActive(-1);
    input.current?.blur();
  }

  function search(event: FormEvent) {
    event.preventDefault();
    const query = text.trim();
    if (!query) return;
    addRecentSearch(query);
    close();
    onSearch(query);
  }

  function pick(choice: Choice) {
    close();
    router.push(choice.href);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape") close();
    else if (event.key === "Enter" && choices[active]) {
      event.preventDefault();
      pick(choices[active]);
    } else if (choices.length && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      // -1 is the typed text itself, before the first suggestion.
      setActive((now) => ((now + 1 + step + choices.length + 1) % (choices.length + 1)) - 1);
    }
  }

  return (
    <form ref={box} className={`search-box ${open ? "open" : ""} ${className}`} onSubmit={search} role="search">
      <div className="search-field">
        <button type="button" className="search-back" aria-label="Close search" onClick={close}>
          <ArrowLeft size={22} />
        </button>
        <Search className="search-icon" size={20} aria-hidden="true" />
        <input
          ref={input}
          type="search"
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            show();
          }}
          onFocus={show}
          onClick={show}
          onKeyDown={onKeyDown}
          placeholder={placeholder}
          maxLength={200}
          autoComplete="off"
          role="combobox"
          aria-label="Search dramas"
          aria-expanded={choices.length > 0}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
        />
        <button type="submit" className="search-submit" aria-label="Search">
          <span>Search</span> <ArrowRight size={20} aria-hidden="true" />
        </button>
      </div>
      <div className="search-list" id={listId} role="listbox" aria-label="Suggestions" hidden={!choices.length}>
        {choices.map((choice, index) => (
          <div key={choice.key} role="presentation">
            {choice.group !== choices[index - 1]?.group && <p role="presentation">{choice.group}</p>}
            <div
              id={`${listId}-${index}`}
              role="option"
              aria-selected={index === active}
              className={index === active ? "active" : ""}
              // Keeps the field focused, so the list doesn't close before the click.
              onPointerDown={(event) => event.preventDefault()}
              onClick={() => pick(choice)}
            >
              <span className={`search-thumb ${choice.icon}`}>
                {choice.drama ? (
                  <PosterImage src={choice.drama.poster_thumbnail_url} alt="" sizes="40px" />
                ) : choice.icon === "person" ? (
                  <UserRound size={18} aria-hidden="true" />
                ) : (
                  <Clock size={18} aria-hidden="true" />
                )}
              </span>
              <span>
                <strong>{choice.label}</strong>
                {choice.detail && <small>{choice.detail}</small>}
              </span>
            </div>
          </div>
        ))}
      </div>
    </form>
  );
}
