import assert from "node:assert/strict";
import { test } from "node:test";
import { episodesOn, isAiring, koreanDay, lastDay, weekdayOf } from "./calendar.ts";

const day = (text: string) => Date.parse(`${text}T00:00:00Z`) / 86_400_000;
const show = (start: string, end: string | null, weekdays: number[], episodes: number) =>
  ({ start: day(start), end: end ? day(end) : null, weekdays, episodes });

test("the day changes at midnight in Korea", () => {
  assert.equal(koreanDay(Date.parse("2026-12-30T14:59:00Z")), day("2026-12-30"));
  assert.equal(koreanDay(Date.parse("2026-12-30T15:00:00Z")), day("2026-12-31"));
  assert.equal(weekdayOf(day("2026-12-30")), 3);
});

test("episode numbers follow the air days", () => {
  const gift = show("2026-12-05", "2027-01-10", [0, 6], 12);
  assert.deepEqual(episodesOn(gift, day("2026-12-05")), { numbers: [1, 1], last: false });
  assert.deepEqual(episodesOn(gift, day("2027-01-10")), { numbers: [12, 12], last: true });
  assert.equal(episodesOn(gift, day("2027-01-08")), null);
  assert.equal(episodesOn(gift, day("2027-01-16")), null);
  assert.deepEqual(episodesOn(show("2026-12-04", "2026-12-18", [5], 6), day("2026-12-11")), { numbers: [3, 4], last: false });
});

test("no number when the episodes don't fit the days", () => {
  assert.deepEqual(episodesOn(show("2026-11-25", "2027-01-07", [3, 4], 12), day("2026-12-30")), { last: false });
});

test("a drama without an end date stops after its episodes", () => {
  const ended = show("2026-04-14", null, [2], 16);
  assert.equal(lastDay(ended), day("2026-07-28"));
  assert.equal(isAiring(ended, day("2026-12-30")), false);
  assert.equal(isAiring(show("2026-12-05", null, [0, 6], 14), day("2026-12-30")), true);
  assert.equal(isAiring(show("2026-12-05", null, [], 14), day("2026-12-30")), true);
});
