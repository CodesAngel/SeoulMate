import type { Metadata } from "next";
import { PosterImage } from "@/components/poster-image";
import { getHomeDiscoveryServer } from "@/lib/catalog-server";
import { NO_INDEX } from "@/lib/site";

// Sign-in pages: kept out of search results.
export const metadata: Metadata = { title: "Sign in", ...NO_INDEX };

/** Well-known posters above the form (beside it on a computer). */
export default async function Layout({ children }: { children: React.ReactNode }) {
  const dramas = (await getHomeDiscoveryServer()).slice(0, 9);
  return (
    <div className="auth-screen">
      <div className="auth-posters" aria-hidden="true">
        {dramas.map((drama) => (
          <span key={drama.drama_id ?? drama.Title}>
            <PosterImage src={drama.poster_thumbnail_url} alt="" sizes="(max-width: 780px) 104px, 200px" priority />
          </span>
        ))}
      </div>
      {children}
    </div>
  );
}
