import { readFile } from "node:fs/promises";
import path from "node:path";
import type { Metadata } from "next";
import { GuessGame } from "@/components/guess-game";
import { getHomeDiscoveryServer } from "@/lib/catalog-server";
import { dramaHref, dramaPath } from "@/lib/drama";
import { pageMetadata } from "@/lib/site";

export const revalidate = 604800; // a week, same as the catalog fetch cache

export const metadata: Metadata = pageMetadata({
  title: "Guess the K-drama from its poster",
  description: "A quick game for K-drama fans: guess ten dramas from their blurred posters and see your score.",
  path: "/play",
});

/** Made by scripts/build_quiz_pictures.py. Not in git, so the live site has none. */
async function quizPictures() {
  const file = path.join(process.cwd(), "public", "quiz", "manifest.json");
  const text = await readFile(file, "utf8").catch(() => "[]");
  const pictures = JSON.parse(text) as { src: string; title: string; aired: string; kind: string }[];
  return pictures.map(({ src, title, aired, kind }) => ({ title, poster: src, href: dramaPath(title, aired), kind }));
}

export default async function PlayPage() {
  const cards = (await getHomeDiscoveryServer()).flatMap((drama) =>
    drama.poster_thumbnail_url ? [{ title: drama.Title, poster: drama.poster_thumbnail_url, href: dramaHref(drama) }] : [],
  );
  return <GuessGame cards={cards} pictures={await quizPictures()} />;
}
