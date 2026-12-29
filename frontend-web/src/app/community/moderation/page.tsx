import type { Metadata } from "next";
import { ModerationClient } from "@/components/moderation-client";
import { NO_INDEX } from "@/lib/site";

// For moderators: kept out of search results.
export const metadata: Metadata = { title: "Moderation", ...NO_INDEX };

export default function ModerationPage() {
  return <ModerationClient />;
}
