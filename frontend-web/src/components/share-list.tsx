"use client";

import { Link2, Share2, X } from "lucide-react";
import { useRef, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { useCopy, whatsAppHref } from "@/components/clip";
import { getMyListShare, shareMyList, stopSharingMyList } from "@/lib/api";
import { absoluteUrl } from "@/lib/site";
import type { ListShare } from "@/lib/types";

/** Button and sheet to make, copy and end the public link to My list. */
export function ShareList() {
  const { getAccessToken } = useAuth();
  const dialog = useRef<HTMLDialogElement>(null);
  const { copied, copy } = useCopy();
  const [share, setShare] = useState<ListShare | null>(null);
  const [showName, setShowName] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const url = share ? absoluteUrl(`/list/${share.id}`) : "";

  async function run(action: (token: string) => Promise<ListShare | null | void>) {
    setBusy(true);
    setError("");
    try {
      const token = await getAccessToken();
      if (!token) throw new Error("Your session has expired. Please sign in again.");
      const next = (await action(token)) ?? null;
      setShare(next);
      if (next) setShowName(next.show_name);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "That didn’t work. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button
        type="button"
        className="outline-button"
        onClick={() => {
          dialog.current?.showModal();
          void run((token) => getMyListShare(token));
        }}
      >
        <Share2 size={18} aria-hidden="true" /> Share
      </button>
      <dialog
        ref={dialog}
        className="save-sheet"
        aria-labelledby="share-list-title"
        onClick={(event) => {
          if (event.target === dialog.current) dialog.current?.close();
        }}
      >
        <div className="save-sheet-body">
          <div className="save-sheet-head">
            <h2 id="share-list-title">Share my list</h2>
            <button type="button" className="save-sheet-close" aria-label="Close" onClick={() => dialog.current?.close()}>
              <X size={22} />
            </button>
          </div>
          <div className="share-list">
            <p>
              Anyone with the link sees the dramas you are watching, plan to watch and have watched.
              Your ratings, notes and paused dramas stay private.
            </p>
            <label>
              <input
                type="checkbox"
                checked={showName}
                disabled={busy}
                onChange={(event) => {
                  setShowName(event.target.checked);
                  if (share) void run((token) => shareMyList(token, event.target.checked));
                }}
              />
              Show my name
            </label>
            {share ? (
              <>
                <div className="tell-friend">
                  <a className="primary-button" href={whatsAppHref(`My K-drama list: ${url}`)} target="_blank" rel="noopener noreferrer">
                    WhatsApp
                  </a>
                  <button type="button" className="outline-button" onClick={() => copy(url)}>
                    <Link2 size={18} aria-hidden="true" /> <span aria-live="polite">{copied ? "Link copied" : "Copy link"}</span>
                  </button>
                </div>
                <div className="share-list-foot">
                  <a href={url} target="_blank" rel="noopener noreferrer">See what they see</a>
                  <button type="button" disabled={busy} onClick={() => run(stopSharingMyList)}>Stop sharing</button>
                </div>
              </>
            ) : (
              <button type="button" className="primary-button" disabled={busy} onClick={() => run((token) => shareMyList(token, showName))}>
                {busy ? "One moment…" : "Make my link"}
              </button>
            )}
            {error && <p className="form-error" role="alert">{error}</p>}
          </div>
        </div>
      </dialog>
    </>
  );
}
