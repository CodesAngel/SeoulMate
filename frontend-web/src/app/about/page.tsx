import type { Metadata } from "next";
import Link from "next/link";
import { CATALOG_SIZE, pageMetadata, REPO_URL, SEARCH_ACCURACY } from "@/lib/site";

export const metadata: Metadata = pageMetadata({
  title: "About",
  description: "What SeoulMate is, how it picks K-dramas, and where its drama data comes from.",
  path: "/about",
});

export default function AboutPage() {
  return (
    <div className="shell screen screen-narrow text-page">
      <h1>About SeoulMate</h1>
      <p>
        SeoulMate helps you find your next K-drama. Describe what you feel like watching, such as{" "}
        <Link href="/discover?q=healing%20romance" rel="nofollow">healing romance</Link>, an actor, or a drama you
        loved, and it searches {CATALOG_SIZE} Korean dramas for a match.
      </p>

      <section>
        <h2>Who makes it</h2>
        <p>
          It is a free, open-source fan project made by one person. It has no ads. The code is{" "}
          <a href={REPO_URL}>on GitHub</a>.
        </p>
      </section>

      <section>
        <h2>How it picks dramas</h2>
        <ul>
          <li><strong>It reads your search</strong> for a title, person, mood, genre, year or rating.</li>
          <li><strong>It compares meaning and words</strong> with each drama&apos;s story, tags and cast.</li>
          <li><strong>It ranks the matches</strong> by how well they fit. If you rate or save dramas, your taste counts too.</li>
        </ul>
        <p>
          No chatbot writes the answers: every result is a real drama from the catalog. On our own test searches,
          accuracy is {SEARCH_ACCURACY}, so some results will miss.
        </p>
      </section>

      <section>
        <h2>Where the data comes from</h2>
        <p>
          Titles, synopses, casts, tags and scores come from <a href="https://mydramalist.com">MyDramaList</a>. Extra
          posters, trailers and cast photos come from <a href="https://www.themoviedb.org">TMDB</a>, and streaming
          services from JustWatch through TMDB. SeoulMate is not connected to or endorsed by any of them.
        </p>
      </section>

      <section>
        <h2>Contact</h2>
        <p>
          Found a mistake or have an idea? <a href={`${REPO_URL}/issues`}>Open an issue on GitHub</a>. To see what the
          site stores about you, read the <Link href="/privacy">privacy page</Link>.
        </p>
      </section>
    </div>
  );
}
