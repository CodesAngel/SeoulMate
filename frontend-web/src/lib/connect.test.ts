// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { type ConnectGraph, dramasByActor, pickPair, shortestPath } from "./connect.ts";

const drama = (title: string, cast: number[]) => ({ title, href: "", poster: null, cast });
// Ana - Bo - Cho - Dan in a row, Ana and Cho also share "Shortcut"; Eun is alone.
const graph: ConnectGraph = {
  people: ["Ana", "Bo", "Cho", "Dan", "Eun"],
  dramas: [drama("One", [0, 1]), drama("Two", [1, 2]), drama("Three", [2, 3]), drama("Shortcut", [0, 2]), drama("Solo", [4])],
};
const byActor = dramasByActor(graph);

test("finds the shortest way, with the drama of each step", () => {
  assert.deepEqual(shortestPath(graph, byActor, 0, 3), [{ drama: 3, to: 2 }, { drama: 2, to: 3 }]);
  assert.deepEqual(shortestPath(graph, byActor, 0, 0), []);
});

test("says when nothing links two actors", () => {
  assert.equal(shortestPath(graph, byActor, 0, 4), null);
});

test("a picked pair is 2 to 4 steps apart, and the same numbers give the same pair", () => {
  // Three more dramas each, so that everybody is busy enough.
  const people = ["A", "B", "C", "D"];
  const dramas = [[0, 1], [1, 2], [2, 3]].flatMap((cast) => Array.from({ length: 5 }, (_, i) => drama(`${cast}${i}`, cast)));
  const busy = { people, dramas };
  const numbers = () => {
    let seed = 7;
    return () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  };
  const pair = pickPair(busy, dramasByActor(busy), numbers());
  assert.ok(pair && Math.abs(pair[0] - pair[1]) >= 2);
  assert.deepEqual(pickPair(busy, dramasByActor(busy), numbers()), pair);
  assert.equal(pickPair(graph, byActor, numbers()), null); // nobody has five dramas
});
