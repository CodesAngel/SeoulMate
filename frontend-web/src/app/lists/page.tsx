import type { Metadata } from "next";
import Link from "next/link";
import { ListTiles } from "@/components/home-extras";
import { getReadyLists, listTiles } from "@/lib/lists-server";
import { pageMetadata } from "@/lib/site";

export const revalidate = 604800; // a week, same as the catalog fetch cache

export const metadata: Metadata = pageMetadata({
  title: "K-drama lists: weekend binges, revenge, first K-dramas",
  description: "Ready-made K-drama lists: short dramas for a weekend, the best revenge stories, easy first picks and more.",
  path: "/lists",
});

export default async function ListsPage() {
  const lists = listTiles(await getReadyLists());
  return (
    <div className="shell screen">
      <h1>Ready-made lists</h1>
      <p className="screen-note">Pick a mood and start watching.</p>
      <ListTiles lists={lists} />
      <p className="screen-note">Bored of choosing? <Link href="/play">Guess the drama from its poster</Link> or <Link href="/connect">connect two actors</Link></p>
    </div>
  );
}
