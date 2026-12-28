import type { Metadata } from "next";
import { GuessGame } from "@/components/guess-game";
import { getHomeDiscoveryServer } from "@/lib/catalog-server";
import { dramaHref } from "@/lib/drama";
import { pageMetadata } from "@/lib/site";

export const revalidate = 604800; // a week, same as the catalog fetch cache

export const metadata: Metadata = pageMetadata({
  title: "Guess the K-drama from its poster",
  description: "A quick game for K-drama fans: guess the drama from its blurred poster and see how many you get in a row.",
  path: "/play",
});

export default async function PlayPage() {
  const cards = (await getHomeDiscoveryServer()).flatMap((drama) =>
    drama.poster_thumbnail_url ? [{ title: drama.Title, poster: drama.poster_thumbnail_url, href: dramaHref(drama) }] : [],
  );
  return <GuessGame cards={cards} />;
}
