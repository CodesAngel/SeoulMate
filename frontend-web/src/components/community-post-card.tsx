"use client";

import Link from "next/link";
import { Edit3, EyeOff, Flag, MessageCircle, MoreHorizontal, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { dramaPath } from "@/lib/drama";
import type { CommunityPost } from "@/lib/types";
import { HideSheet, ReportSheet, useIsModerator, useReport } from "@/components/community-moderation";
import { ReactionButton } from "@/components/reaction-button";
import { PosterImage } from "@/components/poster-image";

interface CommunityPostCardProps {
  post: CommunityPost;
  onDelete?: (postId: string) => Promise<void>;
}

const ago = (count: number, unit: string) => `${count} ${unit}${count === 1 ? "" : "s"} ago`;

export function formatRelativeTime(dateStr: string): string {
  try {
    const diffMs = Date.now() - new Date(dateStr).getTime();
    const diffSec = Math.floor(diffMs / 1000);
    const diffMin = Math.floor(diffSec / 60);
    const diffHour = Math.floor(diffMin / 60);
    const diffDay = Math.floor(diffHour / 24);

    if (diffDay > 0) return ago(diffDay, "day");
    if (diffHour > 0) return ago(diffHour, "hour");
    if (diffMin > 0) return ago(diffMin, "minute");
    return "just now";
  } catch {
    return "recently";
  }
}

export function CommunityPostCard({ post, onDelete }: CommunityPostCardProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [showSpoiler, setShowSpoiler] = useState(false);
  const [hiding, setHiding] = useState(false);
  const isModerator = useIsModerator();
  const { reporting, openReport, closeReport } = useReport();
  const menu = useRef<HTMLDivElement>(null);
  const menuButton = useRef<HTMLButtonElement>(null);

  // A click or the Tab key outside the menu closes it.
  useEffect(() => {
    if (!menuOpen) return;
    const closeOutside = (event: Event) => {
      if (event.target instanceof Node && !menu.current?.contains(event.target)) setMenuOpen(false);
    };
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("focusin", closeOutside);
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      document.removeEventListener("focusin", closeOutside);
    };
  }, [menuOpen]);

  function choose(action: () => void) {
    // The menu item disappears, so the dialog gives the focus back to the button.
    menuButton.current?.focus();
    setMenuOpen(false);
    action();
  }

  const exactTime = new Date(post.created_at).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });

  const typeLabel =
    post.post_type === "review"
      ? post.rating ? `Review, ${post.rating} out of 10` : "Review"
      : post.post_type === "recommendation"
        ? "Recommendation"
        : "";

  async function handleDelete() {
    if (!onDelete) return;
    setIsDeleting(true);
    try {
      await onDelete(post.id);
    } catch {
      setIsDeleting(false);
      setConfirmDelete(false);
    }
  }

  return (
    <article className="feed-post" aria-labelledby={`post-title-${post.id}`}>
      <div className="feed-by">
        <span className="post-author-avatar" aria-hidden="true">
          {post.author.avatar_url ? (
            /* eslint-disable-next-line @next/next/no-img-element */
            <img src={post.author.avatar_url} alt="" />
          ) : (
            <span className="post-avatar-fallback">{post.author.display_name.slice(0, 1).toUpperCase()}</span>
          )}
        </span>
        <p>
          <strong>{post.author.display_name}</strong>
          {" · "}
          <time dateTime={post.created_at} title={exactTime}>{formatRelativeTime(post.created_at)}</time>
          {typeLabel && ` · ${typeLabel}`}
        </p>
        <div
          ref={menu}
          className="post-owner-menu-container"
          onKeyDown={(event) => {
            if (event.key === "Escape" && menuOpen) choose(() => {});
          }}
        >
          <button
            ref={menuButton}
            type="button"
            className="icon-button post-menu-btn"
            onClick={() => setMenuOpen(!menuOpen)}
            aria-label="Post options"
            aria-expanded={menuOpen}
          >
            <MoreHorizontal size={17} />
          </button>
          {menuOpen && !post.is_author && (
            <div className="post-menu-dropdown" role="menu">
              <button type="button" className="post-menu-item" role="menuitem" onClick={() => choose(openReport)}>
                <Flag size={14} />
                <span>Report post</span>
              </button>
              {isModerator && (
                <button type="button" className="post-menu-item" role="menuitem" onClick={() => choose(() => setHiding(true))}>
                  <EyeOff size={14} />
                  <span>Hide post</span>
                </button>
              )}
            </div>
          )}
          {menuOpen && post.is_author && (
            <div className="post-menu-dropdown" role="menu">
              <Link
                href={`/community/edit/${post.id}`}
                className="post-menu-item"
                role="menuitem"
              >
                <Edit3 size={14} />
                <span>Edit post</span>
              </Link>
              <button
                type="button"
                className="post-menu-item delete"
                onClick={() => {
                  setMenuOpen(false);
                  setConfirmDelete(true);
                }}
                role="menuitem"
              >
                <Trash2 size={14} />
                <span>Delete post</span>
              </button>
            </div>
          )}
        </div>
      </div>
      {reporting && <ReportSheet kind="posts" id={post.id} onClose={closeReport} />}
      {hiding && <HideSheet kind="posts" id={post.id} onClose={() => setHiding(false)} />}

      {/* Delete Confirmation Modal / Inline warning */}
      {confirmDelete && (
        <div className="inline-confirm-box" role="alert">
          <p>Are you sure you want to delete this post? This cannot be undone.</p>
          <div className="inline-confirm-actions">
            <button
              type="button"
              className="danger-button confirm-delete-btn"
              onClick={handleDelete}
              disabled={isDeleting}
            >
              {isDeleting ? "Deleting…" : "Yes, delete"}
            </button>
            <button
              type="button"
              className="ghost-button"
              onClick={() => setConfirmDelete(false)}
              disabled={isDeleting}
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      <div className="feed-main">
        <div>
          <h2 id={`post-title-${post.id}`}><Link href={`/community/${post.id}`}>{post.title}</Link></h2>
          {post.contains_spoilers && !showSpoiler ? (
            <button type="button" className="feed-spoiler" onClick={() => setShowSpoiler(true)}>
              Spoiler. Tap to show
            </button>
          ) : (
            <p className="feed-text">{post.body}</p>
          )}
        </div>
        {post.drama && (
          <Link href={dramaPath(post.drama.title, post.drama.year)} className="feed-poster" title={post.drama.title}>
            <PosterImage src={post.drama.poster_thumbnail_url} alt={post.drama.title} sizes="72px" />
          </Link>
        )}
      </div>

      <div className="feed-actions">
        <ReactionButton postId={post.id} initialLiked={Boolean(post.is_liked_by_me)} initialCount={post.like_count} size={20} />
        <Link href={`/community/${post.id}#comments`} aria-label={`${post.comment_count} comments`}>
          <MessageCircle size={20} aria-hidden="true" /> {post.comment_count}
        </Link>
      </div>
    </article>
  );
}
