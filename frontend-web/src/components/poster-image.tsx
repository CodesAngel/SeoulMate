"use client";

import Image from "next/image";
import { Clapperboard } from "lucide-react";
import { useState } from "react";
import { resolvePosterUrl, smallPosterUrl } from "@/lib/api";

/**
 * "small": phones and small slots get the 240px copy of a card poster.
 * "direct": the small copy didn't load, so every screen gets the normal file.
 * "failed": both attempts failed; show the placeholder.
 */
type Attempt = "small" | "direct" | "failed";

export function PosterImage({
  src,
  alt,
  priority = false,
  sizes = "(max-width: 640px) 44vw, (max-width: 1100px) 28vw, 220px",
  quality,
  loading = false,
  instant = false,
}: {
  src?: string | null;
  alt: string;
  priority?: boolean;
  sizes?: string;
  /** Must be listed in `images.qualities` in next.config.ts. */
  quality?: number;
  /** The drama itself is still loading: shimmer instead of "Poster unavailable". */
  loading?: boolean;
  /** Show it while it downloads, like `priority`, but don't download it where it is not displayed. */
  instant?: boolean;
}) {
  const resolved = resolvePosterUrl(src);
  const [attempt, setAttempt] = useState<Attempt>("small");
  const [attemptFor, setAttemptFor] = useState(resolved);
  // Hidden behind the shimmer until fully downloaded, so it never paints top to bottom.
  // Not for `priority` posters: hiding needs JavaScript to undo, which delays the main picture.
  const [loaded, setLoaded] = useState(false);

  // A reused card can receive a different poster: start again.
  if (attemptFor !== resolved) {
    setAttemptFor(resolved);
    setAttempt("small");
    setLoaded(false);
  }

  if (loading) return <div className="poster-loading" aria-hidden="true" />;

  if (!resolved || attempt === "failed") {
    return (
      <div className="poster-placeholder" role="img" aria-label={`${alt} poster unavailable`}>
        <Clapperboard size={30} />
        <span>Poster unavailable</span>
      </div>
    );
  }

  const image = (
    <Image
      key={attempt}
      src={resolved}
      alt={alt}
      fill
      loading={priority ? "eager" : "lazy"}
      fetchPriority={priority || instant ? "high" : "auto"}
      sizes={sizes}
      quality={quality}
      className={loaded || priority || instant ? "poster-img" : "poster-img is-loading"}
      onLoad={() => setLoaded(true)}
      onError={() => setAttempt((current) => (current === "small" ? "direct" : "failed"))}
    />
  );
  // A plain "NNpx" size is the same on every screen. By width, not by screen density:
  // a sharp phone would otherwise always pick the 480px file.
  const slot = /^\d+px$/.test(sizes) ? parseInt(sizes, 10) : null;
  const small = attempt === "small" && (slot === null || slot <= 120) ? smallPosterUrl(resolved) : null;

  return (
    <>
      {!loaded && <div className="poster-loading" aria-hidden="true" />}
      {small ? (
        <picture>
          <source srcSet={small} type="image/webp" media={slot === null ? "(max-width: 640px)" : undefined} />
          {image}
        </picture>
      ) : (
        image
      )}
    </>
  );
}
