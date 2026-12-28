"use client";

import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useApp } from "@/components/app-provider";
import { PosterImage } from "@/components/poster-image";
import { ScoreButtons } from "@/components/score-buttons";
import type { Drama } from "@/lib/types";

/** Asks for a rating and saves it. Rating a drama also puts it under Watched. */
export function RateSheet({
  drama,
  onSaved,
  onClose,
}: {
  drama: Drama;
  onSaved?: () => void;
  onClose: () => void;
}) {
  const { getRating, saveRating } = useApp();
  const dialog = useRef<HTMLDialogElement>(null);
  const [picked, setPicked] = useState<number | null>(getRating(drama) ?? null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  async function save(score: number) {
    setPicked(score);
    setSaving(true);
    setError("");
    try {
      await saveRating(drama, score);
      onSaved?.();
      onClose();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save your rating.");
      setSaving(false);
    }
  }

  return (
    <dialog
      ref={dialog}
      className="save-sheet"
      aria-labelledby="rate-sheet-title"
      onClose={onClose}
      onClick={(event) => {
        if (event.target === dialog.current) onClose();
      }}
    >
      <div className="save-sheet-body">
        <div className="save-sheet-head">
          <span className="poster-frame">
            <PosterImage src={drama.poster_thumbnail_url ?? drama.Image} alt="" sizes="46px" />
          </span>
          <h2 id="rate-sheet-title">{drama.Title}</h2>
          <button type="button" className="save-sheet-close" aria-label="Close" onClick={onClose}>
            <X size={22} />
          </button>
        </div>
        <div className="rate-sheet-scores">
          <p>How much did you like it? 10 is best.</p>
          <ScoreButtons value={picked} onPick={save} disabled={saving} />
          {error && <p className="form-error" role="alert">{error}</p>}
        </div>
      </div>
    </dialog>
  );
}
