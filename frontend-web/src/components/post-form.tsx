"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";
import { useApp } from "@/components/app-provider";
import { DramaPicker } from "@/components/drama-picker";
import { PosterImage } from "@/components/poster-image";
import { ScoreButtons } from "@/components/score-buttons";
import type { CommunityPost, CreatePostPayload, Drama, PostType } from "@/lib/types";

const TYPES: { id: PostType; label: string }[] = [
  { id: "discussion", label: "Discussion" },
  { id: "review", label: "Review" },
  { id: "recommendation", label: "Recommendation" },
];

/** The form to write or change a community post. `onSave` sends it and moves on. */
export function PostForm({
  heading,
  post,
  saveLabel,
  cancelHref,
  onSave,
}: {
  heading: string;
  post?: CommunityPost;
  saveLabel: string;
  cancelHref: string;
  onSave: (payload: CreatePostPayload) => Promise<void>;
}) {
  const { getRating } = useApp();
  const [type, setType] = useState<PostType>(post?.post_type ?? "discussion");
  const [title, setTitle] = useState(post?.title ?? "");
  const [body, setBody] = useState(post?.body ?? "");
  const [spoilers, setSpoilers] = useState(post?.contains_spoilers ?? false);
  const [rating, setRating] = useState<number | null>(post?.rating ?? null);
  const [drama, setDrama] = useState<Drama | null>(
    post?.drama
      ? {
          drama_id: post.drama.drama_id,
          Title: post.drama.title,
          poster_thumbnail_url: post.drama.poster_thumbnail_url ?? undefined,
        }
      : null,
  );
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!title.trim() || !body.trim()) {
      setError("Add a title and some text.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      await onSave({
        post_type: type,
        title: title.trim(),
        body: body.trim(),
        drama_id: drama?.drama_id ?? null,
        rating: type === "review" ? rating : null,
        contains_spoilers: spoilers,
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Your post was not saved. Please try again.");
      setSaving(false);
    }
  }

  return (
    <div className="shell screen screen-narrow">
      <h1>{heading}</h1>
      <form className="screen-form" onSubmit={submit}>
        <div className="pill-wrap" role="group" aria-label="Kind of post">
          {TYPES.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`choice-pill ${type === item.id ? "on" : ""}`}
              aria-pressed={type === item.id}
              onClick={() => setType(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>
        <label>
          <span>Title</span>
          <input
            className="text-input"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="What do you want to say?"
            maxLength={120}
            required
          />
        </label>
        <div className="form-field">
          <label htmlFor="post-drama">About a drama <small>if you like</small></label>
          {drama ? (
            <div className="picked-drama">
              <span className="drama-picker-poster"><PosterImage src={drama.poster_thumbnail_url ?? drama.Image} alt="" sizes="44px" /></span>
              <strong>{drama.Title}</strong>
              <button type="button" onClick={() => setDrama(null)}>Change</button>
            </div>
          ) : (
            <DramaPicker
              id="post-drama"
              onPick={(picked) => {
                setDrama(picked);
                setRating((now) => now ?? getRating(picked) ?? null);
              }}
            />
          )}
        </div>
        {type === "review" && (
          <div className="form-field">
            <span>Your rating <small>if you like</small></span>
            <ScoreButtons value={rating} onPick={(score) => setRating(score === rating ? null : score)} />
          </div>
        )}
        <label>
          <span>Your post</span>
          <textarea
            className="text-input"
            value={body}
            onChange={(event) => setBody(event.target.value)}
            placeholder="Share what you think"
            maxLength={2000}
            rows={7}
            required
          />
          {body.length > 1700 && <small>{2000 - body.length} characters left</small>}
        </label>
        <button type="button" role="switch" aria-checked={spoilers} className="switch-row" onClick={() => setSpoilers(!spoilers)}>
          <span><strong>It has spoilers</strong><small>We hide it until people tap</small></span>
          <i aria-hidden="true" />
        </button>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="form-actions">
          <button type="submit" className="primary-button" disabled={saving}>{saving ? "Saving…" : saveLabel}</button>
          <Link href={cancelHref} className="outline-button">Cancel</Link>
        </div>
      </form>
    </div>
  );
}
