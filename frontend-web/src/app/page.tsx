import type { Metadata } from "next";
import { HomePage } from "@/components/home-page";
import { JsonLd } from "@/components/json-ld";
import { getHomeCommunityServer, getHomeDiscoveryServer } from "@/lib/catalog-server";
import { getAiringServer, getReadyLists, listTiles } from "@/lib/lists-server";
import { absoluteUrl, pageMetadata, SITE_DESCRIPTION, SITE_NAME } from "@/lib/site";

export const metadata: Metadata = pageMetadata({
  title: "SeoulMate — Find your next K-drama",
  absoluteTitle: true,
  description: SITE_DESCRIPTION,
  path: "/",
});

// Lets Google show a search box for the site in its results.
const websiteJsonLd = {
  "@context": "https://schema.org",
  "@type": "WebSite",
  name: SITE_NAME,
  url: absoluteUrl("/"),
  description: SITE_DESCRIPTION,
  potentialAction: {
    "@type": "SearchAction",
    target: { "@type": "EntryPoint", urlTemplate: absoluteUrl("/discover?q={search_term_string}") },
    "query-input": "required name=search_term_string",
  },
};

export default async function Page() {
  const [discoveryPool, community, airing, lists] = await Promise.all([
    getHomeDiscoveryServer(),
    getHomeCommunityServer(),
    getAiringServer(),
    getReadyLists(),
  ]);
  return (
    <>
      <JsonLd data={websiteJsonLd} />
      <HomePage
        discoveryPool={discoveryPool}
        initialTrending={community.trending}
        initialRecent={community.recent}
        airing={airing}
        lists={listTiles(lists)}
      />
    </>
  );
}
