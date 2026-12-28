import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { DramaCard } from "@/components/drama-card";
import { JsonLd } from "@/components/json-ld";
import { dramaHref, dramaKey } from "@/lib/drama";
import { getReadyLists } from "@/lib/lists-server";
import { absoluteUrl, metaDescription, pageMetadata } from "@/lib/site";

type Props = { params: Promise<{ slug: string }> };

export const revalidate = 604800; // a week, same as the catalog fetch cache
export async function generateStaticParams() {
  return [];
}

async function load(slug: string) {
  const list = (await getReadyLists()).find((item) => item.slug === slug);
  if (!list) notFound();
  return list;
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const list = await load((await params).slug);
  return pageMetadata({
    title: `${list.title}: ${list.dramas.length} K-dramas`,
    description: metaDescription(`${list.intro} ${list.dramas.slice(0, 4).map((drama) => drama.Title).join(", ")} and more.`),
    path: `/lists/${list.slug}`,
  });
}

export default async function ReadyListPage({ params }: Props) {
  const list = await load((await params).slug);
  return (
    <div className="shell screen">
      <JsonLd
        data={{
          "@context": "https://schema.org",
          "@type": "ItemList",
          name: list.title,
          itemListElement: list.dramas.map((drama, index) => ({
            "@type": "ListItem",
            position: index + 1,
            name: drama.Title,
            url: absoluteUrl(dramaHref(drama)),
          })),
        }}
      />
      <h1>{list.title}</h1>
      <p className="screen-note">{list.intro}</p>
      <div className="drama-grid screen-grid">
        {list.dramas.map((drama, index) => <DramaCard key={dramaKey(drama)} drama={drama} priority={index < 4} />)}
      </div>
    </div>
  );
}
