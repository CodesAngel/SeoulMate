"use client";

/** Rating from 1 to 10, as ten buttons that are easy to tap. */
export function ScoreButtons({
  value,
  onPick,
  disabled = false,
}: {
  value?: number | null;
  onPick: (score: number) => void;
  disabled?: boolean;
}) {
  return (
    <div className="score-buttons" role="group" aria-label="Rating out of 10">
      {Array.from({ length: 10 }, (_, index) => index + 1).map((score) => (
        <button
          key={score}
          type="button"
          className={value === score ? "on" : ""}
          aria-pressed={value === score}
          disabled={disabled}
          onClick={() => onPick(score)}
        >
          {score}
        </button>
      ))}
    </div>
  );
}
