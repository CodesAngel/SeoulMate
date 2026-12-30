import type { Metadata } from "next";
import Link from "next/link";
import { pageMetadata, PRIVATE_REPORT_URL, REPO_URL } from "@/lib/site";

export const metadata: Metadata = pageMetadata({
  title: "Privacy",
  description: "What SeoulMate stores about you, why, who can see it, and how to delete it.",
  path: "/privacy",
});

// Keep this true: change it together with anything that stores or shares visitor data.
export default function PrivacyPage() {
  return (
    <div className="shell screen screen-narrow text-page">
      <h1>Privacy</h1>
      <p>Last updated: 30 December 2026</p>
      <p>
        SeoulMate is a free fan project run by one person. It has no ads and no advertising trackers, and it does
        not sell your data. You can search and browse without an account.
      </p>

      <section>
        <h2>If you don&apos;t have an account</h2>
        <ul>
          <li>
            <strong>In your browser:</strong> a random visitor ID, your saved list, hidden dramas, recent searches,
            episode progress, game score, country for streaming services, and light or dark theme. Clearing this
            site&apos;s data in your browser removes them.
          </li>
          <li>
            <strong>On our server:</strong> what you search for, the filters and results, and actions such as opening
            or saving a drama, stored with the random visitor ID. We use this to improve search and picks. It has no
            name or email, and is deleted after 90 days.
          </li>
        </ul>
      </section>

      <section>
        <h2>If you have an account</h2>
        <ul>
          <li><strong>Account:</strong> your email, the name you choose, and a photo if you add one. Your password is stored only as a hash.</li>
          <li><strong>Your dramas:</strong> your list, episodes watched, ratings and private notes.</li>
          <li><strong>Your taste:</strong> searches, actions and ratings linked to your account, used for your picks.</li>
          <li><strong>Community:</strong> your posts, comments, likes and reports.</li>
        </ul>
        <p>Cookies are used only to keep you signed in.</p>
      </section>

      <section>
        <h2>What other people can see</h2>
        <p>
          Your community posts and comments are public, with your name and photo. Your list and your yearly Wrapped are
          visible to anyone with the link, but only if you choose to share them. Your email and notes are never shown
          to other visitors. The person who runs SeoulMate can access stored data to run the site and to handle reports.
        </p>
      </section>

      <section>
        <h2>Services we use</h2>
        <p>These companies process data so that the site can work. Like any website, they receive your IP address when your browser connects to them.</p>
        <ul>
          <li><strong>Vercel</strong> hosts the website.</li>
          <li><strong>Microsoft Azure</strong> (India) runs the search. Its server logs include IP addresses, which are also used to limit too many requests.</li>
          <li><strong>Supabase</strong> (Japan) stores accounts, user content and images.</li>
          <li><strong>Hugging Face</strong> stores our encrypted backups.</li>
          <li><strong>TMDB</strong> sends some of the posters and cast photos.</li>
          <li><strong>YouTube</strong> plays trailers, only after you open one.</li>
          <li><strong>An email provider</strong> delivers sign-up and password emails.</li>
        </ul>
      </section>

      <section>
        <h2>Delete your data</h2>
        <p>
          Open <Link href="/account">your account</Link> and choose to delete it. This removes your account, photo, list,
          ratings, notes, posts, comments, and the searches and actions linked to it. Encrypted backups can hold a copy
          for about 4 more weeks. You can also change your name and photo there.
        </p>
      </section>

      <section>
        <h2>Questions</h2>
        <p>
          For a question or request about your own data, <a href={PRIVATE_REPORT_URL}>send a private report on GitHub</a>.
          For anything else, <a href={`${REPO_URL}/issues`}>open an issue</a>. Issues are public, so don&apos;t put
          personal details in them. Both need a free GitHub account.
        </p>
      </section>
    </div>
  );
}
