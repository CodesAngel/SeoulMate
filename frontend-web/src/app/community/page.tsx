import type { Metadata } from "next";
import { CommunityClient } from "@/components/community-client";
import { getCommunityPosts } from "@/lib/api";

type Props = { searchParams: Promise<Record<string, string | string[] | undefined>> };

// Asked twice while rendering (robots tag and page); Next.js sends one request.
function firstPosts() {
  return getCommunityPosts({ page: 1, limit: 10, sort: "trending" }, null, undefined, {
    next: { revalidate: 600 },
  }).catch(() => undefined);
}

/** An empty community page has nothing to offer a search engine yet. */
export async function generateMetadata(): Promise<Metadata> {
  const first = await firstPosts();
  return first?.posts.length === 0 ? { robots: { index: false, follow: true } } : {};
}

// Reading searchParams renders this route per request, so the header and
// (for the default view) the first page of posts are in the server HTML.
export default async function CommunityPage({ searchParams }: Props) {
  const params = await searchParams;
  const isDefault = !params.q && !params.tab && !params.drama_id;
  const initialPosts = isDefault ? await firstPosts() : undefined;

  return <CommunityClient initialPosts={initialPosts} />;
}
