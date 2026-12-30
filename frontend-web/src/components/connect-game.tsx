"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type FormEvent, useMemo, useState } from "react";
import { whatsAppHref } from "@/components/clip";
import { PosterImage } from "@/components/poster-image";
import { type ConnectGraph, dramasByActor, pickPair, shortestPath, type Step } from "@/lib/connect";
import { seededRandom } from "@/lib/daily-picks";
import { personPath } from "@/lib/people";
import { absoluteUrl } from "@/lib/site";

const steps = (count: number) => `${count} ${count === 1 ? "step" : "steps"}`;

async function loadGraph(): Promise<ConnectGraph> {
  const response = await fetch("/connect/graph.json");
  if (!response.ok) throw new Error(`The actors didn't load (${response.status})`);
  return response.json();
}

/** Actor, drama, actor, drama ... drawn as one row per step. */
function Chain({ graph, from, path }: { graph: ConnectGraph; from: number; path: Step[] }) {
  return (
    <ol className="connect-chain">
      <li><Link href={personPath(graph.people[from])}>{graph.people[from]}</Link></li>
      {path.map((step, index) => {
        const drama = graph.dramas[step.drama];
        return (
          <li key={index}>
            <span className="connect-poster"><PosterImage src={drama.poster} alt="" sizes="60px" /></span>
            <span>
              <small>in <Link href={drama.href}>{drama.title}</Link> with</small>
              <Link href={personPath(graph.people[step.to])}>{graph.people[step.to]}</Link>
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function Game({ graph }: { graph: ConnectGraph }) {
  const byActor = useMemo(() => dramasByActor(graph), [graph]);
  // The same pair for everybody, new at midnight UTC.
  const [daily] = useState(() => {
    const day = new Date().toISOString().slice(0, 10);
    return pickPair(graph, byActor, seededRandom(`connect|${day}`));
  });
  const [pair, setPair] = useState(daily);
  const [path, setPath] = useState<Step[]>([]);
  const [drama, setDrama] = useState("");
  const [gaveUp, setGaveUp] = useState(false);
  const [names, setNames] = useState(["", ""]);
  const [problem, setProblem] = useState("");
  const best = useMemo(() => pair && shortestPath(graph, byActor, pair[0], pair[1]), [graph, byActor, pair]);

  function start(next: [number, number] | null) {
    setPair(next);
    setPath([]);
    setDrama("");
    setGaveUp(false);
    setProblem("");
  }

  function startOwn(event: FormEvent) {
    event.preventDefault();
    const found = names.map((name) => graph.people.findIndex((person) => person.toLowerCase() === name.trim().toLowerCase()));
    const missing = found.indexOf(-1);
    if (missing >= 0) return setProblem(`We don’t have “${names[missing].trim()}” in this game. Pick a name from the list.`);
    if (found[0] === found[1]) return setProblem("Pick two different actors.");
    if (!shortestPath(graph, byActor, found[0], found[1])) return setProblem("Nothing links these two actors.");
    start([found[0], found[1]]);
    window.scrollTo({ top: 0 });
  }

  if (!pair || !best) return <p className="screen-note">There is no puzzle right now. Please try again later.</p>;

  const [from, to] = pair;
  const at = path.at(-1)?.to ?? from;
  const solved = at === to;
  const isDaily = pair === daily;
  const name = (actor: number) => graph.people[actor];
  const result =
    path.length === best.length
      ? `Solved in ${steps(path.length)}. That is the shortest way!`
      : `Solved in ${steps(path.length)}. The shortest way is ${steps(best.length)}.`;

  return (
    <>
      <section className="connect-goal" aria-labelledby="connect-goal">
        <p>{isDaily ? "Today’s pair" : "Your pair"} · shortest way: {steps(best.length)}</p>
        <h2 id="connect-goal">{name(from)} <span aria-label="to">→</span> {name(to)}</h2>
      </section>

      <Chain graph={graph} from={from} path={gaveUp ? best : path} />
      <p className="connect-result" role="status">{gaveUp ? "This is one of the shortest ways." : solved ? result : ""}</p>

      {!solved && !gaveUp && (
        <div className="connect-pick">
          <div className="form-field">
            <label htmlFor="connect-drama">A drama with {name(at)}</label>
            <select id="connect-drama" className="text-input" value={drama} onChange={(event) => setDrama(event.target.value)}>
              <option value="">Choose a drama</option>
              {byActor[at].map((index) => <option key={index} value={index}>{graph.dramas[index].title}</option>)}
            </select>
          </div>
          <div className="form-field">
            <label htmlFor="connect-person">Who is in it with them?</label>
            <select
              id="connect-person"
              className="text-input"
              value=""
              disabled={!drama}
              onChange={(event) => {
                setPath([...path, { drama: Number(drama), to: Number(event.target.value) }]);
                setDrama("");
              }}
            >
              <option value="">Choose an actor</option>
              {drama && graph.dramas[Number(drama)].cast.filter((actor) => actor !== at).map((actor) => (
                <option key={actor} value={actor}>{name(actor)}</option>
              ))}
            </select>
          </div>
        </div>
      )}

      <div className="connect-buttons">
        {solved && !gaveUp && (
          <a
            className="primary-button"
            href={whatsAppHref(`I linked ${name(from)} and ${name(to)} in ${steps(path.length)}. Can you? ${absoluteUrl("/connect")}`)}
            target="_blank"
            rel="noopener noreferrer"
          >
            Share on WhatsApp
          </a>
        )}
        {path.length > 0 && !gaveUp && !solved && (
          <button type="button" className="outline-button" onClick={() => { setPath(path.slice(0, -1)); setDrama(""); }}>Undo last step</button>
        )}
        {!solved && !gaveUp && (
          <button type="button" className="outline-button" onClick={() => setGaveUp(true)}>Show me a way</button>
        )}
        {(solved || gaveUp) && (
          <button type="button" className="outline-button" onClick={() => start(pair)}>Try this pair again</button>
        )}
        <button type="button" className="outline-button" onClick={() => start(pickPair(graph, byActor, Math.random))}>Another pair</button>
        {!isDaily && <button type="button" className="outline-button" onClick={() => start(daily)}>Today’s pair</button>}
      </div>

      <form className="connect-own" onSubmit={startOwn}>
        <h2>Choose the two actors yourself</h2>
        <div className="connect-pick">
          {["From", "To"].map((label, index) => (
            <div className="form-field" key={label}>
              <label htmlFor={`connect-${label}`}>{label}</label>
              <input
                id={`connect-${label}`}
                className="text-input"
                list="connect-people"
                autoComplete="off"
                required
                value={names[index]}
                onChange={(event) => setNames(names.map((value, position) => (position === index ? event.target.value : value)))}
              />
            </div>
          ))}
        </div>
        <datalist id="connect-people">{graph.people.map((person) => <option key={person} value={person} />)}</datalist>
        <p role="alert">{problem}</p>
        <button type="submit" className="outline-button">Play this pair</button>
      </form>
    </>
  );
}

export function ConnectGame() {
  const graph = useQuery({ queryKey: ["connect-graph"], queryFn: loadGraph, staleTime: Infinity });
  if (graph.isError) {
    return (
      <div className="error-banner" role="alert">
        The actors didn’t load. <button type="button" onClick={() => graph.refetch()}>Try again</button>
      </div>
    );
  }
  // As tall as the game, so the footer doesn't jump.
  if (!graph.data) return <div className="connect-loading" role="status" aria-label="Loading the actors" />;
  return <Game graph={graph.data} />;
}
