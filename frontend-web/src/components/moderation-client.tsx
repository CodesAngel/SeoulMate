"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Check, EyeOff, RotateCcw, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { HiddenNote, HideSheet, REPORT_REASONS, useAction } from "@/components/community-moderation";
import { formatRelativeTime } from "@/components/community-post-card";
import { CommunitySkeleton } from "@/components/community-skeleton";
import { ApiError, dismissCommunityReports, getModerationQueue, setCommunityItemHidden } from "@/lib/api";
import type { ModerationItem } from "@/lib/types";

const TABS = [
  { id: "open", label: "Reports", empty: "No open reports", note: "Everything has been looked at." },
  { id: "hidden", label: "Hidden", empty: "Nothing is hidden", note: "Posts and comments you hide go here." },
] as const;

export function ModerationClient() {
  const { user, loading, getAccessToken } = useAuth();
  const [tab, setTab] = useState<(typeof TABS)[number]>(TABS[0]);
  const list = useRef<HTMLDivElement>(null);
  const queue = useQuery({
    queryKey: ["moderation-queue", user?.id],
    queryFn: async ({ signal }) => {
      const token = await getAccessToken();
      if (!token) throw new Error("Your session has expired. Please sign in again.");
      return getModerationQueue(token, signal);
    },
    enabled: Boolean(user),
    staleTime: 0,
    retry: false,
  });
  const notAllowed = queue.error instanceof ApiError && queue.error.status === 403;

  if (!user || notAllowed) {
    return (
      <div className="shell screen screen-narrow">
        <h1>Moderation</h1>
        {loading ? (
          <p className="screen-note">One moment…</p>
        ) : (
          <>
            <p className="screen-note">
              This page is for moderators. Did you see something that doesn’t belong here? Use Report on that post or
              comment and a moderator will look at it.
            </p>
            {user ? (
              <Link href="/community" className="primary-button screen-button">Go to Community</Link>
            ) : (
              <Link href="/auth/login?returnUrl=%2Fcommunity%2Fmoderation" className="primary-button screen-button">Sign in</Link>
            )}
          </>
        )}
      </div>
    );
  }

  const items = queue.data?.[tab.id] ?? [];
  return (
    <div className="shell screen feed-screen">
      <Link href="/community" className="moderation-back"><ArrowLeft size={18} aria-hidden="true" /> Community</Link>
      <h1>Moderation</h1>
      <div className="pill-row" role="group" aria-label="Show">
        {TABS.map((choice) => (
          <button
            key={choice.id}
            type="button"
            className={`choice-pill ${tab === choice ? "on" : ""}`}
            aria-pressed={tab === choice}
            onClick={() => setTab(choice)}
          >
            {choice.label}{queue.data ? ` (${queue.data[choice.id].length})` : ""}
          </button>
        ))}
      </div>
      <div className="feed moderation-feed" ref={list} tabIndex={-1}>
        {queue.isPending ? (
          <CommunitySkeleton count={3} />
        ) : queue.isError ? (
          <div className="error-banner" role="alert">
            {queue.error.message}
            <button type="button" onClick={() => queue.refetch()} disabled={queue.isFetching}>Try again</button>
          </div>
        ) : items.length === 0 ? (
          <div className="empty-state">
            <ShieldCheck size={36} aria-hidden="true" />
            <h2>{tab.empty}</h2>
            <p>{tab.note}</p>
          </div>
        ) : (
          items.map((item) => (
            // A handled item leaves the list and its buttons with it, so the focus goes to the list.
            <QueueItem key={`${tab.id}-${item.id}`} item={item} onDone={() => list.current?.focus()} />
          ))
        )}
      </div>
    </div>
  );
}

function QueueItem({ item, onDone }: { item: ModerationItem; onDone: () => void }) {
  const { user } = useAuth();
  const { busy, error, run } = useAction();
  const [hiding, setHiding] = useState(false);
  const [showSpoiler, setShowSpoiler] = useState(false);
  const isComment = item.kind === "comments";

  return (
    <article className="feed-post" aria-labelledby={`queue-${item.id}`}>
      <div className="feed-by">
        <span className="post-author-avatar" aria-hidden="true">
          {item.author.avatar_url ? (
            /* eslint-disable-next-line @next/next/no-img-element */
            <img src={item.author.avatar_url} alt="" />
          ) : (
            <span className="post-avatar-fallback">{item.author.display_name.slice(0, 1).toUpperCase()}</span>
          )}
        </span>
        <p>
          <strong>{item.author.display_name}</strong> · <time dateTime={item.created_at}>{formatRelativeTime(item.created_at)}</time>
        </p>
      </div>
      <div className="feed-main">
        <div>
          <h2 id={`queue-${item.id}`} className={isComment ? "moderation-on" : undefined}>
            {isComment && "Comment on "}
            <Link href={`/community/${item.post_id}${isComment ? "#comments" : ""}`}>{item.title}</Link>
          </h2>
          {item.contains_spoilers && !showSpoiler ? (
            <button type="button" className="feed-spoiler" onClick={() => setShowSpoiler(true)}>Spoiler. Tap to show</button>
          ) : (
            <p className="moderation-text">{item.body}</p>
          )}
        </div>
      </div>

      {item.hidden_at ? (
        <HiddenNote isAuthor={item.author.user_id === user?.id} reason={item.hidden_reason} />
      ) : (
        <div className="report-list">
          <h3>{item.report_count === 1 ? "1 report" : `${item.report_count} reports`}</h3>
          <ul>
            {item.reports.map((report, index) => (
              <li key={index}>
                <strong>{REPORT_REASONS.find((reason) => reason.id === report.reason)?.label ?? "Something else"}</strong>
                {" · "}{formatRelativeTime(report.created_at)}
                {report.details && <p>{report.details}</p>}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="moderation-actions">
        {item.hidden_at ? (
          <button
            type="button"
            className="outline-button"
            disabled={busy}
            onClick={() => run((token) => setCommunityItemHidden(item.kind, item.id, false, null, token), onDone)}
          >
            <RotateCcw size={18} aria-hidden="true" /> Restore
          </button>
        ) : (
          <>
            <button type="button" className="outline-button" disabled={busy} onClick={() => setHiding(true)}>
              <EyeOff size={18} aria-hidden="true" /> Hide
            </button>
            <button
              type="button"
              className="outline-button"
              disabled={busy}
              onClick={() => run((token) => dismissCommunityReports(item.kind, item.id, token), onDone)}
            >
              <Check size={18} aria-hidden="true" /> Nothing wrong
            </button>
          </>
        )}
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
      {hiding && <HideSheet kind={item.kind} id={item.id} onClose={() => setHiding(false)} onDone={onDone} />}
    </article>
  );
}
