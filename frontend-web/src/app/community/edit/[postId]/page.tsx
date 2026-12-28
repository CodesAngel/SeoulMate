"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { use, useEffect, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { PostForm } from "@/components/post-form";
import { getCommunityPost, updateCommunityPost } from "@/lib/api";
import type { CommunityPost } from "@/lib/types";

export default function EditPostPage({ params }: { params: Promise<{ postId: string }> }) {
  const { postId } = use(params);
  const router = useRouter();
  const queryClient = useQueryClient();
  const { user, loading, getAccessToken } = useAuth();
  const [post, setPost] = useState<CommunityPost | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!user) return;
    let active = true;
    void (async () => {
      try {
        const loaded = await getCommunityPost(postId, await getAccessToken());
        if (active) setPost(loaded);
      } catch (reason) {
        if (active) setError(reason instanceof Error ? reason.message : "This post didn’t load.");
      }
    })();
    return () => {
      active = false;
    };
  }, [postId, user, getAccessToken]);

  if (!user || !post) {
    return (
      <div className="shell screen screen-narrow">
        <h1>Change your post</h1>
        {error ? (
          <div className="error-banner" role="alert">{error}</div>
        ) : user || loading ? (
          <p className="screen-note">Loading your post…</p>
        ) : (
          <Link
            href={`/auth/login?returnUrl=${encodeURIComponent(`/community/edit/${postId}`)}`}
            className="primary-button screen-button"
          >
            Sign in
          </Link>
        )}
      </div>
    );
  }

  return (
    <PostForm
      key={post.id}
      heading="Change your post"
      post={post}
      saveLabel="Save"
      cancelHref={`/community/${postId}`}
      onSave={async (payload) => {
        const token = await getAccessToken();
        if (!token) throw new Error("Your session has expired. Please sign in again.");
        await updateCommunityPost(postId, payload, token);
        void queryClient.invalidateQueries({ queryKey: ["community-post", postId] });
        void queryClient.invalidateQueries({ queryKey: ["community-feed"] });
        router.push(`/community/${postId}`);
      }}
    />
  );
}
