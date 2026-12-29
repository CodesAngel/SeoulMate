"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { EyeOff, Flag, RotateCcw, X } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { getIsModerator, reportCommunityItem, setCommunityItemHidden } from "@/lib/api";
import type { CommunityKind, ReportReason } from "@/lib/types";

export const REPORT_REASONS: { id: ReportReason; label: string }[] = [
  { id: "spam", label: "Spam or advertising" },
  { id: "abuse", label: "Rude or hurtful" },
  { id: "spoiler", label: "Spoiler without a warning" },
  { id: "other", label: "Something else" },
];

const nameOf = (kind: CommunityKind) => (kind === "posts" ? "post" : "comment");

/** Whether to show the moderator controls. Asked once per visit; the API checks every action itself. */
export function useIsModerator() {
  const { user, getAccessToken } = useAuth();
  const { data } = useQuery({
    queryKey: ["moderator", user?.id],
    queryFn: async ({ signal }) => {
      const token = await getAccessToken();
      return token ? getIsModerator(token, signal) : false;
    },
    enabled: Boolean(user),
    staleTime: Infinity,
    gcTime: Infinity,
    retry: false,
  });
  return Boolean(user) && data === true;
}

/** Sends a signed-in action, and keeps what the button needs: busy and the error text. */
export function useAction() {
  const { getAccessToken } = useAuth();
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(action: (token: string) => Promise<unknown>, after?: () => void) {
    setBusy(true);
    setError("");
    try {
      const token = await getAccessToken();
      if (!token) throw new Error("Your session has expired. Please sign in again.");
      await action(token);
      // The same post can be on several pages, so all of them load again.
      await Promise.all(
        ["community-feed", "community-post", "community-comments", "moderation-queue"].map((key) =>
          queryClient.invalidateQueries({ queryKey: [key] }),
        ),
      );
      after?.();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "That didn’t work. Please try again.");
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, run };
}

// Closing the dialog itself, not only removing it, gives the focus back to the button that opened it.
const sheetOf = (element: Element) => element.closest("dialog");

function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      className="save-sheet"
      aria-labelledby="moderation-sheet-title"
      onClose={onClose}
      onClick={(event) => {
        if (event.target === dialog.current) dialog.current?.close();
      }}
    >
      <div className="save-sheet-body">
        <div className="save-sheet-head">
          <h2 id="moderation-sheet-title">{title}</h2>
          <button type="button" className="save-sheet-close" aria-label="Close" onClick={() => dialog.current?.close()}>
            <X size={22} />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

/** Asks what is wrong with a post or comment and tells the moderators. */
export function ReportSheet({ kind, id, onClose }: { kind: CommunityKind; id: string; onClose: () => void }) {
  const { busy, error, run } = useAction();
  const [reason, setReason] = useState<ReportReason | null>(null);
  const [details, setDetails] = useState("");
  const [sent, setSent] = useState(false);

  function send(event: FormEvent) {
    event.preventDefault();
    if (!reason) return;
    void run((token) => reportCommunityItem(kind, id, { reason, details: details.trim() || null }, token), () => setSent(true));
  }

  return (
    <Sheet title={`Report this ${nameOf(kind)}`} onClose={onClose}>
      {sent ? (
        <div className="sheet-form">
          <p role="status">Thank you. A moderator will look at it.</p>
          <button
            type="button"
            className="primary-button"
            autoFocus
            onClick={(event) => sheetOf(event.currentTarget)?.close()}
          >
            Done
          </button>
        </div>
      ) : (
        <form className="sheet-form" onSubmit={send}>
          <fieldset>
            <legend>What is wrong with it?</legend>
            {REPORT_REASONS.map((choice) => (
              <label key={choice.id}>
                <input
                  type="radio"
                  name="reason"
                  required
                  checked={reason === choice.id}
                  onChange={() => setReason(choice.id)}
                />
                {choice.label}
              </label>
            ))}
          </fieldset>
          <div className="form-field">
            <label htmlFor="report-details">Anything to add? (optional)</label>
            <textarea
              id="report-details"
              className="text-input"
              rows={3}
              maxLength={500}
              value={details}
              onChange={(event) => setDetails(event.target.value)}
            />
          </div>
          <p>The author doesn’t see who reported it.</p>
          {error && <p className="form-error" role="alert">{error}</p>}
          <button type="submit" className="primary-button" disabled={busy}>
            {busy ? "Sending…" : "Send report"}
          </button>
        </form>
      )}
    </Sheet>
  );
}

/** For moderators: asks for a reason and hides a post or comment. */
export function HideSheet({
  kind,
  id,
  onClose,
  onDone,
}: {
  kind: CommunityKind;
  id: string;
  onClose: () => void;
  onDone?: () => void;
}) {
  const { busy, error, run } = useAction();
  const [reason, setReason] = useState("");
  return (
    <Sheet title={`Hide this ${nameOf(kind)}`} onClose={onClose}>
      <form
        className="sheet-form"
        onSubmit={(event) => {
          event.preventDefault();
          const sheet = sheetOf(event.currentTarget);
          void run((token) => setCommunityItemHidden(kind, id, true, reason.trim() || null, token), () => {
            sheet?.close();
            onDone?.();
          });
        }}
      >
        <p>Only its author and moderators can still see it. You can put it back later.</p>
        <div className="form-field">
          <label htmlFor="hide-reason">Why? The author sees this. (optional)</label>
          <input
            id="hide-reason"
            className="text-input"
            maxLength={200}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
        </div>
        {error && <p className="form-error" role="alert">{error}</p>}
        <button type="submit" className="primary-button" disabled={busy}>{busy ? "Hiding…" : "Hide it"}</button>
      </form>
    </Sheet>
  );
}

/** Opens the report sheet, or sends a signed-out visitor to sign in first. */
export function useReport() {
  const { user } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const [reporting, setReporting] = useState(false);
  return {
    reporting,
    openReport: () => {
      if (user) setReporting(true);
      else router.push(`/auth/login?returnUrl=${encodeURIComponent(pathname)}`);
    },
    closeReport: () => setReporting(false),
  };
}

/** "Report" on what somebody else wrote, and Hide or Restore for moderators. */
export function ModerationActions({
  kind,
  id,
  isAuthor,
  isHidden,
}: {
  kind: CommunityKind;
  id: string;
  isAuthor: boolean;
  isHidden: boolean;
}) {
  const isModerator = useIsModerator();
  const { reporting, openReport, closeReport } = useReport();
  const { busy, error, run } = useAction();
  const [hiding, setHiding] = useState(false);
  if (isAuthor) return null;

  return (
    <>
      {!isHidden && (
        <button type="button" className="comment-action-btn" aria-label={`Report this ${nameOf(kind)}`} onClick={openReport}>
          <Flag size={14} aria-hidden="true" /> Report
        </button>
      )}
      {isModerator && !isHidden && (
        <button type="button" className="comment-action-btn" aria-label={`Hide this ${nameOf(kind)}`} onClick={() => setHiding(true)}>
          <EyeOff size={14} aria-hidden="true" /> Hide
        </button>
      )}
      {isModerator && isHidden && (
        <button
          type="button"
          className="comment-action-btn"
          aria-label={`Restore this ${nameOf(kind)}`}
          disabled={busy}
          onClick={() => run((token) => setCommunityItemHidden(kind, id, false, null, token))}
        >
          <RotateCcw size={14} aria-hidden="true" /> {busy ? "Restoring…" : "Restore"}
        </button>
      )}
      {error && <span className="form-error" role="alert">{error}</span>}
      {reporting && <ReportSheet kind={kind} id={id} onClose={closeReport} />}
      {hiding && <HideSheet kind={kind} id={id} onClose={() => setHiding(false)} />}
    </>
  );
}

/** Tells the author and moderators why nobody else sees it. */
export function HiddenNote({ isAuthor, reason }: { isAuthor: boolean; reason?: string | null }) {
  return (
    <div className="moderated-note">
      <EyeOff size={18} aria-hidden="true" />
      <p>
        <strong>Hidden by a moderator.</strong>{" "}
        {isAuthor ? "Only you and moderators can see it." : "Only its author and moderators can see it."}
        {reason && <span>Reason: {reason}</span>}
      </p>
    </div>
  );
}
