import type { Metadata } from "next";
import { HomePage } from "@/components/home-page";
import { JsonLd } from "@/components/json-ld";
import { getHomeCommunityServer, getHomeDiscoveryServer } from "@/lib/catalog-server";
import { getAiringServer, getReadyLists, listTiles } from "@/lib/lists-server";
import { localDayNumber } from "@/lib/daily-picks";
import { absoluteUrl, pageMetadata, REPO_URL, SITE_DESCRIPTION, SITE_NAME } from "@/lib/site";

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
  publisher: {
    "@type": "Organization",
    name: SITE_NAME,
    url: absoluteUrl("/"),
    logo: absoluteUrl("/apple-icon.png"),
    sameAs: [REPO_URL],
  },
  potentialAction: {
    "@type": "SearchAction",
    target: { "@type": "EntryPoint", urlTemplate: absoluteUrl("/discover?q={search_term_string}") },
    "query-input": "required name=search_term_string",
  },
};

// Runs before the picks are painted. Somebody who signed in, saved or hid a drama gets other
// picks once their list has loaded, so the ones in the page stay covered (home.css) until then.
const RETURNING_SCRIPT = `try {
  var saved = function (key) { return (localStorage.getItem("seoulmate:" + key) || "[]") !== "[]"; };
  if (/(^|; )sb-[^=]+-auth-token/.test(document.cookie) || saved("watchlist") || saved("hidden"))
    document.documentElement.dataset.returning = "";
} catch (error) {}`;

export default async function Page() {
  const [discoveryPool, community, airing, lists] = await Promise.all([
    getHomeDiscoveryServer(),
    getHomeCommunityServer(),
    getAiringServer(),
    getReadyLists(),
  ]);
  return (
    <>
      <script dangerouslySetInnerHTML={{ __html: RETURNING_SCRIPT }} />
      <JsonLd data={websiteJsonLd} />
      <HomePage
        discoveryPool={discoveryPool}
        day={localDayNumber()}
        initialTrending={community.trending}
        initialRecent={community.recent}
        airing={airing}
        lists={listTiles(lists)}
      />
    </>
  );
}
