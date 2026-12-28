// The visitor's last searches, kept in their own browser only.
const KEY = "seoulmate:searches";
const MAX = 8;

export function readRecentSearches(): string[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(saved) ? saved.filter((item) => typeof item === "string").slice(0, MAX) : [];
  } catch {
    return [];
  }
}

export function addRecentSearch(query: string) {
  const others = readRecentSearches().filter((item) => item.toLowerCase() !== query.toLowerCase());
  try {
    localStorage.setItem(KEY, JSON.stringify([query, ...others].slice(0, MAX)));
  } catch {
    // Storage is full or turned off: the search itself still works.
  }
}
