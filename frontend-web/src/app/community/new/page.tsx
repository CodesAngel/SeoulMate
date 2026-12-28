"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { PostForm } from "@/components/post-form";
import { createCommunityPost } from "@/lib/api";

export default function NewPostPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { user, loading, getAccessToken } = useAuth();

  if (!user) {
    return (
      <div className="shell screen screen-narrow">
        <h1>Write a post</h1>
        {!loading && (
          <>
            <p className="screen-note">Sign in to write a post.</p>
            <Link href="/auth/login?returnUrl=%2Fcommunity%2Fnew" className="primary-button screen-button">Sign in</Link>
          </>
        )}
      </div>
    );
  }

  return (
    <PostForm
      heading="Write a post"
      saveLabel="Post"
      cancelHref="/community"
      onSave={async (payload) => {
        const token = await getAccessToken();
        if (!token) throw new Error("Your session has expired. Please sign in again.");
        const created = await createCommunityPost(payload, token);
        void queryClient.invalidateQueries({ queryKey: ["community-feed"] });
        router.push(`/community/${created.id}`);
      }}
    />
  );
}
