import type { MetadataRoute } from "next";
import { absoluteUrl } from "@/lib/site";

// AI search crawlers are welcome: being cited by AI search is a goal.
// GPTBot and meta-externalagent only collect training data (no citations) and
// crawled the whole site on 27 Dec; OAI-SearchBot and ChatGPT-User stay allowed.
// meta-webindexer (Meta AI search) made 1,500 requests an hour from 30 Dec.
export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      { userAgent: ["GPTBot", "meta-externalagent", "meta-webindexer"], disallow: "/" },
      {
        userAgent: "*",
        allow: "/",
        disallow: [
          // Search results: endless query URLs, each rendered per request.
          "/discover?",
          "/compare",
          "/list/",
          "/account",
          "/watchlist",
          "/profile",
          "/fusion",
          "/auth/",
          "/community/new",
          "/community/edit/",
          "/community/moderation",
        ],
      },
    ],
    sitemap: absoluteUrl("/sitemap.xml"),
  };
}
