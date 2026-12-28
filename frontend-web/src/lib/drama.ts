import type { Drama } from "@/lib/types";

export function dramaKey(drama: Drama) {
  return `${drama.image_id || drama.Title}::${drama["Release Years"] || ""}`;
}

// Same rule as slug_part() in scripts/import_catalog.py.
export function slugify(value: string) {
  const ascii = value.normalize("NFKD").replace(/[^\x00-\x7F]/g, "");
  return ascii.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "drama";
}

/** First year in an aired range such as "Dec 14, 2019 - Feb 16, 2020". */
export function firstYear(aired?: string | null) {
  return aired?.match(/\b(?:19|20)\d{2}\b/)?.[0];
}

/** "crash-landing-on-you-2019"; the year keeps remakes with the same title apart. */
export function dramaSlug(title: string, aired?: string | null) {
  const year = firstYear(aired);
  return year ? `${slugify(title)}-${year}` : slugify(title);
}

export function dramaPath(title: string, aired?: string | null) {
  return `/drama/${dramaSlug(title, aired)}`;
}

export function dramaHref(drama: Drama) {
  return dramaPath(drama.Title, drama["Release Years"]);
}

/** First and last day of "Dec 5, 2026 - Jan 10, 2027" as UTC times; null where unknown ("?"). */
export function airedDates(aired?: string | null) {
  const [start, end] = (aired ?? "").split(" - ").map((day) => {
    const time = /^[A-Z][a-z]{2} \d{1,2}, \d{4}$/.test(day.trim()) ? Date.parse(`${day.trim()} UTC`) : NaN;
    return Number.isNaN(time) ? null : time;
  });
  return { start: start ?? null, end: end ?? null };
}

/** "about 19 hours", "45 minutes" */
export function hoursText(minutes: number) {
  if (minutes < 90) return `${Math.round(minutes)} minutes`;
  return `about ${Math.round(minutes / 60)} hours`;
}
