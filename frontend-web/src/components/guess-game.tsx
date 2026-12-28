"use client";

import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { type CSSProperties, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { whatsAppHref } from "@/components/clip";
import { PosterImage } from "@/components/poster-image";
import { absoluteUrl } from "@/lib/site";

type Card = { title: string; poster: string; href: string };
type Round = { answer: Card; choices: string[] };

const ROUNDS = 10;
const CHOICES = 3;
/** From this score on there are balloons. */
const GOOD = 7;
const LOW = 3;
const BEST_KEY = "seoulmate:guess-best";
const never = () => () => undefined;

function shuffle<T>(items: T[]) {
  const mixed = [...items];
  for (let index = mixed.length - 1; index > 0; index -= 1) {
    const swap = Math.floor(Math.random() * (index + 1));
    [mixed[index], mixed[swap]] = [mixed[swap], mixed[index]];
  }
  return mixed;
}

/** The deck goes on from game to game, so a poster only comes back once all have been asked. */
function roundAt(deck: Card[], turn: number): Round {
  const answer = deck[turn % deck.length];
  const others = shuffle(deck.filter((card) => card.title !== answer.title)).slice(0, CHOICES - 1);
  return { answer, choices: shuffle([answer, ...others]).map((card) => card.title) };
}

function readBest() {
  try {
    return Number(localStorage.getItem(BEST_KEY)) || 0;
  } catch {
    return 0;
  }
}

// \u2011 is a hyphen that doesn't break: "K-drama" stays on one line.
function message(score: number, rounds: number) {
  if (score === rounds) return "Perfect! You’re a true K\u2011drama fan";
  if (score >= GOOD) return "Hurray! Great score";
  if (score > LOW) return "Nice try! You know your dramas";
  return "Time to watch more K\u2011dramas";
}

const COLORS = ["#F07AA3", "#F2C14E", "#7CC6B8", "#B79AE0", "#C63C6D"];
// Near the sides, so they don't fly through the score. [side, distance from it in %, width, seconds, wait]
const BALLOONS: ["left" | "right", number, number, number, number][] = [
  ["left", 2, 58, 3.6, 0], ["right", 4, 60, 3.9, 0.15], ["left", 11, 42, 4.2, 0.4], ["right", 13, 40, 4.4, 0.6],
  ["left", 6, 48, 4.0, 0.9], ["right", 1, 46, 4.1, 1.0], ["right", 9, 54, 3.8, 1.3], ["left", 14, 38, 4.3, 1.4],
  ["left", 1, 50, 4.0, 1.8], ["right", 6, 44, 4.2, 1.9], ["left", 9, 44, 3.9, 2.2], ["right", 12, 48, 4.0, 2.3],
];

/** Balloons (and confetti for a perfect score) that fly by once. Hidden when someone turned animations off. */
function Party({ confetti }: { confetti: boolean }) {
  return (
    <div className="party" aria-hidden="true">
      {BALLOONS.map(([side, distance, width, seconds, wait], index) => (
        <svg
          key={index}
          className="balloon"
          viewBox="0 0 60 130"
          style={{ [side]: `${distance}%`, width, color: COLORS[index % COLORS.length], animationDuration: `${seconds}s`, animationDelay: `${wait}s` }}
        >
          <path d="M30 2c16 0 27 12 27 29 0 18-14 34-27 38C17 65 3 49 3 31 3 14 14 2 30 2zM25 74l5-6 5 6z" fill="currentColor" />
          <path d="M30 74c-6 16 7 26 0 52" fill="none" stroke="#FFFFFF" strokeOpacity=".55" strokeWidth="1.5" />
          <ellipse cx="20" cy="22" rx="5" ry="9" fill="#FFFFFF" fillOpacity=".35" transform="rotate(20 20 22)" />
        </svg>
      ))}
      {confetti &&
        Array.from({ length: 36 }, (_, index) => (
          <i
            key={index}
            style={{
              left: `${(index * 37) % 100}%`,
              background: COLORS[index % COLORS.length],
              animationDuration: `${3 + (index % 5) * 0.4}s`,
              animationDelay: `${(index % 9) * 0.22}s`,
            } as CSSProperties}
          />
        ))}
    </div>
  );
}

function Result({
  score,
  rounds,
  best,
  missed,
  onAgain,
}: {
  score: number;
  rounds: number;
  best: number;
  missed: Card[];
  onAgain: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    window.scrollTo({ top: 0 });
    heading.current?.focus({ preventScroll: true });
  }, []);
  return (
    <div className="game-result">
      {score >= GOOD && <Party confetti={score === rounds} />}
      <div className="game-result-body">
        <div className="game-score">
          <h1 ref={heading} tabIndex={-1}>{message(score, rounds)}</h1>
          <p><strong>{score}</strong> of {rounds}</p>
          {best > 0 && <small>{score >= best ? "Your best score" : `Your best: ${best}`}</small>}
        </div>
        {missed.length > 0 && (
          <section aria-labelledby="game-missed">
            <h2 id="game-missed">{missed.length > 1 ? "You missed these. Watch one tonight?" : "You missed this one. Watch it tonight?"}</h2>
            <ul>
              {missed.map((card) => (
                <li key={card.title}>
                  <Link href={card.href}>
                    <span><PosterImage src={card.poster} alt="" sizes="104px" /></span>
                    {card.title}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}
        {score <= LOW && (
          <Link href="/lists/new-to-k-dramas" className="game-guide">
            New to K-dramas? Start here <ChevronRight size={20} aria-hidden="true" />
          </Link>
        )}
        <div className="game-buttons">
          <button type="button" className="primary-button" onClick={onAgain}>Play again</button>
          <a
            href={whatsAppHref(`I got ${score} of ${rounds} in Guess the K-drama. Can you beat me? ${absoluteUrl("/play")}`)}
            target="_blank"
            rel="noopener noreferrer"
          >
            Share my score on WhatsApp
          </a>
        </div>
      </div>
    </div>
  );
}

function Game({ cards }: { cards: Card[] }) {
  const rounds = Math.min(ROUNDS, cards.length);
  const [deck] = useState(() => shuffle(cards));
  const [turn, setTurn] = useState(0); // over all games
  const [at, setAt] = useState(0); // in this game; `rounds` = finished
  const [round, setRound] = useState(() => roundAt(deck, 0));
  const [picked, setPicked] = useState("");
  const [missed, setMissed] = useState<Card[]>([]);
  const [best, setBest] = useState(readBest);
  const { answer } = round;
  const last = at === rounds - 1;

  function pick(title: string) {
    if (picked) return;
    setPicked(title);
    if (title !== answer.title) setMissed([...missed, answer]);
  }

  function next() {
    const nowMissed = picked ? missed : [...missed, answer]; // a skipped poster is a missed one
    if (last) {
      const score = rounds - nowMissed.length;
      if (score > best) {
        setBest(score);
        try {
          localStorage.setItem(BEST_KEY, String(score));
        } catch {
          // Private browsing: the best score lasts until the page closes.
        }
      }
    }
    setMissed(nowMissed);
    setAt(at + 1);
    setTurn(turn + 1);
    setRound(roundAt(deck, turn + 1));
    setPicked("");
  }

  if (at >= rounds) {
    return (
      <Result
        score={rounds - missed.length}
        rounds={rounds}
        best={best}
        missed={missed}
        onAgain={() => {
          setAt(0);
          setMissed([]);
        }}
      />
    );
  }

  return (
    <div className="shell screen">
      <div className="screen-head game-head">
        <h1>Guess the drama</h1>
        <strong>{at + 1} of {rounds}</strong>
      </div>
      <div className="game-progress" aria-hidden="true">
        <span style={{ width: `${((at + (picked ? 1 : 0)) / rounds) * 100}%` }} />
      </div>
      <div className="guess">
        <div className={`guess-poster ${picked ? "shown" : ""}`}>
          <PosterImage key={answer.title} src={answer.poster} alt={picked ? `${answer.title} poster` : "Blurred drama poster"} sizes="280px" priority />
        </div>
        <div className="guess-side">
          <div className="guess-choices">
            {round.choices.map((title) => (
              <button
                key={title}
                type="button"
                className={picked && title === answer.title ? "right" : picked === title ? "wrong" : ""}
                aria-disabled={Boolean(picked)}
                onClick={() => pick(title)}
              >
                {title}
              </button>
            ))}
          </div>
          <div className="guess-foot">
            <p role="status">{!picked ? "" : picked === answer.title ? "Correct!" : `It was ${answer.title}`}</p>
            <button type="button" className={picked ? "primary-button" : "outline-button"} onClick={next}>
              {!picked ? "Skip" : last ? "See my score" : "Next"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

export function GuessGame({ cards }: { cards: Card[] }) {
  // The order is random, so the game only starts in the browser.
  const started = useSyncExternalStore(never, () => true, () => false);
  if (started && cards.length > CHOICES) return <Game cards={cards} />;
  return (
    <div className="shell screen">
      <h1>Guess the drama</h1>
      {cards.length <= CHOICES ? (
        <p className="screen-note">The posters didn’t load. Please try again later.</p>
      ) : (
        <div className="guess" aria-hidden="true"><div className="guess-poster" /></div>
      )}
    </div>
  );
}
