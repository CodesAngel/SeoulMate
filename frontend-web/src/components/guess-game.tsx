"use client";

import Link from "next/link";
import { useState, useSyncExternalStore } from "react";
import { PosterImage } from "@/components/poster-image";

type Card = { title: string; poster: string; href: string };
type Round = { answer: Card; choices: string[] };

const CHOICES = 3;
const never = () => () => undefined;

function shuffle<T>(items: T[]) {
  const mixed = [...items];
  for (let index = mixed.length - 1; index > 0; index -= 1) {
    const swap = Math.floor(Math.random() * (index + 1));
    [mixed[index], mixed[swap]] = [mixed[swap], mixed[index]];
  }
  return mixed;
}

/** Cards in random order; each one is asked once before any comes back. */
function roundAt(deck: Card[], turn: number): Round {
  const answer = deck[turn % deck.length];
  const others = shuffle(deck.filter((card) => card.title !== answer.title)).slice(0, CHOICES - 1);
  return { answer, choices: shuffle([answer, ...others]).map((card) => card.title) };
}

function Game({ cards }: { cards: Card[] }) {
  const [deck] = useState(() => shuffle(cards));
  const [turn, setTurn] = useState(0);
  const [round, setRound] = useState(() => roundAt(deck, 0));
  const [picked, setPicked] = useState("");
  const [streak, setStreak] = useState(0);
  const [best, setBest] = useState(0);
  const right = picked === round.answer.title;

  function pick(title: string) {
    if (picked) return;
    setPicked(title);
    const now = title === round.answer.title ? streak + 1 : 0;
    setStreak(now);
    setBest(Math.max(best, now));
  }

  function next() {
    setTurn(turn + 1);
    setRound(roundAt(deck, turn + 1));
    setPicked("");
  }

  return (
    <div className="guess">
      <div className={`guess-poster ${picked ? "shown" : ""}`}>
        <PosterImage key={round.answer.title} src={round.answer.poster} alt={picked ? `${round.answer.title} poster` : "Blurred drama poster"} sizes="280px" priority />
      </div>
      <div className="guess-side">
        <div className="guess-choices">
          {round.choices.map((title) => (
            <button
              key={title}
              type="button"
              className={picked && title === round.answer.title ? "right" : picked === title ? "wrong" : ""}
              aria-disabled={Boolean(picked)}
              onClick={() => pick(title)}
            >
              {title}
            </button>
          ))}
        </div>
        <p role="status">
          {!picked ? "Tap your answer." : right ? "Correct! " : `It was ${round.answer.title}. `}
          {picked && <Link href={round.answer.href}>See the drama</Link>}
        </p>
        <button type="button" className="primary-button" onClick={next}>{picked ? "Next poster" : "Skip"}</button>
        <p className="guess-score">In a row: <strong>{streak}</strong> · Best: <strong>{best}</strong></p>
      </div>
    </div>
  );
}

export function GuessGame({ cards }: { cards: Card[] }) {
  // The order is random, so the game only starts in the browser.
  const started = useSyncExternalStore(never, () => true, () => false);
  return (
    <div className="shell screen">
      <h1>Guess the drama</h1>
      {cards.length <= CHOICES ? (
        <p className="screen-note">The posters didn’t load. Please try again later.</p>
      ) : started ? (
        <Game cards={cards} />
      ) : (
        <div className="guess" aria-hidden="true"><div className="guess-poster" /></div>
      )}
    </div>
  );
}
