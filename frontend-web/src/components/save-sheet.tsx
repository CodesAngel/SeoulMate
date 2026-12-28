"use client";

import { Ban, Check, CircleSlash, Eye, Pause, Play, Trash2, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { PosterImage } from "@/components/poster-image";
import type { Drama, WatchStatus } from "@/lib/types";

const CHOICES = [
  { status: "planned", label: "Plan to watch", detail: "Save it for later", Icon: Eye },
  { status: "watching", label: "Watching", detail: "Keep track of episodes", Icon: Play },
  { status: "completed", label: "Watched", detail: "Rate it on its page to improve your picks", Icon: Check },
] as const;
const MORE_CHOICES = [
  { status: "paused", label: "Paused", detail: "Come back to it another time", Icon: Pause },
  { status: "dropped", label: "Stopped", detail: "You won’t finish it", Icon: CircleSlash },
] as const;

/** What to do with a drama: from its save button on touch screens, or from My list (`allPlaces`). */
export function SaveSheet({
  drama,
  status,
  signedIn,
  allPlaces = false,
  onStatus,
  onRemove,
  onHide,
  onClose,
}: {
  drama: Drama;
  /** Its place in the visitor's list, or undefined when it isn't saved. */
  status?: WatchStatus;
  signedIn: boolean;
  /** Also offer Paused and Stopped. */
  allPlaces?: boolean;
  onStatus: (status: WatchStatus) => void;
  onRemove: () => void;
  onHide?: () => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  const then = (action: () => void) => () => {
    action();
    onClose();
  };

  return (
    <dialog
      ref={dialog}
      className="save-sheet"
      aria-labelledby="save-sheet-title"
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
          <h2 id="save-sheet-title">{drama.Title}</h2>
          <button type="button" className="save-sheet-close" aria-label="Close" onClick={onClose}>
            <X size={22} />
          </button>
        </div>
        {[...CHOICES, ...(allPlaces ? MORE_CHOICES : [])].map(({ status: choice, label, detail, Icon }) => {
          const locked = !signedIn && choice !== "planned";
          return (
            <button
              key={choice}
              type="button"
              className={`save-choice ${status === choice ? "on" : ""}`}
              aria-pressed={status === choice}
              disabled={locked}
              onClick={then(() => onStatus(choice))}
            >
              <span><Icon size={19} aria-hidden="true" /></span>
              <span>
                <strong>{label}</strong>
                <small>{locked ? "Sign in to use this" : detail}</small>
              </span>
            </button>
          );
        })}
        <hr />
        {status && (
          <button type="button" className="save-choice" onClick={then(onRemove)}>
            <span><Trash2 size={19} aria-hidden="true" /></span>
            <span><strong>Remove from my list</strong></span>
          </button>
        )}
        {onHide && (
          <button type="button" className="save-choice" onClick={then(onHide)}>
            <span><Ban size={19} aria-hidden="true" /></span>
            <span>
              <strong>Not for me</strong>
              <small>Hide it from your results on this device</small>
            </span>
          </button>
        )}
      </div>
    </dialog>
  );
}
