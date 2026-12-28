import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { cache } from "react";
import { DramaCard } from "@/components/drama-card";
import { getSharedList } from "@/lib/api";
import { dramaKey } from "@/lib/drama";
import { NO_INDEX } from "@/lib/site";
import type { SharedList } from "@/lib/types";

type Props = { params: Promise<{ id: string }> };

// Read on every visit: it follows the owner's list, and stops the moment they stop sharing.
export const dynamic = "force-dynamic";

const GROUPS = [
  { key: "watching", title: "Watching now" },
  { key: "completed", title: "Watched" },
  { key: "planned", title: "Plan to watch" },
] as const;

const load = cache(async (id: string) => {
  const list = await getSharedList(id);
  if (!list) notFound();
  return list;
});

const heading = (list: SharedList) => (list.name ? `${list.name}’s K-drama list` : "A K-drama list");

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const list = await load((await params).id);
  const title = heading(list);
  const count = GROUPS.reduce((sum, { key }) => sum + list.lists[key].length, 0);
  return { title, description: `${count} K-dramas on SeoulMate.`, ...NO_INDEX, openGraph: { title, images: ["/og.png"] } };
}

export default async function SharedListPage({ params }: Props) {
  const list = await load((await params).id);
  const groups = GROUPS.filter(({ key }) => list.lists[key].length > 0);
  return (
    <div className="shell screen">
      <h1>{heading(list)}</h1>
      <p className="screen-note">
        {groups.length ? "Save the ones you like." : "Nothing on this list yet."} <Link href="/">Find your own K-drama</Link>
      </p>
      {groups.map(({ key, title }) => (
        <section key={key} className="shared-group">
          <h2>{title}</h2>
          <div className="drama-grid">
            {list.lists[key].map((drama) => <DramaCard key={dramaKey(drama)} drama={drama} />)}
          </div>
        </section>
      ))}
    </div>
  );
}
