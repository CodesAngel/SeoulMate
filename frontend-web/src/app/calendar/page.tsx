import type { Metadata } from "next";
import { AiringCalendar } from "@/components/airing-calendar";
import { koreanDay } from "@/lib/calendar";
import { getCalendarServer } from "@/lib/lists-server";
import { pageMetadata } from "@/lib/site";

export const revalidate = 86400; // a day; the browser moves the week along in between

export const metadata: Metadata = pageMetadata({
  title: "K-drama calendar: new episodes this week",
  description: "Which K-dramas have new episodes this week, day by day, and which ones start soon.",
  path: "/calendar",
});

export default async function CalendarPage() {
  const { shows, soon } = await getCalendarServer();
  return (
    <div className="shell screen">
      <h1>K-drama calendar</h1>
      <p className="screen-note">
        New episodes this week, on Korean dates. These are expected days: a channel sometimes skips a week or moves an episode.
      </p>
      <AiringCalendar shows={shows} soon={soon} builtOn={koreanDay(new Date().getTime())} />
    </div>
  );
}
