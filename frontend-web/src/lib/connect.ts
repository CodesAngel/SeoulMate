// "Connect two actors": actors are linked when they are in the same drama. No imports, so
// connect.test.ts runs with plain Node.

export type ConnectDrama = { title: string; href: string; poster: string | null; cast: number[] };
/** `cast` holds positions in `people`; dramas come most watched first. */
export type ConnectGraph = { people: string[]; dramas: ConnectDrama[] };
/** One step: from the actor before it, through a drama, to `to`. */
export type Step = { drama: number; to: number };

const DAILY_MIN_DRAMAS = 5;
/** They must be in one of this many most watched dramas, so that fans know them. */
const DAILY_KNOWN_DRAMAS = 200;
const DAILY_MIN_STEPS = 2;
const DAILY_MAX_STEPS = 4;

/** For each actor, the dramas they are in, most watched first. */
export function dramasByActor(graph: ConnectGraph) {
  const byActor: number[][] = graph.people.map(() => []);
  graph.dramas.forEach((drama, index) => drama.cast.forEach((actor) => byActor[actor].push(index)));
  return byActor;
}

/** The fewest steps between two actors, through well-known dramas where there is a choice; null when nothing links them. */
export function shortestPath(graph: ConnectGraph, byActor: number[][], from: number, to: number): Step[] | null {
  const cameBy = new Map<number, { step: Step; before: number } | null>([[from, null]]);
  const queue = [from];
  // The queue grows while it is read: a breadth-first search.
  for (const actor of queue) {
    if (actor === to) break;
    for (const drama of byActor[actor]) {
      for (const next of graph.dramas[drama].cast) {
        if (cameBy.has(next)) continue;
        cameBy.set(next, { step: { drama, to: next }, before: actor });
        queue.push(next);
      }
    }
  }
  if (!cameBy.has(to)) return null;
  const path: Step[] = [];
  for (let at = cameBy.get(to); at; at = cameBy.get(at.before)) path.unshift(at.step);
  return path;
}

/** Two busy actors who are 2 to 4 steps apart. `random` gives numbers from 0 up to 1. */
export function pickPair(graph: ConnectGraph, byActor: number[][], random: () => number): [number, number] | null {
  const busy = byActor.flatMap((dramas, actor) =>
    dramas.length >= DAILY_MIN_DRAMAS && dramas[0] < DAILY_KNOWN_DRAMAS ? [actor] : [],
  );
  if (busy.length < 2) return null;
  for (let attempt = 0; attempt < 50; attempt += 1) {
    const [from, to] = [0, 1].map(() => busy[Math.floor(random() * busy.length)]);
    const steps = shortestPath(graph, byActor, from, to)?.length ?? 0;
    if (steps >= DAILY_MIN_STEPS && steps <= DAILY_MAX_STEPS) return [from, to];
  }
  return null;
}
