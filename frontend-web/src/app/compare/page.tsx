import type { Metadata } from "next";
import { CompareDramas, type CompareSide } from "@/components/compare-dramas";
import { getDramaServer, resolveDramaSlug } from "@/lib/catalog-server";
import { getEpisodeMinutes } from "@/lib/lists-server";
import { NO_INDEX } from "@/lib/site";

type Props = { searchParams: Promise<Record<string, string | string[] | undefined>> };

export const metadata: Metadata = { title: "Compare two dramas", ...NO_INDEX };

async function side(slug: string | string[] | undefined): Promise<CompareSide | null> {
  if (typeof slug !== "string" || !slug) return null;
  const entry = await resolveDramaSlug(slug).catch(() => undefined);
  const drama = entry && (await getDramaServer(entry.title, entry.aired));
  return drama ? { drama, minutes: await getEpisodeMinutes(drama.drama_id) } : null;
}

export default async function ComparePage({ searchParams }: Props) {
  const { a, b } = await searchParams;
  const [left, right] = await Promise.all([side(a), side(b)]);
  return <CompareDramas left={left} right={right} />;
}
