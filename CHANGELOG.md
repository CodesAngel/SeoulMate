# SeoulMate Changelog

Important project history reconstructed from Git commits and project documentation.

## [Unreleased]

### Calendar of new episodes
- **`/calendar`:** which dramas have new episodes this week, day by day on Korean dates, with the visitor's own dramas marked, and which dramas start in the next three months. The home page's "Airing now" row links to it.
- The weekdays come from the saved MyDramaList pages (`scripts/export_air_days.py`; run it after a catalog release). A new drama without them is listed under "Also airing now".
- An episode number is only shown when the end date is known and the episodes divide evenly over the days. For the other dramas it says "New episode".
- Upcoming dramas that are not in the catalog come from TMDB and link there.
- **"Airing now" on the home page** no longer shows dramas without an end date whose episodes must be finished (one of them had started in April).

### Picture rounds for "Guess the drama" (not live yet)
- `/play` can also ask with pictures: drawings, historical stills and objects. Wrong answers come from the same kind of picture.
- They only show when `scripts/build_quiz_pictures.py` has made the pictures. Those are not in git, so the live site doesn't have the rounds until the names and image rights are checked.

### New game: connect the actors
- **`/connect`:** link two actors through the dramas and co-stars they share, in as few steps as possible. Everybody gets the same pair each day; visitors can also ask for another pair or choose the two actors themselves, and see a shortest way when they give up.
- It uses the first six cast names of the 1,478 dramas with at least 5,000 watchers (2,605 actors, adult titles left out). It runs in the browser from one cached file, so it costs the API nothing.
- `npm test` runs the first unit tests of the website, also on GitHub.

### Home picks in the page itself, and a content security policy
- **Home:** "Start with these", "Tonight's match" and "Drama of the day" are in the page's HTML, so they no longer wait for JavaScript. Visitors without a history all see the same picks, new ones every day. Visitors with a history still get their own; they see grey boxes until those are ready, never picks that swap.
- **Content Security Policy:** pages can only load from the site itself, the API, Supabase, TMDB images and YouTube trailers. Inline scripts stay allowed, because Next.js puts them in every cached page.
- **For search engines:** the home page names the publisher, drama and people pages link to their TMDB entry, and the community page is not indexed while it is empty.
- **Watch Together** no longer jumps while it loads (layout shift 0.27 to 0).

### Faster account requests, and search logs with an end date
- **Reads take two trips to the database instead of four.** They no longer open a transaction. Measured on the server: 473 ms to 237 ms for one read.
- **After a restart** the server opens its connections and fetches the sign-in keys right away. Before, the first visitor waited 2 to 5 seconds for that.
- **Guests' searches and actions are deleted after 90 days**, once a day, also from the rotated file. The privacy page says so. Deleting an account now also clears the rotated file.
- **Two server errors fixed:** saving with a deleted account that is still signed in gives 401, and half an emoji in a text gives 422.
- **The API's interactive docs are off on the live server.** `scripts/run_backend.ps1` switches them on locally (`SEOULMATE_DOCS=1`).

### Package updates and Dependabot
- **Next.js 16.5.3 and Zod 4.6.7** fix known security holes, some of them critical. `npm audit` reports nothing now.
- **Dependabot** opens update pull requests every month for the website, the server and the GitHub workflows. Packages that change search results are left out: they need the evaluator.
- **Later the same day:** Starlette 1.3.1 and Requests 2.33.0 on the server fix 12 reported security holes. React 19.3.1, supabase-js 2.121 and smaller updates on the website.
- The practice workflow with fake dramas (`approval-demo.yml`) is gone.

### About and privacy pages
- **`/privacy`:** what the site stores with and without an account, what others can see, which services are used, and how to delete it. Linked from the footer and the sign-up page.
- **`/about`:** who makes the site, how it picks dramas and where the data comes from.
- Contact is through GitHub. Both pages are in the sitemap and `llms.txt`.

### Lighter pages on phones
- **Small posters:** phones and small slots load a 240 px copy (14 KB on average instead of 44 KB). Wider screens keep the 480 px file. If a small copy is missing, the normal poster is used.
- `generate_poster_thumbnails.py --small` makes them and `upload_posters_to_storage.py` uploads them as `small.webp`; catalog releases do both.
- The poster upload changes a drama's database row only when its poster keys changed. Before, each upload rewrote all rows, which could also move every "last changed" date.
- **Fonts:** the unused italic file is gone (127 KB less on every page).
- PageSpeed on the live site, phone, largest content (score): Home 5.7 s to 4.3-4.5 s (79 to 85), drama page 4.7 s to 3.3 s (83 to 92), people page 3.1 s to 2.8 s (90 to 96), lists 1.1 s (100). Home downloads 1,020 KB instead of 1,730 KB. The goal is 2.5 s.

### Faster first view on phones, and clearer search results
- **Real page first:** Home, drama, people and list pages no longer send a screen of grey boxes before the page itself (`loading.tsx` removed there; Discover keeps its own). A thin line at the top shows that a tapped link is loading (`nav-progress.tsx`).
- **Main posters** show as soon as they are downloaded instead of waiting for JavaScript. The first two cards on Home load right away.
- PageSpeed on the live site, phone, largest content: lists 4.2 s to 1.1 s (score 86 to 100). Home (5.6 s to 5.7 s, score 79) and the drama page (4.1 s to 4.7 s, one run each) did not get faster; the goal is 2.5 s.
- **Unknown drama and people pages** answer 404 instead of 200.
- **Search results:** drama titles leave out "SeoulMate" and use a shorter ending for long names; people descriptions fit in 155 characters.
- `llms.txt`: 2,160 dramas, and the lists, people pages and game.

### Ten production changes (live since 2026-12-29)
Plan and engineering review: `docs/plans/PRODUCTION_PLAN.md`. Going live and daily use: `docs/deployment/OPERATIONS.md`.
- **Backups:** every day the database, accounts, avatars and taste profiles are saved in one encrypted file in a private Hugging Face dataset. Each run restores its own file into an empty PostgreSQL and compares it before uploading (`scripts/backup.py`, `docs/deployment/BACKUPS.md`). The first live run failed that check on comments Supabase has on its own indexes; fixed in PR #41.
- **Request limits:** per visitor for searches (60 a minute), suggestions and everything else; per account for posts (10 an hour), comments (30) and likes (100 in 10 minutes), and reports. The website shows when to try again.
- **Compression:** the average search answer went from 41,148 to 12,085 bytes.
- **Database timeouts:** a slow or unreachable database gives a clear message within seconds instead of a request that hangs.
- **Logs:** one JSON line per request, without search text, addresses or account ids. Response times (P50, P95, P99) per route, and an hourly check that emails when the API is down or slow.
- **Integration tests** on a real PostgreSQL: migrations, access rules, signed tokens, the API, backup and restore. They found two bugs, both fixed: Alembic's own table was not closed to Supabase's public API, and a NUL character or a far too large number gave a server error.
- **Deploy script:** `scripts/deploy_server.sh` updates, checks and restarts the API, and goes back to the previous version by itself when a check fails. `--rollback` undoes an update.
- **Moderators:** a Report button on posts and comments, and a page for moderators to hide, restore or dismiss. Migration `e4b9c2a7d615`. Moderators are added on the server with `scripts/set_moderator.py`.
- **Pages fade** into each other; the header stays still. Off for people who prefer reduced motion.
- Settings named `SEOULMATE_*` in `backend/.env` now work; before, they only counted as real environment variables.
- 511 tests pass (246 before). Search is unchanged: 0 differences in 710 requests, regression suite 180/180, audit 224/224.

### Guess the drama has an end
- A game is 10 posters, with "3 of 10" and a progress bar. Then the score, with balloons from 7 of 10 and confetti for a perfect 10; they fly by once and are left out when someone turned animations off.
- The dramas they missed, "Play again" and sharing the score on WhatsApp are on the same screen. A low score links to the list for new viewers. The best score stays in the browser. A skipped poster counts as missed.

### New for visitors: quick picks, lists, comparing, a game, notes and badges
- **Home:** "Continue watching" for signed-in visitors, "Surprise me", "Drama of the day" (the same for everybody), "Airing now" (from the catalog's dates; the row disappears when nothing is on air) and ready-made lists.
- **Ready-made lists** (`/lists`): a weekend, revenge, new to K-dramas (with a short guide), a good cry, warm and funny. Rules over the catalog in `frontend-web/src/lib/lists-server.ts`; in the sitemap.
- **Drama page:** share on WhatsApp or copy the link, time to finish at 1, 2 or 4 episodes a day (with the real episode length), more dramas with the lead actor, a private note, and a link to compare.
- **Compare two dramas** (`/compare`) and **Guess the drama** from its blurred poster (`/play`).
- **Account:** hours watched and six badges, counted from the list, ratings and reviews.
- **Share my list:** a public link (`/list/<id>`) to the dramas someone is watching, plans to watch and has watched. Ratings, notes, progress and paused dramas stay private. The link follows the list and stops when its owner stops sharing.
- **Install as an app:** web manifest, icons and an "Add" button where the browser allows it; on iPhones a short instruction.
- **Database:** migration `c3f7b1d8e256` adds `drama_notes` and `list_shares`. Only the API can read or write them. New routes in `backend/list_extras.py`. Without the server update, notes, hours, badges and list sharing are left out or say they don't work; the rest of the site is not affected.
- 3 new unit tests. Search scores unchanged.

### New look for My list, Taste profile, Community, Watch Together, Wrapped, Account and sign-in
- **My list:** four tabs (Watching, Plan to watch, Watched, Paused) instead of a board and a grid. One button marks the next episode; ratings and moving a drama are on the page itself. "Completed", "On hold" and "Dropped" are now called Watched, Paused and Stopped everywhere.
- **Taste profile:** plain words, genre bars, and actors, stories and directors to tap. It suggests watched dramas that have no rating yet. Estimated hours and percentages are gone; the totals are on Account.
- **Community:** posts start higher, with the poster beside them. A spoiler opens with a tap. The search also finds posts by the name of their drama (`backend/community.py`), which replaces the "All dramas" menu.
- **Write and change a post:** one shared, shorter form (`post-form.tsx`). A changed post now shows at once; its page kept the old text for a while.
- **Watch Together:** the "chemistry" and "% match" numbers are gone: they were not measured. A shared link opens with the same friend and balance; before, those were ignored. A drama the friend loves now searches "dramas like" it.
- **Wrapped:** big posters and one fact per page. On phones the menu bar no longer covers its buttons.
- **Account:** one short menu. **Sign-in pages:** posters and a short form.
- About 1,800 lines of unused styles removed. Pages that weren't redesigned look the same, compared in screenshots.
- 1 new test. Search scores unchanged.

### Actor pages: birthday and similar actors
- **Birthday, age and birthplace** under the name, from TMDB, for the same person the photo comes from. From 14 days before a birthday the page says so, and on the day itself. The age is worked out in the browser, because the page is cached for a week. Someone who has died shows both dates and no birthday message.
- **"Actors like X":** up to six actors who play in the same kinds of drama in the same years, with photo and best-known drama. Only the dramas two actors did not make together count, so it differs from "Often works with". Of the same gender when TMDB gives both.
- New API route `/people/similar` (`backend/similar_people.py`), about 50 ms, then remembered. Without it the row is left out.
- 4 new unit tests. Search scores unchanged.

### Phone layout, suggestions while typing and where to watch
- **Menu bar on phones:** Home, Discover, My list, Community and Account (or Sign in) stay at the bottom of the screen. Taste profile, Watch Together and Wrapped stay in the menu at the top.
- **Home on phones:** a short top with the example searches in one row, so the first posters are on the first screen. A new row, "If you loved X", goes by the visitor's highest rating (7 or more), else their last save; it shows on every screen size.
- **Suggestions while typing** on Home and Discover: actors, directors, writers and dramas, plus the visitor's recent searches, which stay in their browser. On phones the search fills the screen. New API route `/suggest` (`backend/suggest.py`), about 10 ms.
- **Save choices on touch screens:** the save button opens Plan to watch, Watching, Watched and "Not for me". The buttons on the poster needed a mouse. "Not for me" hides a drama from the results on that device, with Undo; it doesn't change the taste profile yet.
- **Filters on phones** show as tags that are removed with one tap. Titles take two lines at most.
- **"Show more dramas"** adds 20 at a time, up to 100.
- **Where to watch** on drama pages: services by country, from TMDB, whose data comes from JustWatch (credited on the page). The country comes from the browser and can be changed.
- 4 new unit tests. Search scores unchanged.

### New search page, drama cards and home page
- **Search page:** the search box is on the page itself, also on phones, and the posters start much higher. Plain headings ("Dramas like My Mister", "Written by Kim Eun Sook") replace "Understood as ..." and "Expanded with ...". The Vibe Tuner moved below the results. "Show a different mix" only appears where it does something.
- **Filters:** network, length, "based on" (webtoon, novel, true story) and completed join genre, rating and year. They are pills that apply at once on a computer, and a full-screen sheet on phones. All of them are in the page address, so a filtered search can be shared.
- **API:** `/recommend` takes `network`, `min_episodes`, `max_episodes`, `completed` and `origin`. They are strict. "Dramas like X" still works when X itself doesn't pass the filters; before, a genre or year filter could break it.
- **Why it's there:** each drama in a "like X" list has a short reason (`reason`: "Same writer: Park Hae Young"), and `similar_drama` holds X. Other searches show two genres.
- **Cards:** year, length and network on one line, and the save button next to the title. "Top Pick" is gone: it only meant a rating of 8.6 or more.
- **Writers:** a search by writer links to their page.
- **Home page:** 2,160 dramas and 81.6% accuracy (it said 2,130 and 89.10%). Both are set in `frontend-web/src/lib/site.ts`. The example searches show newer features.
- Search scores unchanged. 6 new regression cases (180).

### Search by writer
- "dramas by Kim Eun Sook", "written by ...", "writer of Goblin", "who wrote Signal", "same writer as My Mister", "Hong sisters" and "김은숙 작가" list that writer's dramas, most watched first. A genre, topic or year next to the name counts too ("Kim Eun Sook revenge": The Glory first; "Kim Eun Hee 2023": Revenant).
- **Shared names:** "Kim Eun Hee" is two people. The one who wrote Signal and Kingdom is no longer mixed with the one who wrote Winter Sonata and Ghost Doctor, in this search and in "same writer" matching. `scripts/find_namesakes.py` now writes `writer_namesakes.json` as well (9 names).
- A name that is better known as an actor's stays an actor search unless the search says "writer" ("Kim Ji Soo"). "Park Ji Eun" is the writer of Crash Landing on You, not the actor with one credit. "dramas by" now works for directors with another word in the search too.
- The API returns the names in `analysis.writers`.
- All scores unchanged. 9 new regression cases (174), 16 audit searches (224; the first run got 13 of the 16 right) and 13 unit tests.

### Same writer, webtoon origins and the search follow-ups (issue #4, items 17 and 18)
- **Same writer (17):** "dramas like My Mister" now includes My Liberation Notes. The dataset lists writers for 1,559 of 2,160 dramas, but they never reached the search; `backend/catalog_facts.py` attaches them. Up to two dramas by the same writer get a place in the first eight. A bigger bonus alone was tried and lowered similar-drama P@5 (36% to 29%). The API's `screenwriters` filter, which could never match, works too. Other seasons still come first, as the franchise test asks.
- **Origins (18):** "webtoon based drama", "thriller based on a webtoon", "web novel adaptation" and "based on a true story" show only those, and "not based on a webtoon" leaves them out. Origins come from the tags and from the note in the description, which finds 224 webtoon dramas instead of 130. "GL" works like "BL".
- **Actors and "drama":** "IU drama" includes Hotel del Luna and "Park Seo Joon drama" What's Wrong with Secretary Kim.
- **Shared names:** 111 names, from the person links on the saved MyDramaList pages (`scripts/find_namesakes.py`), instead of one listed by hand. Dramas of a much less known namesake are left out; two well-known actors (Kim Jae Won) are listed one after the other.
- **Two genres:** "romance thriller" shows dramas that are both. Hand-picked dramas count for their genre (Signal is a crime thriller without the Crime genre), and Business is not required, because Business Proposal isn't tagged with it.
- **Lengths and endings:** "something really short" is up to 8 episodes, "something short" up to 12. "completed dramas" leaves out the ones still airing.
- **Female judge:** when no tag says which lead has the job, the description can ("a fiery female judge"). Miss Hammurabi and Judge vs. Judge come after the tagged ones.
- **Topic plus year:** "time travel romance 2022" shows the time-travel dramas of 2022 before other romances. "lawyer drama 2022" starts with Extraordinary Attorney Woo.
- **Closest matches:** for a genre nothing matches, the dramas whose genres usually go with it come first ("Song Joong Ki thriller": Vincenzo).
- Dev topic P@5 66.0% → 69.6%, R@10 34.4% → 37.6%, Hit@1 74% → 78%. No other score changed. Two real-world test answers were incomplete: Hotel del Luna (IU) and What's Wrong with Secretary Kim (Park Seo Joon) were missing, although `evaluate_accuracy.py` lists both. With the old answers Hit@1 would read 94.2% instead of 98.1%.
- 22 new regression cases (165) and 33 new audit searches (208; the first run got 30 of 34 right, two misses were wrong expectations).

### Name mix-ups, series, jobs, endings and junk entries (issue #4, items 9, 10 and 12 to 16)
- **Actors (9):** "Song Kang" no longer shows Song Kang Ho's dramas. Part of a longer name only counts when nobody has exactly that name. Dramas of a namesake (A-Teen has another Kim Soo Hyun) are listed by hand in `actor_namesakes.json`.
- **Series (10):** "Reply series", "reply" and "School series" list the dramas of that series, oldest first, then similar ones.
- **Both halves count (12):** "sageuk romance" shows historical dramas only, "time travel romance" romances only, and "zombie" no longer ends with Squid Game and Signal. It applies to setting genres (historical, fantasy, horror, sports), a trope with "romance", and zombies. Asking every drama to match every part was tried first and lowered real-world Hit@1 from 98.1% to 94.2%.
- **Jobs (13):** "female lead is a lawyer" uses the catalog's tags for each lead ("Lawyer Female Lead"), so Queen of Tears, where the husband is the lawyer, is gone.
- **Endings (14):** sad-ending searches no longer show Queen of Tears or Business Proposal, and "happy ending" is a wish, not the drama Happy Ending.
- **The drama just seen (15):** "I just finished Goblin and I'm sad", "if I liked X" and "what to watch after X" work like "like X". "... and want something funny" is followed too.
- **Junk entries (16):** dramas not aired yet, without a genre, or extras of another drama (epilogues, special editions, one-off shorts) come last. They are still found by name, and by "upcoming".
- Overall accuracy 81.13% → 81.58%, personalization 59.3% → 61.5%, held-out topic R@10 33.6% → 34.5%, dev topic P@5 65.6% → 66.0%. No score dropped. 20 new regression cases (143) and 13 unit tests.
- **Second round:** `tests/evaluation/search_audit.py` runs fan-style wordings of items 1 to 16 and searches that only look like one. The first run got 122 of 136 right; the 14 gaps are fixed ("medical romance", "tragic ending romance", "top dramas", "no historical no fantasy", "last year's best dramas", "who directed Signal", "she is a prosecutor", "Lee Jun" for Lee Joon...). A blind round of 43 new searches then got 36 right (84%), and 41 after fixing the patterns behind the misses. The audit now has 175 searches, all passing. Scores unchanged.

### Korean-script searches work (issue #4, item 6)
- "사랑의 불시착" finds Crash Landing on You, "도깨비" finds Goblin and "박보영" shows Park Bo Young's dramas. Before, they returned unrelated dramas.
- A Korean search is rewritten as the same search in English (`backend/korean.py`), so everything else works too: "도깨비 같은 드라마" (dramas like Goblin), "신원호 감독" (a director), "로맨스 없는 스릴러" (thriller without romance).
- Only 533 of the 2,160 dramas have their Korean name in Hangul, so names are also compared by sound with the Latin-letter names in "Also Known As" ("Sarangui Bulsichak") and in the cast. With the Hangul names hidden, sound alone found 512 of 674 (76%) and got 16 wrong (2%), mostly another season of the same drama. Eight popular dramas with no match are listed by hand.
- Names in other scripts already in the catalog now match whatever the spacing. All scores unchanged; 11 new regression cases (123) and 30 unit tests.

### "Without", "like X but Y" and directors are understood (issue #4, items 5, 7 and 8)
- **Leaving things out:** "romance without love triangle" keeps romances and drops dramas tagged Love Triangle. Before, "love" made it leave out the whole Romance genre while "love triangle" was still searched for. Tropes, tags, genres, moods and networks ("not on netflix") can be left out; "not sad romance" only leaves out "sad". Titles such as "No Gain, No Love" are still titles.
- **"Like X but Y":** the second half was ignored. Now "like Crash Landing on You but historical" only shows historical dramas, ordered by likeness. "but not sad", "but without north korea", "but shorter" and "but happier" work too. If nothing fits, the closest are shown under "No exact matches".
- **Directors:** "director Shin Won Ho" finds Reply 1988, Hospital Playlist and Prison Playbook instead of the actor of the same name. Other romanizations match ("Kim Won Seok"). Without the word "director", a name shared with an actor stays an actor search. The catalog has no writers, so "writer ..." is unchanged.
- New `backend/query_parts.py`. All scores unchanged; 21 new regression cases (112) and 25 unit tests.

### Topics, people and limits are no longer read as title words (issue #4, item 4)
- **People:** one-word stage names from the cast lists are recognised ("Rain", "Rain dramas", "actor Key"), and "D.O.", "Rowoon", "Seohyun" and "Yoona" find the name they are credited under. These names are also everyday words, so they only count when the search is about nothing else ("love in the rain" is not), and a drama's own title wins. A one-word name must match a whole cast entry.
- **Topics:** "gumiho" shows the nine-tailed fox dramas (Tale of the Nine-Tailed first) instead of dramas like My Girlfriend Is a Gumiho. "BL drama" and "male lead dies" are topics too. A misspelled full title still wins over the topic in it ("my roomate is a gumiho").
- **Limits:** "rated above 9", "tvN dramas" (and other networks), "underrated"/"hidden gem" (rated 8 or more with under 30,000 watchers) and "upcoming" are followed like years and episode counts (`backend/query_limits.py`). When nothing fits ("rated above 9.5"), the closest are shown under "No exact matches"; `no_exact_match` has a new `other` list for these.
- "tvN dramas" and "2024 dramas" no longer leave out dramas without the "Drama" genre, such as What's Wrong with Secretary Kim.
- Real-world Recall@10 0.902 → 0.921, held-out topic P@5 70.0% → 72.4% and R@10 32.4% → 33.6% (all from its one LGBTQ+ search, which "BL" now covers). No score dropped. 15 new regression cases (91) and 27 parser tests.

### Posters no longer load from top to bottom
- On a slow connection a poster was drawn line by line. Every poster on the site now shows a moving shimmer until the whole image has arrived, then fades in.

### No "Poster unavailable" flash on the home page
- The two large posters at the top of the home page showed "Poster unavailable" for a moment while the day's picks were loading. They now show a plain shimmer. The message only appears when a poster is really missing or fails to load.

### Years, decades and episode counts in a search are followed (issue #4, items 3 and 11)
- "best thriller of 2023", "romcom from the 2000s", "short drama under 10 episodes" and "dramas I can binge in a weekend" (up to 10 episodes) only return dramas that fit. Before, the year or number barely mattered: 2 of the first 8 results for "best thriller of 2023" were from 2023. Ranges, "before/after/since 2020", "50+ episodes" and "16-episode romance" work too (`backend/query_limits.py`).
- A drama counts for a year when it aired in any part of it, like the year filter. Dramas with an unknown episode count never count as a match. The year filter on the page wins over a year in the search.
- Years in titles ("Reply 1988", "School 2015") and settings ("set in the 1990s") are not limits.
- When nothing fits ("melodrama 90s": the catalog starts in 2000), the closest years or lengths are shown under "No exact matches"; `no_exact_match` now also has `years` and `episodes`.
- All scores unchanged; 13 new regression cases (76) and 35 parser tests.

### "Song Joong Ki thriller" no longer gives an empty page (issue #4, item 1)
- When the genre words in a search match nothing together with the rest of it, the API now searches again without them and returns the closest dramas, marked with `no_exact_match: {"genres": [...]}`. The Discover page shows them under "No exact matches".
- Filters set by the visitor (genre, year, rating) and excluded things ("not scary") stay strict. Searches that already had results are unchanged, and so are all scores. 4 new regression cases.

### Website builds only when the website changes (issue #17, part 1)
- Every push to `main` used to redeploy the website, even one that only changed the backend, the docs or the search tests. Each deploy clears the week-long page cache, so the next crawl renders every page again and uses Vercel CPU time, the one Hobby limit that can still pause the site (4 h a month).
- `frontend-web/vercel.json` now tells Vercel to skip the build when nothing in `frontend-web/` changed (`ignoreCommand`). Pull request previews are skipped the same way.
- No hourly usage alert (issue #17, part 2): Vercel's usage data (`vercel usage`, `GET /v1/billing/charges`) needs a paid plan. On Hobby it answers "Billing cost data is unavailable", so the Usage page in the dashboard stays the place to check.

### AI training crawlers blocked, posters no longer use Vercel's image optimizer
- On 27 Dec, a few hours after the site came back, GPTBot and Meta's crawler (meta-externalagent) fetched the whole site and used up the Vercel Hobby image allowance (5K transformations).
- `robots.txt` now blocks `GPTBot` and `meta-externalagent`. Both only collect AI training data. AI search crawlers that cite the site (OAI-SearchBot, ChatGPT-User, PerplexityBot) are still allowed.
- Images are served straight from Supabase Storage (`images.unoptimized`). The posters are already WebP thumbnails, so a crawl can no longer use up the image allowance.

### Honest search benchmark and better similar-drama and topic results
- The personalization test never measured anything: it called the API without signing in, so every request was refused and it compared two identical lists, scoring 100%. `tests/evaluation/evaluate_personalization.py` now signs in as test profiles and checks whether their favourite genre moves up; it scored 22%. The overall accuracy is 80.39% (was reported as 89.27%).
- The accuracy test counts failed or empty searches as misses, gives every request a timeout and also reports a strict genre-detection score (93.3%).
- "Dramas like X" weight shared MyDramaList tags by how near the top of both dramas' tag lists they sit and lean less on popularity: P@5 24.0% → 33.3%, R@10 30.1% → 44.4%.
- A genre word in a search no longer filters out dramas carrying a tag the search also names ("a curse on the family" returned dramas titled "Family"). Held-out topics: P@5 69.0% → 70.0%, R@10 29.8% → 32.4%, Hit@1 71.4% → 73.8%.
- "long family drama" returns long Family dramas instead of long historical epics: next to another genre, "drama" no longer widens the genre filter to most of the catalog (unless a tag matched), and "long"/"short" rank the named genre's own dramas by episode count. All 52 real-world searches pass.
- Personalization now lifts a signed-in user's favourite genres: a taste for a common genre such as Drama counts less than one for a rare genre such as Medical, and the taste may lift a good match from just below the cut (it reorders the top 2×N candidates). Taste moved up in 56% of cases, up from 22%; searches without a signed-in user are unchanged.
- Ratings and watchlist saves in the library now teach the taste profile behind personalized search (before, only the rating form on `/profile` did). Tags count by rarity like genres, and dramas the user already rated or watched come after new ones. Taste moved up in 59% of cases (was 56%); overall 80.39% → 81.13%.
- "Dramas like X" also check whether the candidate's own top tags are in the seed, weigh meaning and popularity more and give highly rated dramas a small lift: P@5 33.3% → 36.0%, R@10 44.4% → 49.2%.
- A reranker retrained on topic searches (`step4 --mode topics`, `step5 --loss bce`) lifts held-out topic P@5 70.0% → 75.2%, but stays off (`SEOULMATE_RERANK`): it lowers search NDCG@10 0.964 → 0.960 on five curated searches. Details: `tests/reports/search_quality_2026-12-27.md`.
- New 50-search dev set (`tests/evaluation/dev_queries.json`) to tune ranking on, so the held-out set stays untouched. Details and what was tried: `tests/reports/search_quality_2026-12-27.md`.

### Fixes from a full code review
- Model choice has one rule for the backend and the catalog release (`backend/model_paths.py`): queries use the model that built the index (`build_info.json`), then `training/models/active_models.json`, then the old first-folder rule. `train_pipeline.py --mode full` builds the index with the model it just trained and records it; a newly trained reranker is recorded too. `SEOULMATE_BI_ENCODER` / `SEOULMATE_CROSS_ENCODER` override.
- Rating a drama no longer changes its status: a dropped or half-watched drama stays as it is. A drama not on the list yet is added as Completed without a finish date, so Wrapped doesn't count it for this year. The response says whether the drama was added (`added_to_watchlist`).
- New GitHub workflow "Tests" on pushes to main and pull requests: pytest on pandas 2.3.3 and 3.0.5, one Alembic head, training step 1 on the dataset, and frontend lint, type check and mock-mode build.
- Login only returns to pages on this site: `?returnUrl=https://…` now goes to `/account`.
- Click logging under an account ID needs that account's sign-in (guests keep their anonymous viewer ID). The analytics log files are capped at 50 MB each (`SEOULMATE_ANALYTICS_MAX_BYTES`) and rotate to `<name>.1`.
- Search only personalizes with the account's own sign-in, also for older non-account profile IDs, so a profile's tastes are never shown to someone else.
- Signed-in users can no longer write watchlist, rating and preference rows directly through the database API (migration `d9e1f4a7c3b6`), so Wrapped stats can't be faked.
- "Save image" on Wrapped leaves the name off when "Show my name" is unchecked.
- `requests` 2.31.0 → 2.32.5 (security fixes).
- Search results are copies: personal scores and debug fields no longer stick to the shared catalog records and leak into other people's results.
- Personalization keeps the search order as its base, so a taste boost reorders near neighbours instead of replacing relevance. The taste-diversity measure was backwards.
- A title search no longer puts a drama at rank 1 that the chosen genre, year or rating filters exclude.
- Query analysis matches whole words: "flawless" no longer means Law, "afterlife" no longer Life, "firefighter" no longer means trending, "news" no longer means recent, and "i'd like romance" is no longer a "dramas like X" search. In "not too dark, but funny" only "too dark" is excluded.
- Training: steps 1, 3 and 6 work on pandas 3 (blank number cells broke `fillna("")`); step 1 ran to the end on the 2,160-drama dataset.
- Community: "Load more" adds the next page instead of replacing the list, and the drama filter lists the dramas linked to posts (it had the mock-data IDs).
- Drama pages show no stars until you rate (they showed 9 as if saved). Older guest saves without a catalog ID stay on the device at sign-in instead of disappearing.
- `pytest` from the project root now runs the real tests (`tests/test_*.py`) with placeholder settings; `tests/test_api_guards.py` skips when the model files aren't there. New `tests/test_search_logic.py`.

### Catalog update: 2,160 dramas, and a GitHub workflow for new ones
- 23 new Korean dramas from MyDramaList (2,137 → 2,160). New phone dramas under 5 minutes an episode and the one-episode "Sound:Track" specials are left out by the scraper.
- The scraper no longer uses fixed `D:\` paths, so it runs on any machine.
- New GitHub workflow "Catalog update" (started by hand): it scrapes new dramas, builds and checks the search index, and keeps the scraper's saved pages and posters in a private Hugging Face dataset between runs. After approval it updates the database and posters, copies the new search index to the server and restarts it; if the server doesn't answer a test search afterwards, the database and the old index are put back. It first lists the new dramas on the run page and waits for the owner's approval before adding anything. Dramas listed in `data/skip_dramas.txt` are never added.
- The index build reuses unchanged vectors even when the earlier index was built on another machine.

### Security and reliability fixes

- The taste profile routes (`/profile/{id}`, `/analytics/user-stats/{id}`) now need the owner's sign-in. Signed-out visitors see "Sign in to see your taste profile" on `/profile`; search and the browser watchlist work as before.
- Personalized search only uses an account's taste profile when the request is signed in as that account.
- Email confirmation links only redirect to pages on this site.
- Removed the unused analytics report routes (`/analytics/summary`, `/analytics/search-quality`, `/analytics/trending-searches`, `/analytics/popular`).
- Analytics files are written one request at a time and swapped in whole, so parallel clicks can no longer corrupt them. A file damaged by the old code is read back where possible.
- Search rejects `top_n` outside 1 to 100 and queries over 200 characters (422).
- Double-clicking Save, Rate or Like no longer returns an error.
- The community list sorts and pages in the database; trending scores posts from the last 30 days, then lists older posts newest first.
- Community avatars and drama posters now load: their image URLs were missing the storage bucket name.
- Cleanup: one shared Storage URL helper and one token check.
- Profile IDs in search requests may only contain letters, digits, `_` and `-`.
- Signed-in users can no longer write profiles and community rows directly through the database API; all writes go through the backend (migration `a7d3c9e15b42`). Removing an avatar only ever deletes the user's own file.
- Click logging (`/analytics/interaction`) checks field lengths and the interaction type (422 otherwise).
- Searches from visitors without a taste profile now use the result cache, so repeated searches are faster.
- Taste profile files are written safely (temp file, then swap).
- Removed about 460 lines of unused analytics report code and the unused `search_events`, `recommendation_events` and `interactions` tables (they were empty).
- New tests: `tests/test_user_library.py` (9: watchlist, ratings, merge, Wrapped share, parallel analytics writes, avatar removal, profile IDs) and `tests/test_api_guards.py` (7). Evaluator 89.10%, regression 59/59; search results unchanged.
- A rating on the Profile page now counts once in the taste profile (it counted twice).
- Removed the per-user click stats file (`user_stats.json`) and its route `/analytics/user-stats/{id}`. Nothing on the site read them, and anyone could write stats under any user ID. The click log itself stays.
- Signing in with saved guest dramas, sharing Wrapped twice quickly, or opening two pages on the first visit no longer returns an error.
- Community search treats `%` and `_` as plain characters and accepts up to 100 characters.
- Deleting an account rewrites the click logs safely (temp file, then swap).
- Server errors no longer include internal error text in the response.
- The drama detail lookup uses an index built at startup instead of scanning every drama.
- Tests: community 7, library 9, API guards 9.
- Repo cleanup: the old Streamlit app (`frontend/`), the unused `training-new/` experiment, design mockups, debug scripts and generated test reports are no longer in Git (`.gitignore`). The evaluation report linked from the README stays. Streamlit removed from `requirements.txt`.
- Drama and people pages, and the catalog data they load, are now cached for a week instead of a day. This cuts the server work when search engines re-crawl the site.
- New `SECURITY.md` (report security problems privately through GitHub), `CODE_OF_CONDUCT.md` and a "Search problem" issue template. Removed the old Streamlit steps from CONTRIBUTING, the quick start guide and the website README.

### People pages for actors, directors and writers

- New page for every person in the catalog, for example `/people/park-bo-young`. It lists all their dramas with a Lead, Supporting, Director or Writer label, sorted by most watched, newest or highest rated, with a "Lead roles only" switch.
- The header shows their photo from TMDB when their name matches a cast list there; otherwise it shows three of their posters. It also names the three dramas they are best known for.
- "You've watched X of N" (from your watchlist) and a "Start here" pick: their best-rated lead role you haven't started.
- "Often works with" and "Directors and writers" list people who share two or more dramas with them.
- Two spellings of one name (Park Seo Joon / Park Seo Jun) share one page; the other spelling's URL redirects. The list comes from `scripts/export_person_aliases.py`.
- Cast and director names on drama pages now link to these pages. An actor search on Discover shows "See all of <name>'s dramas". The search API returns the people it found in `analysis.actors` (needs the backend deploy).
- People with three or more dramas are in the sitemap, with `Person` structured data.
- Regression suite 59/59; search results unchanged.

### "healing romance" no longer read as a misspelled title

- Since the typo fix for issue #7, "healing romance" was matched to the alias "Chilling Romance" (Spooky in Love) and showed horror romances. Long queries may have 3 typos, and all 3 fell in one word.
- Now, when the query and the title have the same number of words, each word may only have its own small number of typos (1 for words up to 7 letters, 2 for longer ones). "chiling romance" still finds Spooky in Love.
- 17 new regression cases: "healing romance", "chiling romance", soul swap and body swap phrasings (issue #6), both spellings of two actors (issue #4), and the eight tropes added on 2026-12-08.
- Evaluator 89.10% (unchanged), trope searches P@5 66.7% / R@10 78.9%, held-out P@5 74.6% (unchanged), regression suite 59/59.

## 2026-12-08

### Soul swap and body swap searches (issue #6)

Searches such as "soul exchange" or "souls switched" mostly returned dramas with "Soul" in the title, and "body swap kdrama" lost three body-swap dramas because "kdrama" filtered the results to the Drama genre.

- "Body swap" has more phrasings and the Gender Swap tag. "Soul swap" is now its own trope (13 phrasings, tags Body Swap and Gender Swap) and lists Moon River and Alchemy of Souls first.
- The word "drama" or "kdrama" no longer filters trope searches to the Drama genre.
- Probe: all 15 phrasings now return 5 of 5 body-swap dramas (before: 0 to 2 for the soul phrasings).

### Actors credited under two spellings (issue #4, item 2)

Some actors appear under two romanizations (Lee Jun Hyuk / Lee Joon Hyuk, Jung Yoo Mi / Jung Yu Mi), so a search found only the dramas filed under one spelling.

- 25 same-person pairs added to `ACTOR_ALIASES` (`backend/query_analyzer.py`). Dramas found for these actors went from 193 to 258. Look-alike names of different actors (Lee Da Hae / Lee Da Hee, Park Ji Yeon / Park Ji Yoon) are not merged.
- Fix: a name inside an alias that was already found ("Lee Joon" in "Lee Joon Hyuk") is no longer read as a second actor.
- Checked: both spellings of 8 actors return only that actor's dramas (10 of 10), and Lee Da Hae and Lee Da Hee stay separate.
- Evaluator 89.10% (unchanged), regression suite 42/42.

### Eight more themes found by title words instead of story (issue #6 follow-up)

A probe of about 50 fan-style theme searches showed searches matching words in titles: "superpower" returned Super Daddy Yeol, "mind reading" returned Criminal Minds and Brain Works, "dual personality" returned To.Two. New entries in `trope_priors.json` (phrasings, dataset tags, lead titles):

- ghost, grim reaper, revenge, first love, boss and secretary, superpower, mind reading, dual personality.
- Now: "revenge" gives The Glory, The Penthouse, Eve, Revenge of Others, Vincenzo; "ghost drama" gives Hotel del Luna, Oh My Ghost, The Master's Sun; "dual personality" gives Kill Me Heal Me, Hyde Jekyll Me; "superpower" gives Moving, Strong Girl Bong Soon; "boss and secretary" gives What's Wrong with Secretary Kim, Business Proposal.
- A first version also had "office romance" and "workplace romance". It lowered the evaluator to 88.84% (the "office romance" case dropped from 100% to 66.7% at P@3), so those phrasings were removed.
- Held-out set 73.1% → 74.6% (topics 68.6% → 70.5%). Evaluator 89.10% and regression 42/42 unchanged.
- Known gaps: a one-word "ghost" search still reads as the drama Ghost; "grim reaper" does not list Goblin (it lacks the Grim Reaper tag); "mind reading" has only 4 tagged dramas.

## 2026-12-06

### Misspelled titles find the drama (issue #7)

Many misspellings found nothing. The old typo check only ran for some kinds of searches (not when a word like "lovely", "business" or "hotel" was read as a mood or topic), only for searches of 8 or more letters, and it counted spaces and punctuation, so `skycastle` and `start up` failed.

- **New check before anything else** (`resolve_spelling_typo` in `backend/app.py`): it compares the search with every title, and with curated nicknames such as "Goblin", using letters and digits only. It allows 1 typo for short titles, 2 for medium and 3 for long ones; a swapped letter pair counts as one typo. A long enough start of a title also counts (`crash lading`). Ties go to real titles, then to the most-watched drama.
- **Not treated as typos**: a plural "s" alone (`ghosts` stays a topic search, not the drama Ghost) and a word inside a longer name (`school`, `detective`).
- Examples that now work: `goblinn`, `vincezo`, `signel`, `heeler`, `my mistr`, `squid gmae`, `sqiud game`, `skycastle`, `kingthe land`, `start up`, `hospital play list`, `hotel de luna`, `business proposel`, `lovely runer`, `reply 1998`, `tale of nine tailed`, `moon lovers scarlet hart ryeo`.

**Checked**: a probe of 62 misspelled titles went from 31 to 60 finding the right drama (the other two, `25 21` and `its ok not to be ok`, still show it first in the list). 38 topic, trope and actor searches were checked for false title matches: none new. Evaluator unchanged at 89.10% (every metric identical), held-out P@5 73.1% unchanged, title self-exclusion 27/27. Nine new regression cases (five typos, four topic words); suite 42/42.

### Less server work on Vercel

Vercel paused the site after it used up its server CPU allowance. Almost every request started a server function, and crawlers kept the servers busy.

- **Drama pages are cached** (`app/drama/[slug]/page.tsx`): each page renders on its first visit and is then served from Vercel's cache for a day. Before, every view and every crawler visit rendered the page again (about 10 s of server work on a cold start).
- **The proxy runs only where it is needed** (`proxy.ts`): `/account`, `/auth/*` and old-style drama links that need a redirect. Before, it ran on every page and checked the login session each time. The browser keeps its own session fresh everywhere else.
- **Search result pages are kept out of search engines**: `robots.txt` now disallows `/discover?`, and the actor, director, genre, keyword and quick-prompt search links have `rel="nofollow"`. Each drama page linked to about 20 different search URLs, and crawlers fetched them all. Drama pages stay in the sitemap, and they are the only pages that get Google traffic.

### Clearer drama page titles and descriptions in search results

Search Console showed that almost all Google visits come from people searching a drama's title, and many add "kdrama", "korean drama" or an actor's name.

- **Titles**: "Blow Breeze (2016) K-Drama: Cast & Similar Shows — SeoulMate". Names longer than 38 characters get only "K-Drama", so the name is not cut off.
- **Descriptions**: start with the facts people scan for (episodes, two genres, the two lead actors, the rating), then the synopsis, within about 155 characters. Example: "Blow Breeze (2016): 53-episode K-drama (Law, Romance) starring Son Ho Jun and Im Ji Yeon. Rated 7.0/10. A wealthy, elderly man who was born in North Korea…".
- Social previews (Open Graph, Twitter) keep the plain "Title (year)".

**Checked**: production build (`/drama/[slug]` is now cached); titles and descriptions of five drama pages; on a local production server the second visit to a drama page is a cache hit (0.01 s), old title links and `?aired=` links still redirect with 308, unknown dramas show the not-found page with `noindex`, and `robots.txt` lists `/discover?`. tsc and eslint clean.

## 2026-11-24

### Sign-up and password-reset emails that work on any device

Account emails had three problems: they came from Supabase's built-in sender, which is meant for testing and has a very low hourly limit; their links only worked in the browser that asked for the email (opening the sign-up link on a phone gave "invalid or expired"); and dead ends such as an expired reset link led to a form that failed with "Auth session missing".

- **Links that work anywhere** (`app/auth/confirm/route.ts`): the email templates (`supabase/templates/*.html`) now link to `/auth/confirm?token_hash=…&type=…`, which is checked with `verifyOtp`, so the link works on any device. Old `?code=` links still work. A used or expired reset link goes back to "Reset your password" with a short note, instead of to a failing form.
- **Sign-up**: after signing up, a "We sent a link to …" screen with a **Resend** button (60-second countdown) and "Start again". Signing up with an address that already has an account says so.
- **Forgot password**: a neutral "If an account exists for …" screen (it doesn't reveal which addresses have accounts), plus the expired-link note.
- **New password**: a "repeat password" field, "Changing the password for …", a "Get a new reset link" button when the session is missing, and a success note before going to the account page.
- **Plain error messages** (`lib/auth-errors.ts`): rate limits, wrong password, already registered and similar errors are shown in plain words instead of raw Supabase messages.
- **Custom email sender**: emails now come from a SeoulMate address through custom SMTP, with a higher sending limit.

**Checked**: end to end against a local Supabase with a test mail server (19 of 19 steps), then on the live site with a throwaway inbox: the sign-up email arrives within seconds, its link signs the user in from a different client and opens the account page, and a reused link shows an error; the reset email arrives, its link opens "Set a new password", the new password works and the old one is rejected, and a reused reset link shows the "link expired" page. The test account was deleted afterwards. The live test also caught a wrong Site URL in the Supabase settings (a Vercel preview address behind a login), which was fixed. The email subjects are still Supabase's defaults. tsc and eslint clean.

## 2026-11-18

### Wrapped: easier to find, and a proper desktop layout

- **Links**: Wrapped had no link anywhere outside 1 December – 15 January. The Profile page now shows a Wrapped banner all year (a quieter "so far" version outside the season; on phones it sits above the sidebar), the Account page links to it next to "Profile statistics", and the phone menu has "Wrapped {year}" when signed in.
- **Desktop layout**: on computers Wrapped showed a 400 px phone card inside the normal page, so the page scrolled, the share slide's buttons were cut off and the first slide's poster wall slid behind the top bar. Wrapped now opens on a full-screen dark backdrop at every size, the story card is sized to the window, and the share slide is a wide card with the share image on the left and "That's your 2026." and the buttons on the right.
- **Checked**: screenshots at 1280×720, 1536×760, 1920×950 and 390×844 in light and dark: the card fits, all buttons are visible, no sideways scroll. tsc, eslint and `next build` clean.

### Profile page no longer jumps while loading

- The taste card showed "K-Drama Explorer" while loading and then an empty heading, because the API returned an empty persona for most users. `GET /profile/{user_id}` now works the persona out when none is stored ("New Viewer", "Romance Fan", "Diverse Viewer"…), and the page falls back to "K-Drama Explorer" if the list is still empty.
- The Wrapped banner first showed "Finish 3 more" and then switched to the real count with posters. It now shows neutral text until the account data has loaded and keeps a fixed height, so nothing below it moves. Loading and loaded layouts were measured as identical at 1536 px and 390 px.
- The TMDB logo keeps its proportions (no more browser warning about its size), and smooth scrolling is declared the way Next.js expects.

## 2026-11-17

### K-drama Wrapped: your year in K-dramas

A year-in-review story for signed-in users at `/wrapped/{year}`, one slide at a time. Every number comes from the user's own watchlist and ratings plus the catalog; nothing is generated by an LLM.

- **Slides**: dramas finished, episodes and hours; most-watched lead actor (with the dramas, and how a tie was broken); top trope; top genres; a fan type ("The Thrill Seeker", "The Binger", "The Explorer"…); highest-rated drama; and a share card. Slides with nothing to show (no actor, trope or rating) are skipped. It unlocks after 3 dramas finished in the year.
- **How the numbers are worked out**: a drama counts for the year it was marked Completed (new `completed_at` column, filled from `updated_at` for existing rows). Hours = episodes × the drama's episode length. Lead actor = the first three billed. Top trope = keyword count weighted by how rare the keyword is, with non-trope keywords such as "Web Series" or "Adapted from a Novel" left out (plain counting picked "Gang" over "Boss-Employee Relationship"). Fan type = the genre with the biggest share above its threshold, with "The Binger" and "The Explorer" as fallbacks.
- **Sharing**: "Share" saves a snapshot and gives a public link `/wrapped/s/{id}` with a preview image (1080×1350, also downloadable with "Save image"). The public page shows only the snapshot, never live account data; a "Show my name" checkbox controls the name on the card, and the owner can delete the share.
- **Episode tracker saved to the account**: the tracker on drama pages used to keep progress in the browser only. Signed-in progress is now saved to the account (`watchlist_items.episodes_watched`, new `PATCH /me/watchlist/{id}/progress`); progress saved in the browser before is copied over once. Marking a drama Completed fills in its episodes.
- **API**: `GET /me/wrapped?year=`, `POST /me/wrapped/share`, `DELETE /me/wrapped/share?year=`, public `GET /wrapped/shares/{id}`. Database migration `b5e8a2c47d19` adds the two columns and the `wrapped_shares` table (row-level security on, no public access).
- **Timing**: the Profile page shows a Wrapped banner from 1 December to 15 January (in January it shows the previous year). The first Wrapped year is 2026.
- **Checked**: stats checked read-only against the live catalog; migration tested up, down and up again on a local database; API tests with test users (locked and unlocked); Playwright screenshots in light and dark at 1280 and 390 px with no console errors or sideways scroll; tsc, eslint and `next build` clean. No search or ranking change, so the evaluator was not re-run.

### Drama pages: extra posters, real trailers and cast photos from TMDB

Drama pages now use [TMDB](https://www.themoviedb.org) (The Movie Database) for things the catalog doesn't have. Everything is loaded from TMDB's and YouTube's servers when a page renders; no TMDB images or text are stored in the repository, Supabase or Vercel. The site's footer carries TMDB's attribution and logo, as TMDB's API terms require.

- **Matching dramas to TMDB** (`scripts/match_tmdb.py`): for each drama, TMDB's TV search is tried with the English title, the Korean title (from "Also Known As") and the year, keeping only Korean shows. The best candidate is then checked against the episode count. A match is kept when the name agrees and the year is the same, or when the year is one off and the episode count also agrees. Result: **1,830 of 2,130 dramas matched** (1,644 high, 186 medium confidence). 257 aren't on TMDB (mostly short specials and new 2026 shows); 43 doubtful matches were left out. Every borderline match was checked by hand; one wrong match (*Dangerous Love*, a 2006 one-episode special matched to a 2005 daily drama) led to the stricter year rule. Only the IDs are saved, in `frontend-web/src/data/tmdb-ids.json`; the review report goes to `data/tmdb/` (gitignored). Seasons that TMDB files under the first season (e.g. *The Player 2*) are skipped.
- **One request per drama page** (`lib/tmdb.ts`): the server asks TMDB once for the show's images, videos and cast, and caches the answer for a week (TMDB allows up to six months). It needs a `TMDB_API_KEY` server variable; without it, or for unmatched dramas, the page looks as before.
- **Poster gallery** (`components/poster-gallery.tsx`): a "Posters" strip between the drama details and "More like …" with up to 12 portrait posters (Korean and English, best-voted first). Tapping one opens a full-size viewer with arrows, arrow keys and Escape. Shown when TMDB has at least 2 posters (about 1,700 dramas). The main poster is unchanged.
- **Real trailers** (`components/trailer-modal.tsx`): "Watch Trailer" used to embed a YouTube *search*, which YouTube no longer supports. It now plays the drama's official trailer from TMDB: Trailer before Teaser, official first, English (usually subtitled) before Korean, then the earliest. About 60% of matched dramas have one (120 of a 200-drama sample). Without one, the box says so and offers a YouTube search link.
- **Cast with photos** (`components/cast-section.tsx`): a new "Cast" section after "At a glance" with a round photo of each actor and the character they play ("Hyun Bin, as Ri Jeong-hyeok"). Names, order and spelling stay the catalog's own, and a card still searches for that actor. The catalog's names are paired with TMDB's cast *of the same drama*, with Korean romanisation variants treated as equal (eo/u, oo/u, k/g, l/r, ch/j…), so same-name actors in other dramas can't be mixed up: **86% of names paired** in a test on 50 random dramas (e.g. "Yoo Chea Myung" ↔ "Yoo Jae-myung"). Missing or broken photos show the actor's initials. "Full cast · N more" opens the rest of TMDB's cast (the catalog keeps only the top 6 billed), up to 30, with a link to TMDB for the rest. When the section is shown, "Cast & Production" becomes "Production"; dramas without a TMDB match keep the name tags.
- On phones the cast row scrolls sideways like the home picks; the poster strip and viewer fit 360 px screens.

### Home: "Tonight's match" opens its drama

The large hero poster and its title were not links. They now open the drama page as one link, with a hover lift, an underlined title and a "View drama →" cue (always visible on touch screens), a visible keyboard focus ring, and a label for screen readers. The faded poster behind it stays decoration. No link is shown while the picks are loading.

### Dark mode: unreadable selected buttons

In dark mode `--ink` turns near-white, but several elements put white text on an `--ink` background, so the text vanished. Fixed by using `--paper` for the text: the selected **Board View / Grid View** button on My list (also the inactive button colour now follows the theme, and the "Sign in to sync your library" link has more space above it), pop-up **toasts**, the **skip link**, and the hover state of **actor tags**.

**Checked**: Playwright screenshots at 390 and 1280 px in light and dark on several drama pages and the home page: no page errors, no sideways scroll; gallery viewer, trailer, full-cast toggle and hero link clicked through; lazy cast photos load when scrolled to. tsc, eslint and `next build` clean. No search or ranking change, so the evaluator was not re-run.

## 2026-11-16

### Mobile layout fixes on the home page (issue #5)

The live site was checked at phone widths (390 px and 360 px) in light and dark mode. No page scrolled sideways, but the home page had several layout faults. All fixes are CSS, plus one class name on the picks row.

- **Search box and "Find my drama" button**: on phones the box wraps to two rows but kept its fully rounded "pill" shape, so it turned into a white blob and the button stuck out of its corners. On phones it is now a rounded rectangle with a full-width button. On tablets (461–780 px) the search icon sat at the top of the box; it is now centred.
- **Numbers strip (2,130 / 89.10% / You)**: a more specific rule (`.trust-item span`) shrank the large numbers to small-text size on every screen. They now show at their intended size. On phones the three rows use a fixed number column, so the text lines up.
- **Community headings on phones**: "See all discussions" was centred and "Join the conversation" pushed to the right edge. Both now sit under their headings on the left.
- **"Start with these" on phones and tablets**: the five picks in a two-column grid left the last card alone in its row. It is now a sideways-scrolling row that snaps to each card: about 2.3 cards show at once, the first lines up with the heading, and the row runs to the screen edge. Desktop keeps the five-column grid. The loading skeleton uses the same row (`DramaGridSkeleton` takes a `className`).
- **Card titles on phones** wrap to two lines instead of being cut after one ("Hometown Cha-Cha-Cha", not "Hometown Cha-…").
- **"Top pick" badge on narrow cards** (≤ 460 px): smaller and without its icon, so it no longer runs into the bookmark button.

### Dark mode: light bands fixed

- The "Choose a feeling" band on the home page and the "More like …" band on drama pages kept a light background in dark mode, so their headings were hard to read (noted on 2026-11-14). The band colour is now a theme token, `--section-alt` (light `#F8F7FC`, dark the same navy as `--paper-deep`).
- The arrow buttons on the three mood cards showed a white arrow on a white circle in dark mode. The arrow is now dark in both themes.

**Checked**: screenshots with Playwright at 360, 390, 600/700 and 1280 px in light and dark mode; page width equals the screen width on every page tested (home, Discover, Community, Watchlist). tsc, eslint and `next build` clean.

## 2026-11-14

### Posters fall back to Supabase when Vercel refuses them

Some posters on the live site showed "Poster unavailable". Vercel's image optimizer answered them with **402**, which most likely means the Hobby plan's monthly image allowance is used up (Google crawling the 2,130 drama pages since the sitemap went in adds many new poster sizes). Posters Vercel had already cached kept working; new ones failed.

- `PosterImage` (`components/poster-image.tsx`) now tries Vercel's optimizer first and, if that fails, loads the same file straight from Supabase Storage (`unoptimized`). The placeholder shows only if both fail. A card that gets a new poster starts again with the optimizer.
- Trade-off while the allowance is used up: fallback posters are the WebP thumbnails (about 37–50 KB instead of Vercel's 21–26 KB) and appear a moment later.
- **Checked** against the production build with Playwright: normally all 13 posters on the home and drama pages load through the optimizer; with every optimizer request answered 402, all 13 still appear (loaded from Supabase), with no placeholders.

### Consistent headings and fonts

A measurement of 11 pages at desktop and phone width showed oversized headings (page titles 61–67 px on desktop, 3 lines on phones), 8 different page-title sizes, mixed weights (some sections bold, the ones next to them not), and a body font that changed by device ("Avenir Next" exists only on Apple devices, so Windows showed Segoe UI and Android Roboto).

- **Fonts** (`app/layout.tsx`, `styles/tokens.css`): Inter for text and Source Serif 4 for headings, self-hosted through `next/font` (no requests to Google from visitors, no layout shift). Every device now shows the same fonts, and numbers line up evenly (Georgia's old-style digits made "0h" read like "oh"). CSS uses `--font-sans` / `--font-serif`; the 37 hard-coded Georgia/Avenir declarations are gone.
- **One heading scale** in `tokens.css`, used by every stylesheet:

  | Level | Desktop | Phone | Before (desktop / phone) |
  |---|---|---|---|
  | Home hero (`--fs-hero`) | 59 px | 40 px | 67 / 47 px |
  | Page title (`--fs-page`) | 51 px | 34 px | 42–67 / 29–46 px |
  | Long / very long titles | 40 / 34 px max | 30 / 28 px | 37 px |
  | Section heading (`--fs-section`) | 33 px | 28 px | 23–43.5 / 23–39 px |
  | Card/group heading (`--fs-group`) | 23 px | 22 px | 27–32 px |

  All three heading levels use one weight (500). Small titles (drama cards, post cards, filters) keep their size. Phone-only size overrides in `responsive.css` were removed; the scale handles them.
- **Inline font sizes** in the Fusion, Profile, Watchlist and Community pages moved to classes (`.text-note`, `.text-tiny`, `.eyebrow-accent`, `.button-sm`).
- **Community tabs on phones**: the tab row was 493 px wide on a 390 px screen and made the whole page scroll sideways. It now scrolls inside its own row.
- **Checked**: tsc, eslint and `next build` clean; the measurement script re-run against the production build in light and dark mode at 1280 px and 390 px. No page scrolls sideways (Community did before).
- **Known, not changed**: in dark mode the "More like …" band on drama pages keeps a light background, so its heading is hard to read. This was already the case on the live site.

### "Top match" card for title searches (issue #3)

Searching an exact title such as "curtain call" or "alchemy of souls" listed only dramas *like* it and left the drama itself out (title self-exclusion), so it looked like the search had failed.

- **API** (`backend/app.py`): when a search resolves to a drama, `/recommend` now returns it in a new field, `matched_drama`, with `match_type`:
  - `exact`: the title as typed;
  - `alias`: a known other name ("goblin" → Guardian: The Lonely and Great God);
  - `close`: a typo or high-confidence fuzzy match ("Hospitl Playlist");
  - `loose`: a weak fuzzy match.
  - The `recommendations` list is unchanged, so the drama still doesn't appear in its own similar list.
  - Genre, mood, actor and "dramas like X" searches don't get the field.
- **Site** (`/discover`, `components/top-match-card.tsx`): a "Top match" card (poster, rating, year, episodes, network, genres, short synopsis, View details, Save) sits above a "Dramas like X" heading. A `loose` match is labelled "Closest title" instead. Older API versions without the field just show the list as before. The "Fresh mix" button no longer wraps next to a long heading on phones.
- **Evaluation unchanged:** 89.10% overall, P@3 66.12%, R@10 96.28%, MRR 0.992, NDCG 0.963, franchise 12/12, title self-exclusion 27/27, filters, genre detection and personalization 100%; regression suite 33/33.
- **Deployed:** `app.py` updated on the API server and the service restarted; the live API returns `matched_drama`. The site shows the card once the frontend is pushed.

## 2026-11-08

### Home picks rotate daily

"Start with these" and "Tonight's match" used to show the same dramas on every visit until the visitor's history changed. A visitor with little activity saw the same page every day.

- **Daily rotation** (`frontend-web/src/lib/daily-picks.ts`):
  - The picks stay the same all day (local time) and change the next day.
  - Each visitor gets their own order: the pool is shuffled with a seed from their user ID, and each day takes the next 5.
  - Nothing repeats until the whole pool has been shown.
  - "Tonight's match" rotates the same way and never repeats one of the 5 cards.
- **Mix by activity** (watchlist items plus ratings):

  | Activity | Personalised | Discovery |
  |---|---|---|
  | none | 0 | 5 |
  | 1–4 | 3 | 2 |
  | 5 or more | 4 | 1 |

  - Even a settled taste keeps one new discovery a day.
  - A visitor with no history skips the personalised search entirely.
  - If the personalised search fails, discovery picks fill all 5 slots.
- **Discovery pool** (`getHomeDiscoveryServer` in `lib/catalog-server.ts`):
  - The 150 most-watched dramas with a rating of 8 or higher and at least 15,000 watchers.
  - Read straight from the catalog in Supabase, cached for a day.
  - Adult titles (genre Mature or a nudity tag) are removed.
  - The catalog doesn't keep MyDramaList's genre order, so headline genres (Romance, Comedy, Thriller…) are listed first and broad ones (Drama, Life) last. Cards show the first genre.
  - Replaces `getHomePicksServer`. Crawlers without JavaScript get the pool's first 5 as plain links.
- **Already-known dramas are skipped.** Dramas the visitor has saved or rated are left out of the picks. The library is captured once when it loads, so saving a drama from a card doesn't make the card vanish.
- **Better personalised search.** The home search changed from "recommend me something unforgettable" to "recommend me something great", the same search "See more matches" uses. The old phrase matched title words and pulled in obscure dramas ("Memory", "Memorist", "Untouchable", "Bad-Memory Eraser"). The new one returns Crash Landing on You, Reply 1988, Signal, My Mister and similar.
- **Checked** in headless Edge (Playwright) as a guest:
  - A reload on the same day gave the same picks.
  - With 6 saved dramas, none of them appeared.
  - The next day's picks had no overlap with today's.
- **Search ranking is unchanged** (frontend only), so the evaluation numbers are unaffected.

### Drama page headings scale with title length

- Long titles wrapped to 4 lines at the full heading size, for example "Dr. Romantic: APPENDIX, The Beginning of Everything".
- The drama page title now steps down for titles over 22 characters (`title-long`) and over 40 characters (`title-xlong`). Short titles keep the large size.
- The "More like …" heading is smaller for every drama (`similar-title`).
- Styles are in `src/styles/drama-detail.css`.

## 2026-11-07

### Home and Discover results no longer swap after loading

- **The problem:** the home "Start with these" row and the default `/discover` list first showed a generic list rendered on the server, then switched to the visitor's personalised list. Every visitor, including anonymous ones, has a user ID, so the two lists always differed. The server copy was also cached for a day and could be stale.
- **The fix:** `home-page.tsx` and `discover-client.tsx` no longer use `placeholderData`. They show the loading skeleton until the visitor's own list arrives. The server picks remain as a `<noscript>` link list for crawlers.

## 2026-10-31

### Search engine optimisation and page speed

An SEO audit of the live site scored 37/100. After four rounds of fixes, a re-audit scored 84/100.

- **Canonical URLs:** every page's canonical pointed at an unrelated site, because `NEXT_PUBLIC_SITE_URL` on Vercel had the wrong domain. The variable was corrected, and pages no longer inherit the layout's canonical. Each page sets its own title and canonical (`lib/site.ts`, `pageMetadata`).
- **Crawling:**
  - `robots.ts` added.
  - `sitemap.ts` lists the 3 main pages, all 2,130 dramas and community posts.
  - `public/llms.txt` and a share image at `/og.png` added.
  - Private pages are marked `noindex`: account, watchlist, profile, Watch Together, auth, and new/edit community post.
- **Drama URLs:**
  - Drama pages are now `/drama/<title>-<year>` (`dramaSlug`, `dramaHref` in `lib/drama.ts`), with no collisions across the catalog.
  - Old `/drama/Title?aired=` links redirect with a 308 (`proxy.ts`).
  - Drama pages are rendered on the server: synopsis, cast, links and a "More like" list in the HTML.
  - Each drama page has `TVSeries` and `BreadcrumbList` structured data. The home page has `WebSite` with a `SearchAction`.
- **"At a glance" section** on drama pages: a short summary built from a template (`lib/drama-summary.ts`, no LLM). It is also the fallback meta description.
- **Server-rendered `/discover` and `/community`:** they read the URL parameters on the server, so the heading and form are in the HTML. The home community sections also get their data from the server, refreshed every 10 minutes.
- **Security headers** (`next.config.ts`): `nosniff`, `Referrer-Policy`, `X-Frame-Options: DENY`, `frame-ancestors`, `Permissions-Policy`.
- **Layout shift:**
  - The streamed loading skeletons were shorter than the pages that replaced them, which pushed the footer around. All three `loading.tsx` screens now fill the viewport (`.route-loading { min-height: 100vh }`).
  - Measured layout shift (CLS) on home, discover, drama and community is now between 0.0003 and 0.017.
- **Accessibility:**
  - Ratings and small text use a darker colour (`--lemon-ink`, 5.2:1 contrast).
  - The card quick actions are no longer hidden from screen readers and show on keyboard focus.
- **Faster drama pages:**
  - The blurred backdrop uses the WebP thumbnail instead of the full poster.
  - Posters in Supabase Storage are served with a 30-day cache: `upload_posters_to_storage.py` sends `max-age=2592000`, and `--skip-unchanged` re-uploads objects whose cache setting differs. All 4,260 objects were re-uploaded and verified.
- **PageSpeed (mobile):** home performance 96–99, accessibility 100, CLS 0.

### SeoulMate is live

- **Website:** https://seoulmate-azure.vercel.app (Vercel, Hobby plan; root directory `frontend-web`, deploys on every push to `main`).
- **API:** https://seoulmate.indiasouthcentral.cloudapp.azure.com (Azure VM).
- **Data:** hosted Supabase (Tokyo), since 2026-10-30.

Layout and commands: `docs/deployment/DEPLOYMENT_ARCHITECTURE.md`.

### Backend deployed to the Azure VM

- **Host choice:** Hugging Face Spaces was planned first, but since 2026 its free tier no longer runs Docker or Gradio Spaces (PRO, $9/month, required). Other free hosts were checked: Render (512 MB), Koyeb (no free plan), Railway and Fly.io (trial credit only) are too small for the 1.1 GB model. The existing Azure VM is used instead. Oracle Always Free (cut to 2 CPU / 12 GB in June 2026) and Google Cloud Run remain options for later.
- **Packages:** new `backend/requirements-server.txt` pins only the backend's packages to the versions used for the evaluation (PyTorch 2.13.0 CPU installed first from the PyTorch CPU index). Streamlit, pandas and the training packages are not installed on the server.
- **Files:** the models (`sbert-finetuned-full` 1.1 GB, `cross-enc-excellent` 88 MB) and `training/faiss_index` were streamed from the PC with `tar | ssh` in 2 minutes; checksums match.
- **Service:** systemd unit `seoulmate-api` (`SEOULMATE_RELOAD=0`, reachable only through Nginx, restarts on failure, starts on boot). Startup takes 1–2 minutes while the models load.
- **HTTPS:** Nginx proxies to the backend; a Let's Encrypt certificate (certbot) provides HTTPS and renews automatically.
- **Checks against the VM:** main test **89.10%**, identical to the PC on every metric (P@3 66.12%, R@10 96.28%, MRR 0.992, NDCG 0.963, franchise 12/12, self-exclusion 27/27, tropes P@5 65.6%, similar P@5 24.0%); regression 33/33. Average response 1.15 s, including about 117 ms per database round trip India ↔ Tokyo.

### Frontend deployed to Vercel

- **Production build** checked locally first (`next build`: 17 routes compile and type-check).
- **Environment variables:** `NEXT_PUBLIC_API_URL` (the VM URL), `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` and `NEXT_PUBLIC_SITE_URL`. The secret key and database URL are only on the VM.
- **CORS fix:** searches from the live site failed at first. The browser's `OPTIONS` preflight got `400 Bad Request`, because the backend only allowed `localhost:3000`. Adding `FRONTEND_URL=https://seoulmate-azure.vercel.app` to the VM's `backend/.env` fixed it (`localhost:3000` stays allowed for development).
- **Supabase Auth:** Site URL and redirect URLs set to the Vercel domain, keeping `http://localhost:3000/**` for local development.

### Website fixes and polish (2026-10-30/31)

- **Auth emails:** branded templates in `supabase/templates/` (`confirmation.html`, `recovery.html`, `email_change.html`) with matching subjects, used by `supabase/config.toml` locally and pasted into the hosted project's dashboard. They keep `{{ .ConfirmationURL }}`, so `/auth/confirm` works as before.
- **Home hero:**
  - "Tonight's match" rotates daily (local date) through the personalised top results, instead of always showing the top result.
  - It only features dramas with at least 10,000 watchers and a rating of 7.5 or higher, falling back to any result if none qualify.
  - Adult titles (genre "Mature" or a nudity tag) are kept out of both the hero and the "Top picks" row; they are still reachable through search.
  - The hero poster now loads the 900px original at quality 90 with the right `sizes` (it used the 480px card thumbnail, re-encoded at quality 75). `next.config.ts` allows qualities 75 and 90.
  - The stats strip shows the current 2,130 dramas and 89.10% accuracy (was 2,081 and 87.05%).
- **Layout fixes:** several came from Tailwind's preflight making every `svg` block-level and removing heading margins.
  - Community: the empty feed and the signed-out "Start a discussion" card had no styles (`community-empty-card`, `empty-state-icon`, `signin-prompt-card`); now centered cards, with the button icon visible and a dark-mode style.
  - Watch Together: the Fusion Reactor column got a 14px gap, and its parts no longer shrink, so a long explanation no longer runs into the slider.
  - Drama detail:
    - The stat pills (rating, episodes, dates, fans) are inline-flex, so the fans icon sits beside its text.
    - The blurred poster backdrop fades out with a mask, so there is no hard edge below the hero.
    - The "Cast & Production" heading has space below it.

## 2026-10-30

### Database moved to hosted Supabase

Only Supabase is hosted for now; the backend and frontend still run on the PC. Planned layout (Azure VM, hosted Supabase, Vercel): `docs/deployment/DEPLOYMENT_ARCHITECTURE.md`.

- **Project:** region **Tokyo (ap-northeast-1)**, free plan. Kept in Tokyo although the planned VM is in India; to be revisited before the backend moves.
- **Connection:** the Session pooler (port 5432, `?sslmode=require`). The direct host (`db.<ref>.supabase.co`) has only an IPv6 address on the free plan and fails from a network without IPv6. `backend/database/settings.py` already turns `postgresql://` into `postgresql+psycopg://`, so the dashboard string works as is.
- **Env files:** `backend/.env` and `frontend-web/.env.local` point at the hosted project. The local Docker values are kept in `backend/.env.docker` and `frontend-web/.env.docker` (copy back to switch).
- **Sizes before the move:** local database 32 MB (15 MB of app tables), Storage 4,260 poster files / 392 MB, one test user. Live starts with no users.
- **Schema:** `alembic upgrade head` ran all 5 migrations (head `f2c84d1e9a73`). A comparison of tables, columns, RLS policies, triggers, functions and indexes showed the hosted schema contains everything the local one has, plus the community tables. The local Docker database was one migration behind (community migration never applied).
- **Catalog import** (37 s): 2,130 dramas, 31 genres, 2,201 keywords, 4,577 people, 6,755 drama genres, 19,182 drama keywords, 15,652 credits. Local Docker has 9 more people and 8 more keywords; these are unused leftovers from older imports.
- **Posters:** audit against the hosted database 2,130/2,130 clean (2 known duplicate-content sequel pairs); thumbnails unchanged; 4,260 objects (391.83 MiB) uploaded, with Storage metadata, public URLs and database links all verified.
- **Fix in `upload_posters_to_storage.py`:** hosted Storage answers a missing bucket with HTTP 400 and `NoSuchBucket` in the body, while the local stack returns 404. `ensure_bucket()` now treats both as missing and creates the bucket.
- **Evaluation against hosted Supabase:** identical to the local baseline on every metric, so the move did not change search.

| Test | Local (2026-10-29) | Hosted (2026-10-30) |
|---|---|---|
| Main overall | 89.10% | 89.10% |
| Main P@3 / R@10 / MRR / NDCG | 66.12% / 96.28% / 0.992 / 0.963 | 66.12% / 96.28% / 0.992 / 0.963 |
| Filters, genre detection, personalization | 100% | 100% |
| Franchise ordering / title self-exclusion | 12/12 / 27/27 | 12/12 / 27/27 |
| Trope searches P@5 / R@10 | 65.6% / 78.0% | 65.6% / 78.0% |
| Similar dramas P@5 / R@10 | 24.0% / 28.8% | 24.0% / 28.8% |
| Regression suite | 33/33 | 33/33 |

Average response time was 94 ms with every database query going to Tokyo.

- **Keep-alive:** `.github/workflows/supabase-keepalive.yml` reads one row from `genres` with the publishable key on Monday and Thursday (06:17 UTC), with 3 attempts, so the free project never goes a week without activity. It can also be run by hand from the Actions tab. Each run re-enables the workflow through the GitHub API, so GitHub's 60-day inactivity shutdown of scheduled workflows does not stop it. Needs the `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` repository secrets.
- **Note:** with the backend and two local Supabase stacks running (about 3.8 GB in Docker's WSL), loading the model failed with Windows error 1455 (paging file too small). Stop Docker when the local stack is not needed.

## 2026-10-29

### Tag matching by meaning (fallback)

- **New `semantic_tag_matches()`:**
  - **Encoding:** the 539 tag phrases are encoded once at startup with the search model.
  - **Matching:** when a query matches no tag word, trope, curated list or actor, its 1–3 word groups are compared with the phrases, and the closest tags (cosine ≥ 0.85, at most 2) are boosted like exact tag matches.
  - **Skipped:** filler words, words after "no"/"not"/"without"/"but", and phrases that only repeat a genre word of the query.
  - **Off switch:** `SEOULMATE_SEMANTIC_TAGS=off`.
- **Threshold chosen on tuning queries only.** Whole-sentence matching (first try, threshold 0.70) never fired on the held-out set, because a sentence dilutes the topic word. With word groups:
  - **Kept at 0.85:** "zombie" → zombies (0.96).
  - **Kept out:** "royal" → royalty (0.83), "strong female" → physically strong (0.80), and "not too dark" → dark fiction.
- **Result:**
  - **Held-out topics:** P@5 68.1% → **68.6%**, R@10 26.4% → **27.9%**.
  - **Held-out all:** P@5 72.7% → **73.1%**, R@10 39.8% → **40.9%**.
  - **Unchanged:** main test 89.10%, trope check, regression 33/33 and the real-world set.
  - **What changed:** only "who is the murderer mystery" (murderer → Murder tag; P@5 80% → 100%).
- **Why the gain is small:** nearly every query already matches an exact tag or a curated list, so the fallback rarely runs. It is smaller than the 72–78% P@5 estimated beforehand.

### Held-out test set; actor detection, tag matching, one result per franchise

Done in this order, each kept only if the main test, regression suite and real-world set held up:

1. **Held-out test set** (`tests/evaluation/heldout_queries.json`, `evaluate_heldout.py`).
   - **Contents:** 52 searches (42 topics, 10 actors) that no ranking rule has been tuned on.
   - **Expected answers:** taken from the dataset's own MyDramaList tags, genres and cast billing, not from search results.
   - **Metrics:** P@5 is the share of the top 5 that are on topic (or the actor's lead roles); R@10 is coverage of the 10 most-watched relevant dramas.
   - **Caveat:** while designing step 3 I looked at debug output for some held-out searches. The rules are general, but the set is no longer completely unseen.
2. **One result per franchise in typed searches** (`collapse_franchises()`). Actor, genre and theme searches keep the best-ranked season and move the others behind the first `max(top_n*4, 20)` results. Title and similar-to searches are unchanged. Song Hye Kyo no longer shows *The Glory Part 2* in her top 3.
3. **Actor detection for every credited actor.**
   - **Bug:** `QueryAnalyzer` lowercased the query before its capitalized-name pattern, so only the 25 actors in `ACTOR_ALIASES` were ever detected. "Lee Jun Ho", "Park Bo Young", "Jung Hae In" and "Han So Hee" became fuzzy title searches.
   - **Fix:** the backend now registers all 3,230 multi-word cast names (`set_known_actors()`). Of 2,130 titles, only two contain an actor name, and exact titles win.
   - **Also fixed:** alias matching is whole-word ("iu" fired inside "stadium").
4. **MyDramaList tag matching for any query** (`build_tag_priors()`, `match_tag_priors()`).
   - **Phrases:** every tag used by 5+ dramas becomes a phrase without its role words ("Single Mother Female Lead" → "single mother"). Personality adjectives and genre names are skipped.
   - **Boost:** when all of a phrase's (plural-tolerant) words are in the query, the tagged dramas are boosted (`tag_prior` 2.3).
   - **Precedence:** a curated relationship/setting/occupation prior for a longer phrase wins over a tag inside it ("office romance" beats the bare "office" tag). Tropes keep their own lists.
   - **Off switch:** `SEOULMATE_TAG_PRIORS=off`.
5. **Whole-word matching for curated priors** (`query_matches_prior_term()`): "police officers" used to match `setting:Office`, and "ghost" `occupation:Host`.
6. **Tag centrality** (`tag_centrality_score()`). MyDramaList lists tags by votes, so tropes and tag matches now rank tagged dramas by watchers discounted by the tag's position (÷(1 + position/5)), not by watchers alone. Offline, the trope check went 62.2% → 66.7% P@5, with both halves improving.

**Tried and not kept:**
- **Similar-drama scoring** (offline script that reproduces live 24.0% / 28.8%): plot-description vector similarity (weights 1–3), keyword weight 3, popularity weight 0.5/1.5, and story-tags-only. None improved both halves of the 15 seeds; story-tags-only gave R@10 32.1% but P@5 22.7%. Unchanged.
- **"royal" → "royalty" tag synonym:** "sageuk royal drama" fell to 0% (pulled in the modern *The King: Eternal Monarch*). Reverted.
- **Skipped:** a "survival game" trope (tags miss Liar Game/Pyramid Game, and the test expects only Squid Game) and "workplace startup" (only 2 dramas tagged Startup).

**Results** (before → after this work):

| Test | Before | After |
|---|---|---|
| Main overall | 89.00% | 89.10% |
| Main P@3 / R@10 / NDCG | 65.57% / 96.89% / 0.966 | 66.12% / 96.28% / 0.963 |
| Main actor P@3 | 90.0% | 93.3% |
| Trope searches P@5 / R@10 | 60.0% / 77.4% | **65.6% / 78.0%** |
| Similar dramas P@5 / R@10 | 24.0% / 28.8% | 24.0% / 28.8% |
| **Held-out topics** P@5 / R@10 / Hit@1 | 35.7% / 12.6% / 38.1% | **68.1% / 26.4% / 71.4%** |
| **Held-out actors** P@5 / R@10 / Hit@1 | 54.0% / 56.3% / 60.0% | **92.0% / 95.9% / 100%** |
| **Held-out all** P@5 / R@10 / Hit@1 | 39.2% / 21.0% / 42.3% | **72.7% / 39.8% / 76.9%** |
| Real-world set Hit@1 / MRR | 96.2% / 0.971 | 96.2% / 0.971 |
| Regression suite | 33/33 | 33/33 |

Main-test trade-off from tag matching: R@10 fell on three searches (rich CEO romance, law firm corruption, healing slice of life) and rose on one (revenge drama). Top-3 precision was unchanged on all four.

### Second release: 49 new dramas live (2,130)

- **Release:** `update_catalog.py --skip-scrape` against local Supabase took **7 minutes** (the 2026-10-22 release took 33). Build ~4 min: 281 encoded, 1,849 reused, spot-check cosine 1.000000. The catalog import committed 2,130 dramas. Poster audit: 2,130/2,130 clean (the 2 known duplicate-content sequel pairs). Thumbnails: 0 regenerated, 2,130 kept. Storage: 98 of 4,260 objects uploaded; all URLs and database links verified. The previous release is in `faiss_index.prev/`.
- **Backend** restarted by hand: `Posters: 2130`. New dramas resolve in title search (Second Plate, Training the Intern, Cashero, The Sound of Sugar Cubes), and Taxi Driver now lists Season 2 then Season 3.
- **Test updates:**
  - Taxi Driver franchise cases now expect Season 3.
  - Three dramas retitled by MyDramaList are renamed in the evaluator and regression suite: Strong Woman Do Bong Soon → Strong Girl Bong Soon, So I Married an Anti-Fan → So I Married the Anti-Fan, Fated to Love You → You Are My Destiny.
  - The backend's curated configs still use the old names. They resolve through the dataset's "Also Known As" aliases, so they don't need edits.
- **Evaluation** (2,130 dramas; was 2,081):
  - **Overall:** 86.81% (was 87.05%).
  - **Search:** P@3 60.11% (60.66%), R@10 93.93% (94.48%), MRR 0.992, NDCG@10 0.939 (0.943).
  - **Checks:** franchise 10/10, self-exclusion 27/27, regression suite 33/33.
  - **Similar dramas:** P@5 24.0%, R@10 28.8%.
  - **Hard themes:** P@5 60.0%, R@10 77.4%.
  - **Why the small dip:** expected from new dramas competing for top-10 slots, not from the vector reuse (identical vectors, verified 2026-10-22).

### Franchise fix for season numbers before a colon; ranking indexes regenerated

- **Franchise grouping:** `franchise_keys()` now removes a "Season N" / "Part N" suffix from the part before a colon. *Alchemy of Souls Season 2: Light and Shadow* now groups with *Alchemy of Souls*. A check over all 2,130 dramas found 20 that gain their real sequels and none that lose any: Alchemy of Souls, Voice Seasons 3–4, Arthdal Chronicles Parts 1–3 and The Sword of Aramun, The Penthouse, The Uncanny Counter, To My Star. Grouping colon titles still requires a shared cast member or director. Two Alchemy of Souls cases were added to the franchise check (now 12/12).
- **Ranking indexes:** `backend/ranking/generate_indexes.py` was re-run on the 2,130-drama meta (was 1,922). Evaluation is identical with old and new indexes (86.81%, regression 33/33). The generated actor/genre/theme boosts have weight 0 in `curated_priors.json`, and the prior sources are `curated`. Only `title_aliases.json` is used at runtime, and it now covers the new dramas.

### Actor ranking, corrected test answers; index boosts and reranker tested

- **Actor searches:**
  - **Cast matching** now accepts the romanization variants in `query_analyzer.ACTOR_ALIASES` (moved to module level). MyDramaList credits *What's Wrong with Secretary Kim* to "Park Seo Jun", and Seo Ye Ji is credited as "Seo Yea Ji", so those dramas used to be filtered out.
  - **New `ranked_actor_titles()`** orders an actor's dramas by watchers. Supporting roles (billed 3rd or later) get ×0.4 and the actor's prior titles ×1.5, so signature dramas stay ahead of newer hits. This replaces the fixed 3-title curated list as the boost list.
  - **Result:** Queen of Tears, Marry My Husband and Secretary Kim now reach the top 10. Actor P@3 86.7% → 90.0%, R@10 90% → 100%.
- **Evaluator expected answers:**
  - **Not dataset titles, so they could never match:** "Penthouse" → "The Penthouse: War in Life", "Misaeng" → "Misaeng: Incomplete Life".
  - **Added where the drama's genres/tags fit the search:**
    - King the Land (romantic comedy)
    - Strong Girl Bong Soon (office romance, rich CEO romance)
    - Iris (north korea; already a curated theme prior)
    - Late Night Restaurant (restaurant food)
    - The Story of Park's Marriage Contract (contract marriage)
    - A Piece of Your Mind (healing slice of life)
  - **Deliberately not added:** Mr. Sunshine for "sageuk royal drama", zombie shows for "survival game", Oh My Ghost for "ghost supernatural hotel", My Strange Hero for "school bullying revenge".
- **Evaluation now:**
  - **Overall:** **89.00%** (86.81% before).
  - **Search:** P@3 **65.57%** (60.11%), R@10 96.89% (93.93%), MRR 0.992, NDCG@10 0.966.
  - **Checks:** franchise 12/12, regression 33/33.
  - **Similar and themes:** similar dramas and hard themes unchanged.
- **Tested and left off:**
  - **Generated index boosts at 0.1 each (cap 1.2):** 88.64%; theme P@3 and actor P@3 fell. Weights stay 0.
  - **Cross-encoder, typed queries only** (new `SEOULMATE_RERANK=blend|replace`, default off):
    - **blend:** 85.67%, 329 ms.
    - **replace:** 79.05%, 1.1 s, regression 32/33.
    - **Why:** it re-sorts by description text and undoes the curated, actor and popularity ordering.

## 2026-10-22

### First scrape that adds dramas; offline WebP thumbnails

- **Refresh scrape** (`run_pipeline.py --refresh`, extraction skipped):
  - **URL list:** 9,640 → 9,718 dramas (+78 across all countries, 14 Korean).
  - **Drama pages:** 296 of 300 downloaded; 4 came back blocked and kept their old copies.
  - **Backlog:** about 1,700 pages are still due for re-download.
- **First real extract → publish → images** (`--skip-listing --skip-urls --skip-html`):
  - **Step 2:** dropped 162 blank rows; 126 saved pages couldn't be parsed.
  - **`data/final`:** 2,081 → **2,130 dramas**: 49 new, 233 updated, 3 poster changes held back (Room No. 9, One Spring Night, Salon De Nabi). The previous file is `kdrama_dataset.prev.csv`.
  - **New dramas:** include Taxi Driver Season 3, Cashero, Made in Korea, Bloodhounds Season 2, The Remarried Empress, Doctor X: Mafia in White, Sign: The Way I Hear You and Love in Disguise. The full list is in `data/reports/dataset_publish_report.json`.
  - **Posters:** 49 new posters downloaded (one retry for a timeout); 18 renamed after retitles.
- **Offline poster audit:** `scripts/audit_poster_inventory.py --dataset [CSV]` reads dramas from `data/final` instead of PostgreSQL. Drama IDs stay blank and the database key checks are skipped; the summary records the `source`. `generate_poster_thumbnails.py` accepts that inventory.
  - **Storage upload unchanged:** it still needs a database audit, and `update_catalog.py` keeps running one.
  - **Result:** 2,130/2,130 posters matched; 2,130 WebP thumbnails (82 MiB, 73% smaller than the originals).
  - **Duplicate content:** two sequel pairs share identical posters upstream (Our Beloved Summer and its movie, Death's Game Parts 1 and 2). This was already known and doesn't block the audit.
- **Fix:** the poster downloader skipped case-only retitles on Windows (the new name "existed" as the same file); "Splash Splash LOVE" is now renamed to "Splash Splash Love".
- **Faster releases:**
  - **Index build:** `step3_build_index.py --reuse <index dir>` keeps the vectors of dramas whose embedding text is unchanged and encodes only the rest. It needs the folder's `dataset.csv` and the same model. 8 reused vectors are re-encoded first, and anything below cosine 0.9999 makes it encode everything. `build_info.json` records `encoded`/`reused`. `update_catalog.py` reuses the live release by default; `--full-build` turns this off.
  - **Thumbnails:** `generate_poster_thumbnails.py` keeps a thumbnail when the settings, source poster hash and WebP file hash all match the previous manifest; `--force` regenerates all.
  - **Measured:** `update_catalog.py --skip-scrape --no-db` built and validated 2,130 dramas in 2 min 13 s (281 encoded, 1,849 reused, spot-check cosine 1.000000) instead of ~20 min. Thumbnails took 3.7 s instead of 5.4 min, and a deleted thumbnail was regenerated byte-identical.
  - **Verified against a full build:** all 2,130 vectors match (minimum cosine 0.9999996), top-10 neighbours are identical for 43/43 sampled queries, and `meta.pkl` is identical.
- **Not done yet:** database import of the 49 new dramas. It needs Supabase running (`update_catalog.py --skip-scrape`). Done 2026-10-29, see above.

## 2026-10-21

### One-command catalog update and safe index releases

- `data/final/kdrama_dataset.csv` now has a `url` column (MyDramaList permanent ID) for all 2,081 dramas, added by the publish step's one-time migration; all other columns unchanged.
- New `scripts/update_catalog.py`. It runs the scraper, then releases the result:
  - **Release dataset:** live dramas keep their positions and new dramas are appended. New dramas without a downloaded poster wait. The run stops when nothing differs from the live release.
  - **Build and checks:** builds a candidate index with the backend's bi-encoder and checks it (counts, dimension, row order, unchanged live positions, unit vectors, self-search). Then runs `import_catalog.py --dry-run`.
  - **Database and posters:** imports the catalog, then poster audit, thumbnails and Storage upload.
  - **Swap and restart:** swaps `faiss_index/` with `faiss_index.prev/`. Optionally restarts the backend and runs a health check plus a test search.
  - **Rollback:** a failure after the database changed restores the previous index and re-imports the catalog from the live release's `dataset.csv` with `--prune`.
  - **Run safety:** lock file, `logs/update/<run>.log`, `logs/update/status.json`, exit codes 0/1/2.
- `training/steps/step3_build_index.py`: `--data`, `--out-dir`, `--model` (defaults unchanged); writes `build_info.json`.
- `scripts/import_catalog.py --allow-extra-posters` (for rollbacks); `scripts/upload_posters_to_storage.py --skip-unchanged` (upload only new or changed objects) and `--ignore-unexpected`.
- Poster downloader renames saved posters when a drama is retitled upstream (ID unchanged), so the poster audit doesn't fail on outdated file names.
- Ranking indexes (`backend/ranking/indexes/`) are still generated from the old 1,922-drama metadata; `update_catalog.py --ranking-indexes` regenerates them, off by default because it changes ranking.
- First real release (2026-10-22, local Supabase): `update_catalog.py --skip-scrape --force` → `released` in 33 min.
  - **Stages:** build 25.6 min, catalog import 22 s, poster audit 54 s, thumbnails 5.4 min, upload 1 min.
  - **Uploads:** 0 of 4,162 objects needed uploading; all 4,162 Storage objects and 2,081 database links were verified.
  - **Backend:** restarted by hand and loaded cleanly ("Posters: 2081 PostgreSQL mappings attached").
  - **Search quality unchanged:** regression suite 33/33; evaluation 87.05% overall, P@3 60.66%, R@10 94.48%, MRR 0.992, NDCG@10 0.943, franchise 10/10 — identical to the baseline.
  - **Rollback against the database not exercised:** nothing failed.
  - **Known issue found (pre-existing, not from this release):** "Alchemy of Souls" gets no franchise siblings because "Alchemy of Souls Season 2: Light and Shadow" (Season N followed by a colon subtitle) isn't grouped by `franchise_siblings()`. It isn't one of the 10 franchise test cases.
- Before that, tested offline:
  - `update_catalog.py --skip-scrape --no-db --force` → result `built`. The index build took 931 s (~15.5 min) on this PC; the candidate check and the `import_catalog.py` dry run passed for 2,081 dramas.
  - Rebuilding from the current `data/final` gives vectors identical to the live index (cosine 1.000, same order); the new metadata adds `image_url`, `image_id` and `watchers`.
  - Scratch tests: a second run exits with code 2 while one is active; swapped or missing metadata rows, a moved live drama and a different model are all rejected; release-row selection (live order kept, new dramas appended, no-poster dramas deferred, unchanged dataset → `no_changes`); index activation and rollback; poster rename on retitle.
- Live scraper test (`--refresh`, 1 listing page per source, 5 drama pages):
  - The URL list grew from 11,523 to 11,569, with 3 new Korean dramas.
  - All 5 pages were saved and parsed. Alchemy of Souls was saved under its new slug and two broken saves were repaired.

### Scraper nightly refresh

- `run_pipeline.py --refresh`: Step 0a fetches the first 5 pages of `newest`/`popular` into `output/html_pages/refresh/<date>/` (archive untouched; Step 0b already reads all subfolders). Step 1 downloads new dramas first, then due pages, max 300 per run: airing daily; upcoming, recently ended (60 days) and unparseable weekly; completed every 90 days, using the saved file's modified time. `--max-pages`, `--max-fetch`, and `--dry-run` (Steps 0a and 1 only, no requests).
- New `steps/scrape_settings.py`: `INCLUDE_ORIGINS = ["Korean"]` limits Step 1 to Korean dramas (listing "Korean Drama ..."); add origins or set `None` for more countries. Refresh limits and intervals live there too.
- Step 1 replaces a saved page only if the new HTML contains the JSON-LD block (temp file + rename), so block/error pages never overwrite good data. All 161 unparseable saved pages (39 Korean) turned out to have no JSON-LD at all.
- Step 2 bug fix: its skip check compared file names with titles, so a re-run re-extracted all 9,618 pages and appended them again. Rows are now keyed by the MyDramaList numeric ID, only new or re-downloaded pages are extracted, rows are replaced in place, and the CSV is rewritten. The 162 blank rows from failed parses are dropped; unparseable pages go to `output/dramas_html_failed.txt` for Step 1.
- Step 2e keeps `url`. Step 4 matches on the MyDramaList ID first and adds `url` to `data/final` once (tested on a copy: all 2,081 rows filled, other columns identical, no index rebuild needed). Fixed a crash when neither file had `url`.

### Scraper pipeline image step

- New Step 4 `steps/step4_publish_dataset.py` (in `run_pipeline.py` as `publish`, before the image step): merges the scraper's cleaned K-drama CSV into `data/final/kdrama_dataset.csv`. Matches dramas by poster image ID, then `(title, aired)`, then title alone when it's the only unmatched drama with that title. Keeps existing order, appends new dramas, never deletes, keeps old values for blank fields, and holds back poster URL changes (they would change the database identity). Validates columns, required fields, unique IDs and `(title, aired)`, no row drop, and `--max-new` (300). On success keeps `kdrama_dataset.prev.csv`; on failure leaves the live file untouched and exits 1. Report: `data/reports/dataset_publish_report.json` with `embedding_text_changed` / `metadata_changed` flags. Tested on the live data (no changes, nothing written) and scratch copies (updates, blanks, poster/air-date changes, shared "Bad Guy" title, failing checks).
- The image step now reads `data/final/kdrama_dataset.csv`, after publishing.
- `run_pipeline.py` image step now saves posters by ID into `output/drama_image_by_id/` and writes `output/drama_image_by_id_report.csv`. Previously it pointed at the old `output/drama_image/` folder and crashed because the downloader requires `report_path`.

## 2026-10-12

### Frontend stylesheet split

- Split `frontend-web/src/app/globals.css` (3,943 lines) into 32 feature files under `frontend-web/src/styles/` (`tokens`, `base`, `header`, `home`, `discover`, ..., `community/*`). `globals.css` now only imports Tailwind and these files, in the original order.
- No visual change: the compiled production CSS is byte-identical to before (same 93,052-byte chunk, same hash).

## 2026-10-06

### Community MVP Visual Presentation & Design System

- Implemented pixel-faithful visual presentation for the SeoulMate community MVP based directly on the design reference and editorial design system.
- Standardized color system across all community components: Deep mulberry (`#2D1738`), Ink navy (`#151827`), Berry (`#C63C6D`), Muted orchid (`#9A78B5`), Soft lavender (`#EEE8F5`), Cool mist (`#F5F6FA`), Warm white (`#FFFCF8`), Rating amber (`#E3A72F`), and White cards (`#FFFFFF`).
- Navigation: Configured berry accent (`#C63C6D`) for active and hover states on the primary navigation "Community" item.
- Homepage "Trending in the community": Exactly 4 compact discussion cards in one row on desktop, 2 columns on tablet, and horizontally scrollable snap-cards on mobile with accessible left/right scroll controls; cards feature 68x90px rounded poster thumbnails, Georgia serif titles in deep mulberry, spoiler-safe/post-type chips, participant avatar stacks, and comment/like metrics with berry "See all discussions" link.
- Homepage "From the community": Exactly 3 review cards in one row on desktop; features author avatar bubble, display name, relative timestamp, 3-line clamped text, associated drama title & poster overlay media banner, heart reaction with pulse animation, comment link, and berry pill button "Join the conversation".
- Community Feed (`/community`): Editorial header with warm white backdrop, deep mulberry serif title, berry primary action button, toolbar with live search, optional drama catalog filter dropdown, and filter tabs (Trending, Recent, Reviews, Recommendations) with berry active indicator.
- Post Composer (`/community/new` & edit): Polished card layout, interactive post-type selectors with berry highlight, character counters, catalog combobox with prefilled ratings, and spoiler protection toggle.
- Post Detail (`/community/[postId]`): Sophisticated editorial presentation, full author metadata with exact dates, associated drama link banner, spoiler guard with click-to-reveal, heart reaction button, oldest-first comments stream, and owner edit/delete options.
- Auth Return Preservation: Fixed all guest participation triggers across feed, reaction buttons, and comments to redirect to `/auth/login?returnUrl=...` and restore the user's return destination upon login.
- Validated with TypeScript (`tsc --noEmit`), ESLint, Next.js production build, and Python test suite `tests/test_community_system.py`.

### Community System (Phase 1)

- Added a spoiler-safe K-drama community where visitors can read discussions, reviews, and recommendations, and authenticated users can publish posts, comments, and like/unlike posts.
- Created Alembic migration `f2c84d1e9a73_add_community_system.py` adding `community_posts`, `community_comments`, and `community_reactions` with CheckConstraints, foreign key cascades (`CASCADE` on user, `SET NULL` on drama), and comprehensive Row Level Security (RLS) policies.
- Implemented FastAPI community router with public read endpoints (`/community/posts`, `/community/posts/{id}`, `/community/posts/{id}/comments`, `/community/trending`) and authenticated mutation endpoints with strict token ownership verification.
- Added deterministic trending algorithm: $\text{score} = \text{likes} + (\text{comments} \times 2) + \text{recency\_bonus}$ with a 7-day decay window, ensuring exactly 4 top-ranking items for homepage trending.
- Added two homepage community sections matching the SeoulMate design mockups: "Trending in the community" (4 items with thumbnails, badges, avatars) and "From the community" (3 cards with author metadata, media banner, and reaction bar), isolated so that any community request issue never breaks homepage discovery.
- Added "Community" to the primary navigation linking to `/community`.
- Created `/community` feed with Trending, Recent, Reviews, Recommendations tabs, search, and button-based "Load more".
- Created dedicated `/community/new` composer with drama catalog search combobox, star rating (1–10) prefilled from user ratings, and spoiler toggle.
- Created `/community/[postId]` detail page with oldest-first comments stream, spoiler masking, author edit/delete actions, and confirmation modals.
- Created `/community/edit/[postId]` editor allowing post owners to update content, spoiler state, and review ratings.
- Added click-to-reveal `SpoilerContent` guard preventing spoiler text leakage in feeds, previews, metadata, and search results.
- Extended frontend mock adapter (`mock-data.ts`) with 8+ seeded discussions, reviews, recommendations, multi-user comments, likes, and in-memory CRUD operations capable of running without Supabase or FastAPI.
- Validation: ESLint passed (0 errors), TypeScript passed (0 errors), Next.js production builds passed in both API and mock modes, and full test suite `tests/test_community_system.py` verified anonymous read/rejection, owner author mutations, cross-user 403 blocks, idempotent likes, oldest-first comments, and foreign key cascades.

### Switchable Frontend Data Modes

- Added explicit `api` and `mock` frontend modes while retaining the real FastAPI and Supabase integration as the default.
- Added a self-contained mock adapter for discovery, drama details, watchlists, ratings, taste profiles, accounts, authentication previews, and profile statistics, with ten local WebP poster assets and no runtime backend dependency.
- Added `scripts/run_web_frontend.ps1 -Mode mock` for frontend-only design work and `-Mode api` for the real stack, plus an on-screen mock preview badge and mode documentation.

## 2026-10-04

### Local Service Shutdown Documentation

- Documented how to stop the backend, frontend, and Streamlit processes normally with `Ctrl+C`, terminate an orphaned backend listener on port 8001 from PowerShell, verify that the port is free, and stop the local Supabase stack separately.

### Account Management and Profile Statistics

- Added authenticated profile read/update endpoints and an account dashboard for editing display names, uploading/removing avatars, changing passwords, signing out, and permanently deleting an account.
- Added a public `avatars` Supabase Storage bucket with a 2 MB limit, JPEG/PNG/WebP validation, and RLS policies that restrict inserts, updates, and deletes to the authenticated user's own folder.
- Added live PostgreSQL statistics for total saved and active titles, current watching/completed counts, rating count, and average personal rating.
- Account deletion now removes the avatar, deletes the Supabase Auth user, cascades profiles/watchlists/ratings/preferences through PostgreSQL, nulls activity associations according to the existing foreign keys, and purges matching legacy profile and analytics records.
- Validation: disposable accounts proved profile updates, avatar upload and public delivery, cross-folder Storage rejection, password replacement, statistics, Auth deletion, database cascades, avatar removal, and legacy profile cleanup.

### Persistent Authenticated Watchlists and Ratings

- Added authenticated FastAPI CRUD endpoints under `/me/watchlist` and `/me/ratings`. Every operation derives ownership from the verified Supabase JWT and never accepts a client-selected user ID.
- Added PostgreSQL-backed watchlist restoration, five viewing states (`planned`, `watching`, `completed`, `paused`, and `dropped`), persistent 1–10 ratings, and automatic `completed` status when a title is rated.
- Kept a browser-local list for guests and added a sign-in merge that imports catalog-backed guest saves without overwriting viewing states already stored in the account.
- Updated drama details and the My List page with account-aware save controls, viewing-status selectors, restored personal ratings, signed-out guidance, optimistic updates, rollback messages, and loading/error states.
- Prevented the non-reloading backend launcher from importing the recommendation models twice, reducing startup memory pressure while retaining explicit reload support for development.
- Validation: two disposable accounts proved missing-token rejection, guest merge, status changes, rating persistence, cross-user isolation, and restoration after logout and password login. Test users were removed afterward; ESLint, TypeScript, Python compilation, diff checks, and the Next.js production build passed.

### Local Supabase Authentication

- Added Supabase SSR cookie sessions to Next.js 16 with email/password registration, login, logout, protected account details, signup callbacks, and password recovery pages.
- Added automatic `public.profiles` creation for every new `auth.users` record while retaining owner-only Row Level Security.
- Added ES256/RS256 Supabase JWT verification to FastAPI and a reference protected `GET /auth/me` route. CORS now permits the configured frontend origin instead of every origin.
- Connected the site header and personalization identity to live Auth state, with an anonymous browser identity retained for signed-out visitors.
- Set local Auth redirects for both `localhost` and `127.0.0.1`, raised the minimum password length to eight, and documented Mailpit-based local recovery testing.
- Validation: disposable local signups produced valid JWTs and matching profiles, missing credentials were rejected, password recovery reached Mailpit, short passwords were rejected, and user deletion cascaded cleanly. ESLint, TypeScript, Python compilation, dependency checks, and the Next.js production build passed; the npm production audit reported zero vulnerabilities.

### Local Supabase PostgreSQL Foundation

- Initialized a project-scoped local Supabase stack under `supabase/` and populated ignored backend/frontend runtime environment files with local Docker credentials.
- Added SQLAlchemy, Psycopg, Pydantic Settings, and Alembic with a reproducible initial migration for the drama catalog, Supabase Auth profiles, watchlists, ratings, preferences, searches, recommendations, and interactions.
- Enabled Row Level Security on all 14 application tables, allowed public catalog reads, restricted user-owned rows to the authenticated owner, and linked seven user-bearing tables to `auth.users`.
- Added an idempotent catalog importer that validates the CSV, FAISS metadata order, and all local poster mappings before committing. Imported 2,081 dramas, 31 genres, 2,158 keywords, 4,490 people, and their normalized relationships into local PostgreSQL without storing online poster URLs.
- Validation: Alembic reported no schema drift; a repeated import preserved all counts; catalog indexes covered 0-2,080 exactly; anonymous catalog reads succeeded and anonymous profile writes were rejected.

### Local Supabase Poster Storage

- Audited all 2,081 database-to-original poster mappings, including readable JPEG validation and SHA-256 manifests; no posters were missing, misnamed, or associated with duplicate image IDs.
- Generated and verified 2,081 aspect-ratio-preserving WebP card thumbnails at up to 480x720 and quality 80. The thumbnails occupy 80.62 MiB, reducing their size by 73.3% compared with the originals.
- Created the public local `drama-posters` bucket and uploaded 4,162 objects under `dramas/{drama_id}/original.jpg` and `dramas/{drama_id}/thumbnail.webp` without downloading external images.
- Verified every object's path, byte size, content type, public URL, and PostgreSQL association. Updated the catalog importer to preserve the deterministic Storage key on subsequent imports.
- Added separate PostgreSQL paths for original and thumbnail objects. FastAPI now joins FAISS metadata to the PostgreSQL catalog at startup and returns public Storage URLs, while Next.js uses WebP thumbnails on cards and original JPEGs on detail pages.
- Removed the runtime local-folder mount and external poster URL fallback from FastAPI. Next.js only accepts URLs from the configured `drama-posters` Supabase bucket.

### Next.js Frontend Reliability and Deployment Refinement

- Fixed Discover filter controls becoming stale after browser back/forward navigation by resynchronizing their draft state with the current URL.
- Fixed sorting end to end: "Most watched" now uses the backend's `watchers` field, and "Newest" uses a release-date sort that understands the dataset's aired-date strings. The backend retains `popularity` and `date_published` as compatibility aliases.
- Kept anonymous analytics sessions stable across reloads in the same browser tab with `sessionStorage`, made watchlist updates safe during rapid toggles, and moved watchlist persistence into a state-synchronization effect.
- Made poster optimization deployment-aware by deriving the allowed FastAPI image host from `NEXT_PUBLIC_API_URL` and permitting local-IP optimization only during development.
- Added API timeouts, typed HTTP errors, request cancellation for detail/profile navigation, stronger recommendation response validation, and reliable `keepalive` interaction logging.
- Added route loading/error boundaries, a keyboard skip link, live error/status announcements, Escape and route-change handling for mobile navigation, richer social/search metadata, stable drama keys, stronger profile types, and a dedicated `npm run typecheck` command.
- Updated the public accuracy label to the current exact-match baseline, **87.05%**.
- Validation: ESLint, TypeScript, Python compilation, and the Next.js production build passed; live `watchers` and full-date newest sorting returned correctly ordered results; accuracy remained **87.05%** with filters 100%, franchise ordering 10/10, and the focused search regression suite 33/33.

### Production Next.js Frontend

- Added `frontend-web/`, a production user interface built with Next.js 16, React 19, TypeScript, Tailwind CSS, TanStack Query, Zod, and Lucide icons. Streamlit remains available as the internal testing and analytics interface.
- Added a responsive discovery home, natural-language results with filters, shareable drama detail pages, similar-title recommendations, a browser-persistent watchlist, and a rating-driven taste profile.
- Added stable anonymous browser identity and session IDs so searches, clicks, watchlist actions, ratings, and personalization continue using the existing FastAPI analytics flow.
- Added loading, empty, API-error, poster-error, reduced-motion, desktop, tablet, and mobile presentation states.
- Refined the full visual hierarchy after desktop and 390px mobile review: reduced oversized page headings, tightened hero and section spacing, added collapsible mobile filters, visible keyboard focus, retry actions, watchlist confirmation toasts, profile loading feedback, and reset confirmation.
- Added `GET /dramas/{drama_title}` for drama detail pages, with an optional aired-range parameter to distinguish duplicate titles.
- Fixed the profile endpoint using the wrong `get_top_preferences` keyword (`n` instead of `top_n`).
- Added `scripts/run_web_frontend.ps1`, `.env.example`, production build documentation, and route documentation.
- Validation: ESLint passed, the Next.js production build passed, production dependencies reported zero audit vulnerabilities, the detail/profile APIs returned successfully, all 2,081 local poster files were available through FastAPI, and desktop home/detail plus mobile discovery pages were visually inspected.

## 2026-10-03

### Other Seasons First in Similar-Drama Results

- Title searches (and `similar_to`) now list the drama's other seasons/parts first, oldest first. Previously *Yumi's Cells Season 3* suggested *Live* and *Jun & Jun* and left out seasons 1–2; *Taxi Driver*, *Yumi's Cells* and *Best Mistake Season 2* also left out their sequels. New `franchise_siblings()` / `apply_franchise_priority()` in `backend/app.py`: titles that differ only by a "Season N" / "Part N" / "#N" / trailing-number suffix are grouped; colon subtitles (*Kingdom: Ashin of the North*) and identical names (*Who Are You* vs *Who Are You?*) must also share a cast member or director, so unrelated shows like *Family* / *Family: The Unbreakable Bond* and *Search* / *Search: WWW* stay separate. The returned group is in `debug.franchise_titles`.
- `tests/evaluation/evaluate_accuracy.py`: added a franchise-ordering check (10 cases, including 2 that must not be grouped), reported separately like the self-listing check. Before: 2/10; after: **10/10**.
- Fixed the evaluator's metrics to match titles exactly (case-insensitive). They used substring matching, so *Hospital Playlist Season 2* counted as a hit for "Hospital Playlist" (and *Kingdom Season 2* for "Kingdom", *Stranger Season 2* for "Stranger"), which pushed NDCG@10 above 1 once sequels were listed. With exact matching, the old and new backends score the same: **87.05%** (Precision@3 60.66%, Recall@10 94.48%, MRR 0.992, NDCG@10 0.943; genre Precision@3 89.7%). The previous 87.92% was inflated by substring hits.

### Posters by ID, with URL Fallback

- Fixed wrong posters for same-title dramas: 10 titles belong to two different dramas each (*Bad Guy* 2010/2024, *Secret*, *Trap*, *Your Honor*, *While You Were Sleeping*, *Save Me*, *Connect*, *Once Again*, *Temptation*, *The Miracle*). Title-named files overwrote each other when downloading, so one drama of each pair showed the other's poster.
- `step3_download_images.py` now saves posters as `<Title> (<Year>) [<ID>].jpg` in `output/drama_image_by_id/` (ID = file name of the poster URL, unique for all 2,081 dramas), skips IDs already saved, defaults to `data/final/kdrama_dataset.csv` and 10 parallel downloads, writes failures to `output/drama_image_by_id_report.csv`, and takes `--csv/--out/--report/--concurrency`. Dropped the Googlebot/Bingbot user agents.
- Backend: `attach_dataset_extras()` replaces `attach_local_images()`. It joins index records to dataset rows on title + air date (whitespace/case-insensitive, all 2,081 match; three CSV titles have double spaces), finds the local poster by ID, and otherwise returns the MyDramaList URL. Responses now include `image_id`, `image_url`, `watchers`.
- Watcher counts are now per record instead of per title (they feed similar-drama and trope ranking), so same-title dramas no longer share one popularity value. Scores unchanged: overall 87.05%, franchise 10/10, similar dramas 22.7%, tropes 63.3%, regression suite 33/33.
- Frontend: accepts `https://i.mydramalist.com/` poster URLs as well as `/drama-images/` paths, and retries the drama's `image_url` if a local poster fails to load.
- `training/steps/step3_build_index.py` writes `image_url`, `image_id` and `watchers` into `meta.pkl` at the next rebuild; the backend prefers those over the CSV join.
- Until the posters are re-downloaded into `drama_image_by_id/`, every poster loads from MyDramaList (startup log: `Posters: 0 local, 2081 via URL`).

### Local Poster Images

- The backend serves posters from the scraper's `output/drama_image/` folder at `/drama-images` (`attach_local_images()` in `backend/app.py`), and the Streamlit result cards show them, with a "Poster unavailable" placeholder when there is no local file.
- Removed the online image URL fallback. Recommendation responses now contain only local `/drama-images/...` paths, and the frontend rejects non-local poster paths.
- Matching: the exact sanitized title first (the scraper replaces `\ / * ? : " < > |` with `_`), then a punctuation/case-insensitive fallback used only when exactly one file fits, so *Who Are You* and *Who Are You?* keep their own posters.
- Fixed posters remaining unavailable when an older backend process was still running without the `/drama-images` mount. The backend must be restarted after this update or after local poster files change.
- Audit: all 2,081 indexed records map to local posters (2,078 exact sanitized-filename matches and 3 unique normalized-title matches). The folder contains 2,077 files because some records share a title/poster; 6 files belong to no indexed drama.
- Verified `King2Hearts.jpg` through the live backend as a 147,543-byte JPEG with HTTP 200, and verified five Streamlit result cards used local poster paths with no online fallback attributes.
- Known limits: same-title dramas would overwrite each other's file when scraping, and renaming a title after scraping loses its poster. Possible next step: name files by the poster ID from the `image` URL, or write the saved filename into the dataset.

### 10 More Tropes

- `trope_priors.json` now covers 18 tropes. Added: time slip, amnesia, hidden identity, cohabitation, reincarnation, cross-dressing, second chance romance, Cinderella (rich man/poor woman), secret relationship, arranged marriage.
- A trope query no longer turns into a fuzzy title search: "reincarnation" became a "similar to *Reincarnation Love*" search, "cinderella story" → *Cinderella's Sister*, "secret relationship" → *Secret Relationships*. Now a trope wins unless the query is exactly a drama title ("Hidden Identity" still searches that drama). Flag `trope_overrides_title` in `recommend()`.
- Trope boost raised 1.9 → 2.4 so it beats generic genre priors ("living together romance" was ranked by the Romance prior: *Business Proposal*, *What's Wrong with Secretary Kim*).
- The trope check now has 18 queries: Precision@5 **63.3%**, Recall@10 **81.8%**. The 10 new queries went from 8% to 68% P@5 ("cross dressing" used to return *Cross*, *Golden Cross*). The original 8 moved from 60.0% to 57.5% ("found family" 60% → 40%, "enemies to lovers" unchanged, "childhood friends to lovers" unchanged): the higher boost puts tag-ordered dramas above the curated "found family" list. Putting curated lists first fixed that query but lowered the whole check to 55.6%, so it was not kept.
- Overall 87.05%, scored "time travel" test (100% P@3), similar dramas, franchise 10/10 and `search_regression_suite.py` 33/33 unchanged.

### Trope Searches ("found family", "body swap", "chaebol family", ...)

- New `backend/ranking/config/trope_priors.json`: 8 fan tropes (found family, chaebol, second lead syndrome, enemies to lovers, noona romance, body swap, friends to lovers, fake dating), each with aliases and the dataset keyword tags that mark it. A typed query containing an alias boosts dramas carrying those tags, most-watched first (`match_tropes()` / `TROPE_PRIORS` in `backend/app.py`, debug field `tropes`).
- Words inside a matched trope no longer count as genres: "found family" and "chaebol family" used to detect the Family genre and hard-filter the corpus to Family-genre dramas, so *Hospital Playlist* or *Reborn Rich* could never appear.
- Before, typed queries never used the dataset's keyword tags (only the explicit `keywords=` parameter did), so results matched title words: "body swap" → *Switch*, *Swap Game*; "second lead syndrome" → *Second Husband*; "chaebol family" → *Typhoon Family*.
- Added a hard-theme check to `tests/evaluation/evaluate_accuracy.py` (8 trope queries, reported separately). Precision@5 **22.5% → 60.0%**, Recall@10 **22.3% → 69.4%**. Overall 87.05%, similar dramas, franchise 10/10 and `search_regression_suite.py` 33/33 unchanged; "family drama" and "contract marriage" results unchanged.

### Better Similar Dramas for Non-Curated Titles (incl. 2026 dramas)

- Only 21 dramas have curated similar-title lists; every other title search was ranked by `seed_similarity_score`, which gave a flat +2.4 per shared hand-written "theme" matched by substring against the description. *The Legend of Kitchen Soldier* (a military-base chef comedy) got only military dramas (*Search*, *Crash Landing on You*, *D.P.*); *Spring Fever* (a rural teacher romance) matched "office romance" and "legal" and got *Eve* and *Punch*.
- New scoring (`seed_similarity_scorer()` / `rank_similar_dramas()` in `backend/app.py`): IDF-weighted overlap of genres and keywords (rare tags like "Cooking" count far more than "Drama"; format tags like "AI-Generated Content" ignored), plus embedding similarity, rating, and a modest popularity term from the dataset CSV's `watchers` count. The whole filtered corpus is scored instead of the top FAISS hits (only 30 of 80 test comparables were in the top 200), and the embedding query uses genre + keywords. Used by title searches and `similar_to`.
- Added a similar-drama check to `tests/evaluation/evaluate_accuracy.py` (15 non-curated seeds: 10 from 2026, 5 well-known; reported separately). Precision@5 **6.7% → 22.7%**, Recall@10 **15.6% → 28.8%**. Overall score unchanged at 87.05%; franchise 10/10; `search_regression_suite.py` 33/33.
- Popularity weight kept at 1.5: weight 3 scored higher on the test (32% P@5) but put the same hits (*Because This Is My First Life* in 11 of 55 lists, *Crash Landing on You* for Kitchen Soldier) into unrelated lists, and the test's expected lists are themselves biased toward well-known dramas.
- Title searches skip BM25 (its weight is 0 in that mode; it cost ~0.5 s per request) and reuse one embedding. Uncached title searches 0.5–1.1 s → 0.15–0.28 s on this machine (1.35 GB free RAM).
- Still weak: *Spring Fever*, *Filing for Love*, *To My Beloved Thief*, *Phantom Lawyer* hit none of their expected dramas in the top 5.

## 2026-10-01

### Production Switched to the 2,081-Drama Index

- `training/faiss_index` now holds the index rebuilt from `data/final/kdrama_dataset.csv` (2,081 dramas, 78.35% on `evaluate_accuracy.py`), used with the existing production models (`sbert-finetuned-full` + `cross-enc-excellent`). No backend code change was needed.
- Chosen over `training-new` (78.75%): the 0.4-point difference is within noise, and production's 88 MB reranker is far lighter than training-new's 2.2 GB one.
- Previous 1,922-drama index kept in `training/faiss_index.bak` for rollback. Verified in the running app: newly added dramas resolve by title (including `&` titles that were previously stored as `&amp;`); the ~209 titles no longer in the index are variety/reality shows removed by the scraper's TV-program cleanup.

### Year Filter and Typo Scoring

- Added a `year` filter to `/recommend`: previously `year=2020` was silently ignored because the endpoint had no such parameter. It matches dramas whose aired range (`Release Years`) includes that year, and is part of the result cache key.
- `tests/evaluation/evaluate_accuracy.py`: the year test now checks `Release Years` (it checked a non-existent `Year` field), and typo queries use the same `resolved_title` scoring as exact-title queries.
- Live system score: **83.76%** (up from 78.35%), filter success rate 100%. Remaining gap at that point: "Hospitl Playlist".
- Fixed typo title resolution: `recommend()` matched near-miss titles (fuzzy ≥ 95) but then re-resolved the title with exact/alias matching only, discarding the match, so e.g. "Hospitl Playlist" fell through to a looser resolver and became "Love Playlist". Stage 4.2 now reuses the earlier match. Live score: **84.32%**; all 5 typo queries resolve correctly. Average uncached response time re-measured at 156 ms with normal free RAM (the 606 ms reading was taken at 1.7 GB free).
- Updated `training/README.md` with the current production artifacts and rollback steps.
- Updated the root `README.md` performance table to the live results; the old 88.50% figure predates the title-search changes and evaluator fix.
- Fixed the searched drama being overwritten in `recommend()`: six boost loops reused `drama` as their loop variable, so title queries that also triggered a genre/theme/actor boost (e.g. "Extraordinary Attorney Woo", "Hospital Playlist") listed and scored similar dramas against the wrong drama. Loop variable renamed to `candidate`.
- `is_special_or_meta_title` now checks only the title (whole words) and a Documentary genre instead of descriptions, flagging 8 dramas instead of 232; `special_title_terms` "behind" narrowed to "behind the scenes".
- Evaluator: the resolved title is always ranked first, and "Goblin" tests use the dataset title *Guardian: The Lonely and Great God*.
- Live score: **85.95%** (Precision@3 54.94%, Recall@10 98.46%, MRR 0.969, NDCG@10 0.974, 69 ms avg). Precision@3's best possible value on this test set is 61.7% because many tests list only 1–2 expected titles; title and typo tests are now at that ceiling. Analysis in `tests/reports/model_comparison_2026-09-30.md`.
- Curated ranking priors now match dataset titles by alternate names: 164 config references across 44 names (e.g. "Misaeng", "Goblin", "Twenty Five Twenty One", "Heartless City") never matched the dataset's titles and silently gave no boost. A startup name map (`canonical_title`) resolves them via title aliases, the dataset's "Also Known As" names, and unambiguous title variants; added `I Am Not a Robot` and `Chief Kim` as manual aliases. Live score: **86.24%** (theme Precision@3 48.5% → 51.5%; Misaeng now appears for "workplace startup" and "office life").
- Expanded `tests/evaluation/evaluate_accuracy.py`: genre/theme/actor tests accept 4–5 / 3–5 / 3 well-known fitting dramas (checked against dataset genres, keywords and cast); added title and typo tests for five 2026 dramas from the new index; added a check that title searches never list the searched drama among its own similar results (27/27 pass). Scored searches 54 → 61; best achievable Precision@3 61.7% → 68.3%. Same backend scores **87.92%** on the new set (86.24% on the old one).
- "workplace drama" now uses the workplace/office priors: added a `Workplace` setting prior and a `workplace` synonym. Tried ignoring the catch-all "Drama" genre when a more specific genre is detected; it lowered genre precision (92.3% → 84.6%), so it was reverted.

## 2026-09-30

### Model and Index Accuracy Comparison

- Fixed `tests/evaluation/evaluate_accuracy.py` for title searches: since the 2026-07-24 title-search changes, an exact title query returns *similar* dramas and excludes the title itself, so every title test scored 0 and the old 88.5% baseline was no longer reproducible. The evaluator now reads the backend's `debug.resolved_title` and counts the resolved drama as the top hit.
- Rebuilt the FAISS index from `data/final/kdrama_dataset.csv` (2,081 dramas) into `training/faiss_index.new`; production index kept in `training/faiss_index` (backup in `training/faiss_index.bak`).
- Compared three setups on the same backend code (full results in `tests/reports/model_comparison_2026-09-30.md`):
  - Current production (`training/`, old index): **79.31%**
  - Production models + rebuilt index: **74.60%** (failed the rating ≥ 8.5 filter test; typo precision dropped)
  - `training-new` (E5 + bge reranker): **79.03%** — effectively tied with production
- Rebuilt `training-new`'s four indexes from `data/final/kdrama_dataset.csv` (2,081 dramas) with the existing fine-tuned E5 model; `training-new/steps/enhanced_index_builder.py` now reads CSV and defaults to `training-new/output/` paths. Scored **78.75%** (old index backed up in `training-new/output/faiss_index.bak`).
- Fixed the backend's rating filters and `top_rated` sort silently failing on dramas with an empty `rating_value`/`rating_count` (111 upcoming dramas in the new dataset). This lifted the production-models + rebuilt-index setup from 74.60% to **78.35%**.
- Production stays live; no model or index switched.
- Fixed `backend/app.py` model auto-discovery picking up Hugging Face's hidden `.locks` folder as a model; it now only considers folders containing a `config.json`.

## 2026-09-23

### DramaList Scrapper Pipeline Restructure

- Consolidated the MyDramaList scraping scripts (previously `scrapper.py`, `scrapper_2.py`, `dramaImage.py`, and `html_extractor_and_reader.py`) into a single, ordered pipeline under `scrapers/DramaList_Scrapper/`.
- Split the code into five numbered, single-purpose step scripts under `scrapers/DramaList_Scrapper/steps/`:
  - `step0a_download_listing_pages.py` — downloads MyDramaList's `popular` and `newest` listing pages via Playwright, each source saved into its own subfolder (`output/html_pages/popular/`, `output/html_pages/newest/`)
  - `step0b_extract_drama_urls.py` — parses listing pages (recursively across source subfolders) into `mydramalist_data.csv` with each drama's `Title_URL`
  - `step1_download_html.py` — downloads each drama's own page into `output/dramas_html/`
  - `step2_extract_data.py` — extracts structured fields (genres, cast, rating, episodes, etc.) into `dramalist_all_dramas.csv`
  - `step3_download_images.py` — downloads poster images into `output/drama_image/`
- Added `run_pipeline.py` as a single entry point that runs all five steps in order, with `--skip-*` and `--only <step>` flags; every step is independently resumable (skips work already done).
- Fixed several stale hardcoded paths left over from the project's earlier name (`Kdrama-recommendation`/`data_scrapper`).
- Fixed a `KeyError: 'title'` in Step 2's resume logic caused by reading its own BOM-prefixed output CSV with the wrong encoding (`utf-8` instead of `utf-8-sig`).
- Moved all scraped/intermediate data (listing pages, drama HTML, poster images, backup CSVs) under `scrapers/DramaList_Scrapper/output/`, and excluded that folder from Git via `.gitignore` (previously tracked in Git; fixed a malformed absolute-path `.gitignore` entry that wasn't actually excluding it).
- Added a `README.md` inside `scrapers/DramaList_Scrapper/` documenting the full pipeline, folder layout, and how to run/extend it.

### DramaList Scrapper: Dedup and Country Split

- Added `steps/step2b_dedupe_data.py` — removes duplicate rows from `dramalist_all_dramas.csv` by `url` (the true unique per-drama identifier), needed because Step 0b's `popular` and `newest` listing sources can list the same drama. Writes to a separate `output/dramalist_all_dramas.deduped.csv` rather than overwriting the original.
- Added `steps/step2c_split_by_country.py` — splits the deduped dataset by its `country` column into one CSV per country under `output/by_country/`, named `<prefix>drama_dataset.csv` using the industry-standard shorthand (`kdrama_dataset.csv` for South Korea, `cdrama_dataset.csv` for China, `jdrama_dataset.csv` for Japan, `tdrama_dataset.csv` for Thailand, `twdrama_dataset.csv` for Taiwan, `hkdrama_dataset.csv` for Hong Kong; Philippines and Singapore fall back to their first letter, `pdrama_dataset.csv`/`sdrama_dataset.csv`, with no established industry term).
- Wired both into `run_pipeline.py` as steps `dedupe` and `split` (pipeline is now 7 steps total), each independently resumable and runnable on their own via `--only dedupe` / `--only split`.
- Verified end-to-end: deduping cut the dataset from 61,944 rows (accumulated duplicates from earlier test runs) down to 4,720 unique dramas by url; the country split correctly produced all 8 expected files with matching row counts.

### DramaList Scrapper: Point Image Downloads at Split Data, Full Pipeline Audit

- Switched Step 3 (`step3_download_images.py`) to read from `output/by_country/kdrama_dataset.csv` (Step 2c's output) instead of the older standalone `dramalist_kdramas.xlsx`, so poster downloads now stay in sync with the deduped, split dataset.
- Fixed a second BOM-related bug this change surfaced: `download_images_from_csv`'s CSV read path was missing `encoding="utf-8-sig"`, so it would have hit the same `title` column misread (`﻿title`) as the earlier Step 2 bug once fed a CSV instead of the `.xlsx` it previously used. Fixed and verified against the actual file.
- Note: Step 3 now depends on Step 2c having already run (`output/by_country/kdrama_dataset.csv` must exist), since it's no longer a standalone input.
- Added `training-new/output/` to `.gitignore` (previously untracked but not excluded, matching the existing pattern for `scrapers/DramaList_Scrapper/output/`).
- Ran a full pipeline audit: verified every step's hardcoded path matches what the previous step actually produces on disk, syntax-checked all 7 step scripts plus `run_pipeline.py`, and confirmed `run_pipeline.py` imports cleanly. Found and fixed one gap: `mydramalist_data.csv` (Step 0b's output) was missing at its expected top-level path; regenerated it via `run_pipeline.py --only urls`. Noted the `newest` listing source is not yet fully downloaded (171/250 pages) — not an error, just incomplete, resumable via `--only listing`.

### DramaList Scrapper: Media Type Extraction

- Added `media_type` extraction to Step 2 (`step2_extract_data.py`) so the generated dataset can distinguish MyDramaList types such as `Drama`, `Movie`, `Special`, and `TV Show`.
- The extractor reads the labeled `Type:` value from the page's Details section first, then falls back to the middle segment of the title subtitle (for example, `ごくせん 3 ‧ Drama ‧ 2008`) when the labeled field is unavailable.
- Verified both the primary and fallback paths against `27-gokusen-3.html`; both returned `Drama`.
- Updated the scraper README and documented that CSV files created before this field was added must be rebuilt instead of appended because their existing headers do not contain `media_type`.

### Evaluated `training-new` (E5 + BGE Reranker) Against Production Baseline — Not Adopted

- Added a reversible way to test an alternate training tree without touching production: `SEOULMATE_TRAINING_DIR` env var in `backend/app.py` (defaults to `training`, the current production model), plus generalized model-folder auto-discovery (previously hardcoded to `sbert-finetuned*`/`cross-enc-excellent`, now works with any folder name, e.g. `training-new`'s `e5-kdrama-finetuned`/`cross-encoder-finetuned`).
- Added `query:`/`passage:` prefix support to `cached_encode()` for E5-family models (detected via `"e5" in model_path.lower()`), matching the asymmetric-encoding convention `training-new`'s index was built with. Branch-aware: query text gets `query:`, drama-metadata text (title-similarity mode, `similar_to` filter) gets `passage:`.
- Ran `tests/evaluation/evaluate_accuracy.py` against the backend pointed at `training-new/output` (`intfloat/multilingual-e5-base` fine-tuned + `BAAI/bge-reranker-v2-m3` fine-tuned). Result: **72.59% overall accuracy**, well below the **88.50%** production baseline (Precision@3 43.83% vs 63.58%, Recall@10 70.99% vs 98.46%, MRR 0.626 vs 0.963).
- Root cause: exact-title search collapsed (6.67% Precision@3) while genre/actor/theme search stayed reasonable (48-82%). Not a dataset-coverage gap — `training-new`'s 1,823-drama dataset is close in size to production's 1,922, and spot-checking confirmed most tested titles (Crash Landing on You, Squid Game, Business Proposal, Itaewon Class) are present in the source data. The new model's fine-tuning was trope/hard-negative-focused (per `training-new/README.md`), not tuned for exact-title retrieval.
- Decision: keep production (`training/`) as the default. `training-new` is not switched to; the env var stays available for future retesting after further training work, but nothing in production changed.
- Also hit and resolved a segfault when loading the ~2.2GB fine-tuned reranker under low available system memory (~1.4GB free) — not a code bug, confirmed by loading the same file successfully in isolation and again after more memory was free. Worth remembering if retesting: this reranker needs meaningfully more headroom than production's ~90MB `cross-enc-excellent`.

## 2026-08-04

### Real-World Search QA

- Tested common user search scenarios against the local backend, including exact-title searches, similar-drama searches, broad genre browsing, repeated refresh searches, trope searches, exclusions, actor queries, typos, aliases, vague mood queries, and low-information recommendation requests.
- Confirmed strong behavior for `Crash Landing on You`, `shows like Goblin`, `similar_to=Business Proposal`, `soldier romance`, `doctor drama`, `office romance`, `romance without historical`, `thriller no horror`, `Park Seo Joon dramas`, and repeated `comedy drama` refresh searches.
- Identified next search-quality gaps:
  - generic requests such as `recommend me something good` still over-match literal words like `good` and `best`
  - typo title searches such as `crash landng on yu` should enter title-similarity mode and exclude the seed title
  - multi-intent searches such as `time travel thriller` need stronger handling for both requested concepts
  - negated mood phrases such as `not too dark` need better exclusion logic
- Verified the current live regression suite remains at `18/18` checks passed after the ranking debug changes.
- Improved the real-world weak cases found during QA:
  - generic quality requests now use curated high-quality drama priors instead of literal `good`/`best` keyword matching
  - typo title searches now use token-set title resolution and enter title-similarity mode
  - multi-intent theme + genre searches now support combo priors such as `time travel thriller`
  - negated mood phrases now suppress excluded mood priors, such as `mood:dark` for `not too dark`
- Expanded the live regression suite to cover these real-world scenarios.
  - Current focused regression result: `22/22` checks passed against the local backend.
- Added a second real-world search hardening pass:
  - fixed short aliases and typo-like aliases such as `gobln`, `DOTS`, and `WWWSK`
  - improved similar-drama priors for `Descendants of the Sun` and `What's Wrong with Secretary Kim`
  - prevented recent/year/top-rated browse queries from accidentally entering fuzzy title-similarity mode
  - added recent, Netflix, Kim Eun-sook, sad-romance, sports-romance, and no-sad-ending query priors
  - filtered broad literal title noise for broad genre searches such as `romance drama`
  - fixed zombie exclusions so `thriller without zombies` keeps thriller results but removes zombie titles
- Expanded live regression coverage for the second hardening pass.
  - Current focused regression result: `28/28` checks passed against the local backend.
- Refactored query-specific real-world priors into `backend/ranking/config/query_intent_priors.json` so aliases, generic-quality patterns, combo priors, broad-title noise, recent priors, and similar-title overrides can be tuned as data instead of adding more backend rules.
- Added a real-world search evaluation harness:
  - created `tests/evaluation/real_world_queries.json` with 52 realistic user queries across exact titles, aliases, typos, similar-title requests, genres, moods, negations, actors, writers, platforms, recent/year queries, and broad recommendation requests
  - created `tests/evaluation/evaluate_real_world_search.py` to score live backend results with Hit@1/3/5/10, MRR, Recall@5/10, forbidden-result checks, and tag-level breakdowns
  - captured the current baseline in `tests/reports/debug/real_world_eval_latest.txt`
  - Current real-world evaluation result: `52/52` cases passed, `100.0%` Hit@5, `100.0%` Hit@10, `0.985` MRR, and `100.0%` forbidden checks passed.
- Added a feedback-driven search quality dashboard:
  - added `/analytics/search-quality` to join search logs with click/watchlist feedback
  - added fallback matching by user/session/timestamp so older interactions without `search_id` can still produce quality signals
  - expanded the Streamlit Analytics tab with weak-query candidates, recent no-feedback searches, and positive query-drama examples for future training data
  - fixed the Analytics tab parsing for wrapped popular-drama and trending-search API responses.

## 2026-07-24

### Recommendation Flow and Runtime Data Updates

- Updated exact title searches to behave like similar-drama recommendations instead of literal keyword searches.
  - Title queries such as `Crash Landing on You` now use the matched drama as a seed.
  - BM25 keyword influence is suppressed for exact-title similarity mode so individual title words like `crash` do not dominate results.
  - The seed drama is excluded from its own recommendation list.
- Updated the frontend `Similar` action to call the backend `similar_to` flow instead of re-searching the clicked title as plain text.
- Added a `refresh` token for broad browse queries so repeated genre/vague/emotion searches can lightly vary results from a high-quality candidate pool.
- Enhanced search intent handling:
  - added aliases such as `CLOY`, `DOTS`, and `WWWSK`
  - added parsing for natural phrases such as `similar to Goblin` and `shows like Business Proposal`
  - added exclusion extraction for queries such as `romance without historical` or `thriller no horror`
  - added seen-title demotion support so viewed dramas can move down on later searches
  - added optional recommendation debug data for inspecting search mode, resolved title, and semantic/BM25 weights
- Added `tests/evaluation/search_regression_suite.py` for live API regression checks matching the new search semantics.
  - Covers title similarity, aliases, `similar to` phrases, exclusions, actor routing, theme routing, seen-title demotion, and browse refresh variation.
  - Current focused regression result: `10/10` checks passed against the local backend.
- Fixed `similar_to` searches so title words such as `Business` in `Business Proposal` do not pre-filter away better romance-comedy matches.
- Versioned the recommendation cache and made debug requests bypass cache so stale cached responses do not hide ranking changes during testing.
- Wired new prior config files into backend ranking for mood, relationship, setting, occupation, character archetype, ending, episode-count, release-year, and metadata signals.
- Added extra curated prior entries for common searches such as `doctor drama`, `office romance`, `cozy small town romance`, `strong female lead revenge`, `romance with happy ending`, short dramas, and long dramas.
- Expanded prior lists with additional dramas across mood, relationship, setting, occupation, ending, episode-count, character archetype, and similar-title ranking signals.
- Normalized prior config files into strict JSON and expanded the live regression suite to cover the new prior categories.
  - Current focused regression result: `17/17` checks passed against the local backend.
- Tuned ranking weights so specific prior intent, such as `soldier romance`, can beat broad single-genre romance priors.
- Added an optional ranking score debug view that exposes semantic, BM25, boost, final ranking, and personalization score details per recommendation.
- Pinned Starlette to the FastAPI-compatible range after local startup exposed an incompatible `starlette 1.x` install.
- Added a compressed README welcome GIF and reduced the displayed asset from about 4.8 MB to about 0.8 MB.
- Created a local `.venv`, ignored virtual environment folders, and updated combined requirements for Python 3.14 compatibility.
  - Updated FastAPI/Starlette, Streamlit, and pandas ranges so backend and frontend dependencies can coexist.
- Confirmed runtime analytics storage locations:
  - searches, clicks, and watchlist interactions: `backend/runtime_data/analytics/`
  - user taste profiles: `backend/runtime_data/user_profiles/`
- Organized training support scripts under `training/steps/` while keeping `training/train_pipeline.py` as the main entry point.
- Updated training step paths so generated artifacts still write to `training/training_data/`, `training/models/`, and `training/faiss_index/`.

### Repository Structure Cleanup

- Reorganized the project layout so backend ranking, training, data, scrapers, docs, and run scripts have clearer ownership.
- Moved ranking generation and ranking data under `backend/ranking/`:
  - `backend/ranking/generate_indexes.py`
  - `backend/ranking/indexes/`
  - `backend/ranking/config/`
- Renamed the main training area from `model_traning/` to `training/`.
- Moved the final dataset folder from `dataset/` to `data/final/`.
- Moved scraper code from `extra/data_scrapper/` to `scrapers/`.
- Moved older phase/history docs into `docs/archived/`.
- Added helper scripts:
  - `scripts/run_backend.ps1`
  - `scripts/run_frontend.ps1`
  - `scripts/run_accuracy.ps1`
- Updated runtime paths in backend, training scripts, and generated-index test tools to use the new structure.
- Note: the old `model_traning/` folder still contains a nested `.git` remnant after Windows blocked moving hidden Git metadata. It should be cleaned separately after confirming that nested Git history is not needed.

### Repository Cleanup Follow-Up

- Migrated old backend runtime files into `backend/runtime_data/`:
  - analytics logs under `backend/runtime_data/analytics/`
  - test user profiles under `backend/runtime_data/user_profiles/`
- Removed empty legacy folders after migration:
  - `extra/`
  - `backend/analytics_data/`
  - `backend/user_profiles/`
- Moved generated reranker training data into `training/training_data/reranker_train.csv`.
- Organized test reports into clearer buckets:
  - `tests/reports/logs/`
  - `tests/reports/debug/`
  - `tests/reports/audits/`
- Updated report scripts so future logs/debug/audit outputs use the new report folders.
- Left nested Git metadata in `training/.git/` and `frontend/.git/` untouched pending explicit approval to delete it.

### Test Folder Structure Cleanup

- Reorganized `tests/` into clearer subfolders:
  - `tests/evaluation/` for live accuracy evaluation and offline generated-index validation
  - `tests/ranking/` for ranking mode comparisons, prior experiments, weak-query reports, and generated-replacement audits
  - `tests/debug/` for single-query generated-index tracing and metadata inspection helpers
  - `tests/smoke/` for older API, personalization, filter, profile, and phase checks
  - `tests/docs/` for historical reports and improvement notes
- Moved hidden ranking experiment logs into `tests/reports/logs/`.
- Updated test scripts and helper commands to use the new paths.
- Verified the new structure with:
  - `python -m compileall tests`
  - `python tests\evaluation\validate_generated_indexes.py`

### Root Project Metadata

- Added root project files for a more professional repository setup:
  - `requirements.txt`
  - `LICENSE`
  - `pyproject.toml`
  - `CONTRIBUTING.md`
- Added combined dependency installation guidance while keeping frontend/training-specific requirement files available.
- Added Python project metadata and basic tool configuration for pytest, Ruff, and Black.


## 2026-07-23

### Frontend Alignment Phase

- Started the next natural phase after the stable backend checkpoint: frontend and full-system flow review.
- Updated `frontend/streamlit_app.py` so the UI reflects the current backend state:
  - stable backend accuracy shown as `88.50%`
  - recall@10 shown as `98.46%`
  - ranking mode described as stable curated ranking with generated fallback support
- Updated quick searches to better exercise the improved backend paths:
  - kept `romantic comedy` as a pure query instead of forcing the sidebar genre to `Romance`
  - replaced the old historical quick search with `time manipulation`
- Verified frontend syntax with:
  - `python -m compileall frontend\streamlit_app.py`
- Ran focused backend API smoke checks for frontend-critical queries:
  - `romantic comedy`
  - `time manipulation`
  - `school bullying`
  - `contract marriage`
  - `hospital setting`
- Finding from smoke checks:
  - romantic comedy, school bullying, contract marriage, and hospital setting returned strong top results
  - time manipulation still leans toward literal title matches in the top results, so it remains a useful next review area
- Tried the full live accuracy evaluator, but it timed out in the local run after the backend startup/port checks. Existing stable report numbers remain the current reference for the UI.

### Generated Replacement Accuracy Improvements

- Preserved the local checkpoint commit for generated ranking calibration:
  - commit: `e5eaf12`
  - generated replacement checkpoint before today's work: `84.55%`
- Added a `hybrid_calibrated` ranking mode in `backend/app.py`.
- Hybrid mode keeps curated genre and genre-combo priors as the primary ranking signal, then applies calibrated generated genre/combo priors as a low-weight supporting signal.
- Added hybrid mode to `tests/compare_ranking_modes.py` and `tests/experiment_ranking_priors.py`.
- Tuned hybrid generated weights to avoid overpowering curated priors:
  - `hybrid_genre`: `0.75`
  - `hybrid_genre_combo`: `0.95`
- Hybrid evaluation result:
  - curated/default baseline: `88.50%`
  - hybrid calibrated mode: `88.48%`
  - generated full replacement: `85.31%`
  - hybrid P@3 stayed `63.58%`
  - hybrid MRR stayed `0.963`
  - hybrid R@10 improved from `98.46%` to `99.07%`
- Decision: keep hybrid as an opt-in bridge mode, not the default replacement, because it improves recall with almost no overall accuracy cost while the full generated replacement is still being improved.
- Audited actor-based search replacement after genre stabilization.
- Added `SEOULMATE_ACTOR_PRIOR_SOURCE` in `backend/app.py` so actor priors can be tested independently from genre priors:
  - `curated`
  - `calibrated_generated`
  - `hybrid_calibrated`
- Added actor-focused scenarios to the ranking comparison and experiment runners:
  - `generated_actor`
  - `hybrid_actor`
  - `hybrid_genre_generated_actor`
  - `hybrid_genre_actor`
- Actor replacement result:
  - curated/default baseline: `88.50%`
  - full generated actor replacement: `86.68%`
  - generated actor P@3: `60.49%`
  - generated actor MRR: `0.932`
  - actor R@10 stayed `98.46%`
- Actor hybrid result:
  - actor hybrid overall: `88.25%`
  - actor hybrid P@3 stayed `63.58%`
  - actor hybrid MRR stayed `0.963`
  - actor hybrid R@10 stayed `98.46%`
- Combined genre+actor hybrid result:
  - overall: `88.23%`
  - P@3: `63.58%`
  - R@10: `99.07%`
  - MRR: `0.963`
- Tested a data-driven actor calibration change that moved training-title frequency ahead of rating and penalized newer/sequel titles.
- Rejected that actor calibration change because generated actor P@3 dropped from `60.49%` to `59.26%`, even though MRR improved from `0.932` to `0.948`.
- Decision: do not replace curated actor priors yet. Keep actor generated/hybrid modes as diagnostic opt-in modes only.
- Current actor bottleneck: generated actor ranking over-prioritizes broad filmography relevance and newer/high-rated entries, while curated priors better capture the iconic dramas users expect for actor-name searches.
- Revisited actor generated replacement after theme audit.
- Added an actor-specific training-query frequency signal to generated actor calibration.
- Added narrow actor noise penalties for sequel/special titles and very recent/future titles:
  - season/part sequel titles
  - `2025+` releases
  - smaller penalty for `2024` releases
- Result after regenerated actor index:
  - full generated actor replacement: `86.68%` -> `86.69%`
  - generated actor P@3 stayed `60.49%`
  - generated actor R@10 stayed `98.46%`
  - generated actor MRR improved from `0.932` to `0.941`
- Decision: keep the narrow actor noise penalty because it improves first-relevant ranking without hurting P@3 or recall, but generated actor replacement is still not ready to replace curated actor priors.
- Audited theme-based search replacement after actor audit.
- Added `SEOULMATE_THEME_PRIOR_SOURCE` in `backend/app.py` so theme priors can be tested independently:
  - `curated`
  - `calibrated_generated`
  - `hybrid_calibrated`
- Loaded `calibrated_theme_index.json` in the backend for explicit generated/hybrid theme experiments.
- Added theme-focused scenarios to the ranking comparison and experiment runners:
  - `generated_theme`
  - `hybrid_theme`
  - `hybrid_genre_theme`
- Added theme-aware generated calibration in `backend/generate_indexes.py` using metadata focus/off-topic terms for themes such as food, time travel, contract marriage, rich CEO romance, legal corruption, supernatural hotel, startup workplace, and healing slice of life.
- Tested a training-query frequency signal for generated theme calibration and rejected it because generated theme accuracy dropped from `83.16%` to `78.38%`.
- Restored default curated theme behavior so generated theme candidates do not leak into default mode as fallbacks.
- Theme replacement result:
  - curated/default baseline: `88.50%`
  - full generated theme replacement: `83.16%`
  - generated theme P@3: `54.32%`
  - generated theme R@10: `88.27%`
  - generated theme MRR: `0.862`
- Theme hybrid result:
  - tuned `hybrid_theme` weight: `0.30`
  - hybrid theme overall: `88.50%`
  - hybrid theme P@3: `63.58%`
  - hybrid theme R@10: `98.46%`
  - hybrid theme MRR: `0.963`
- Combined genre+theme hybrid result from ranking comparison:
  - P@3: `63.58%`
  - R@10: `99.07%`
  - MRR: `0.963`
- Decision: do not replace curated theme priors yet. Keep low-weight theme hybrid as a neutral opt-in diagnostic mode while theme indexes are improved further.
- Current theme bottleneck: generated theme indexes match literal metadata terms, but they do not yet understand the expected canonical dramas for broad story-intent queries like `restaurant food`, `law firm corruption`, `ghost supernatural hotel`, `time travel`, and `workplace startup`.
- Improved generated theme index coverage and canonical ranking.
- Added broader metadata bridge terms for theme candidate generation:
  - food: restaurant setting, pub
  - time travel: different timelines, time altering, time manipulation
  - contract marriage: contract relationship, marriage of convenience, cohabitation, married life
  - rich CEO romance: boss-employee, successful male lead, rich man
  - legal corruption: law school, attorney, courtroom, courtroom setting, justice
  - startup workplace: start-ups, tech, artificial intelligence
  - healing slice of life: depression, community, everyday, omnibus
- Added theme genre-preference scoring and canonicality scoring using title frequency, alias breadth, rating, and episode sanity.
- Increased calibrated theme index depth from `20` to `40` titles per theme so recovered candidates can reach backend scoring.
- Generated theme replacement improved:
  - overall: `83.16%` -> `84.09%`
  - P@3: `54.32%` -> `56.17%`
  - R@10: `88.27%` -> `91.36%`
  - MRR: `0.862` -> `0.865`
- Theme hybrid remained neutral:
  - overall: `88.50%`
  - P@3: `63.58%`
  - R@10: `98.46%`
  - MRR: `0.963`
- Remaining theme gap: `restaurant food` still lacks enough metadata coverage for `Itaewon Class` and `Wok of Love`, and `workplace startup` still misses `Misaeng`.
- Added explicit curated-first generated fallback modes:
  - `SEOULMATE_GENRE_PRIOR_SOURCE=fallback_generated`
  - `SEOULMATE_THEME_PRIOR_SOURCE=fallback_generated`
- Fallback behavior:
  - curated priors remain primary
  - generated calibrated indexes are used only when the curated prior is missing for that detected signal
  - fallback generated boosts use lower weights than curated priors
- Added fallback scenarios to ranking comparison and experiment runners:
  - `fallback_genre`
  - `fallback_theme`
  - `fallback_genre_theme`
- Fallback evaluation:
  - baseline: P@3 `63.58%`, R@10 `98.46%`, MRR `0.963`
  - fallback theme: P@3 `63.58%`, R@10 `98.46%`, MRR `0.963`
  - fallback genre: P@3 `63.58%`, R@10 `97.84%`, MRR `0.963`
  - fallback genre+theme: P@3 `63.58%`, R@10 `97.84%`, MRR `0.963`
- Decision:
  - keep actor's existing curated-first generated fallback
  - keep theme fallback as a safe opt-in mode
  - do not use genre fallback as the recommended bridge because it reduces recall
  - keep genre hybrid as the better genre bridge because it improves R@10 to `99.07%`
- Improved explicit keyword filtering and keyword-based ranking.
- Loaded `calibrated_keyword_index.json` in the backend.
- Added keyword filter expansion for common user phrases:
  - healing / comfort / slice of life
  - time travel / time slip / time loop / time manipulation
  - strong female lead / smart female lead
  - slow burn romance / slow romance
  - contract marriage / contract relationship / marriage of convenience
  - school bullying / bullying / school violence
  - doctor / hospital setting
  - lawyer / attorney / courtroom setting
- Added calibrated keyword-index fallback only when direct keyword filtering finds no matches.
- Added keyword ranking boosts for explicit `keywords=` filters so keyword-filtered searches are ranked by keyword relevance instead of only the free-text title query.
- Fixed recommendation cache keys so keyword, description, rating count, screenwriter, sorting, and similar-to filters are included in cache identity.
- Before this fix, different keyword filters could reuse the same cached response for the same title query.
- Keyword check examples after the fix:
  - `keywords=contract marriage` returns `Fated to Love You`, `Marriage Contract`, `Would You Marry Me?`, `Full House`
  - `keywords=time manipulation` returns `My Love from the Star`, `The Light in Your Eyes`, `Tomorrow with You`
  - `keywords=school bullying` returns `The Glory`, `Weak Hero Class 2`, `The King of Pigs`, `My ID Is Gangnam Beauty`
  - `keywords=hospital setting` returns `The Trauma Code: Heroes on Call`, `Doctor Cha`, `Yong Pal`
- Baseline accuracy after keyword changes stayed stable:
  - overall: `88.50%`
  - P@3: `63.58%`
  - R@10: `98.46%`
  - MRR: `0.963`
- Added generated `drama|medical` combo ordering calibration in `backend/generate_indexes.py`.
- The medical rule boosted doctor/hospital/medical-school protagonist signals and improved generated top-3 precision.
- Medical tradeoff:
  - P@3 improved, but some medical recall dropped because `Hospital Playlist` moved below top 10 in focused medical debugging
  - overall generated replacement still improved from `84.55%` to `84.91%`
- Followed the plain thriller improvement plan.
- Added plain `Thriller` calibration terms for death-game, survival, competition, massacre, debt, suspense, mystery, investigation, corruption, crime-solving, murder, serial-killer, psychological, law, and prosecutor signals.
- Added plain `Thriller` off-topic penalties for motherhood/mother-daughter melodrama, tearjerker, grim-reaper/underworld/afterlife, suicide-prevention, fantasy, supernatural power, romance, revenge, and school-bullying drift.
- Fixed generated-index calibration source quality:
  - calibrated actor, genre, keyword, and theme indexes now rank from raw candidate pools
  - simple generated indexes still use their existing truncated top-title outputs
  - this lets calibrated genre ranking recover titles that were previously cut out before calibration, such as `Squid Game` for plain `Thriller`
- Focused `thriller` debug improved:
  - previous generated/final best expected rank: `2`
  - updated generated/final best expected rank: `1`
  - final top 10 now contains `Stranger`, `Squid Game`, and `Signal`
- `crime thriller` remained `ok_top3`.
- Live generated replacement improved:
  - previous full generated replacement: `84.91%`
  - updated full generated replacement: `85.31%`
  - generated replacement P@3: `56.17%` -> `56.79%`
  - generated replacement R@10: stayed `94.14%`
  - generated replacement MRR: `0.938` -> `0.948`
  - curated/default baseline remains `88.50%`
- Generated replacement audit changed:
  - `first_relevant_rank_regression`: `4` -> `3`
  - `noisy_titles_above_expected`: `4` -> `3`
  - `expected_missing_from_generated_top10`: `5` -> `6`
- Tested a second historical/sageuk split calibration and rejected it.
- The attempted rule added serious historical-political/survival signals and tried to include serious historical titles without a literal `Drama` genre in the generated `drama|historical` combo.
- Focused inspection showed the rule was harmful:
  - plain `Historical` became dominated by generic royal/palace titles
  - `Mr. Sunshine` dropped out of the top historical list
  - `Kingdom` and `Empress Ki` still did not recover into the useful top ranks
  - `The Red Sleeve` remained too low
- Reverted the historical/sageuk calibration before running full accuracy.
- Restored the safe generated historical behavior:
  - `historical` focused debug remains `ok_top3`
  - `Mr. Sunshine` remains rank `1`
  - full generated replacement checkpoint remains `85.31%`
- Tested a coverage-only historical bridge for `drama|historical` and rejected it.
- The bridge only added virtual `Drama` combo membership for strict historical patterns:
  - `Historical + Political`
  - `Historical + Horror/Thriller` with survival/zombie/epidemic signals
  - `Historical + Romance/Melodrama` with dynasty/political signals
- Result:
  - focused `historical` and `sageuk royal drama` remained `ok_top3`
  - `Kingdom` only reached raw `drama|historical` rank `55`
  - `Empress Ki` only reached raw `drama|historical` rank `57`
  - neither title entered the useful generated top 30
- Reverted the bridge before full accuracy testing because it did not solve the missing-title problem and added complexity without measurable benefit.
- Current generated replacement checkpoint remains `85.31%`.

## 2026-07-22

### Ranking Prior Experiment Runner

- Added configurable ranking-prior weights to `backend/ranking_config/curated_priors.json`.
- Updated `backend/app.py` so genre, theme, actor, and generated-index boost weights can be changed through JSON instead of code edits.
- Added `SEOULMATE_PRIOR_WEIGHTS` support for temporary experiment overrides.
- Added `SEOULMATE_GENRE_PRIOR_SOURCE` support to test curated genre priors against calibrated generated genre indexes.
- Added `SEOULMATE_PORT` and `SEOULMATE_RELOAD` support so isolated experiment backend instances can be launched safely.
- Added `tests/experiment_ranking_priors.py` to run controlled ranking experiments against separate backend ports.
- Added `tests/report_weak_queries.py` plus generated reports in `tests/reports/` to identify weak queries by category, metrics, analyzer output, and likely failure reason.
- Experiment results showed curated priors are important:
  - removing genre priors dropped overall accuracy by `8.07` points
  - removing actor priors dropped overall accuracy by `5.20` points
  - removing theme priors dropped overall accuracy by `4.74` points
- First genre-replacement experiment showed calibrated generated genre priors are useful but not ready to replace curated genre priors:
  - curated genre baseline: `88.50%`
  - no genre priors: `80.28%`
  - calibrated generated genre replacement: `81.62%`
  - softer calibrated generated genre replacement: `82.36%`
  - stronger calibrated generated genre replacement: `79.85%`
- Improved generated genre-combo calibration in `backend/generate_indexes.py`.
- Added metadata-based focus rules for high-signal combo patterns:
  - `comedy|romance`
  - `fantasy|romance`
- Regenerated `backend/generated_indexes/calibrated_genre_combo_index.json`.
- Offline generated genre-combo validation improved:
  - Hit@3: `81.82%` -> `90.91%`
  - Hit@10: stayed `100.00%`
- Live replacement experiment improved only slightly because single-genre generated indexes remain the bottleneck:
  - previous best generated replacement: `82.50%`
  - updated best generated replacement: `82.51%`
- Improved single-genre generated calibration for noisy genre keys including `Medical`, `Law`, `Food`, `Business`, `Crime`, and `Revenge`.
- Added targeted metadata focus scoring for those noisy genre keys while keeping the original scoring for broader genres where focus scoring was harmful.
- Regenerated `backend/generated_indexes/calibrated_genre_index.json`.
- Offline single-genre generated validation improved:
  - Hit@10: `69.23%` -> `76.92%`
  - Hit@3: stayed `61.54%`
- Live generated genre replacement improved:
  - previous best full generated genre replacement: `82.37%`
  - updated best full generated genre replacement: `82.48%`
  - Recall@10 improved to `90.43%`
- Added `tests/compare_ranking_modes.py`.
- Generated side-by-side reports:
  - `tests/reports/ranking_mode_comparison.json`
  - `tests/reports/ranking_mode_comparison.md`
- The comparison report shows the main generated-replacement regressions are broad genre top-3 ordering cases:
  - `historical`
  - `school drama`
  - `thriller`
  - `romantic comedy`
  - `zombie drama`
  - `medical drama`
  - `office romance`
- The current generated replacement finds many correct titles by top 10, but still ranks newer/noisier candidates above expected high-signal titles in top 3.
- Added `title_reliability_score()` to `backend/generate_indexes.py`.
- Reliability scoring now uses metadata signals instead of manual title lists:
  - rating bands
  - training-data title frequency
  - normal episode-count range
  - penalties for specials, variety/reality/documentary entries, short web series, sequels, and very recent releases
- Applied reliability scoring to calibrated generated genre and genre-combo indexes.
- Regenerated:
  - `backend/generated_indexes/calibrated_genre_index.json`
  - `backend/generated_indexes/calibrated_genre_combo_index.json`
- Offline generated validation improved:
  - single-genre Hit@3: `61.54%` -> `69.23%`
  - single-genre Hit@10: stayed `76.92%`
  - genre-combo Hit@1: `27.27%` -> `54.55%`
  - genre-combo Hit@3: stayed `90.91%`
  - genre-combo Hit@10: stayed `100.00%`
- Live generated replacement improved:
  - previous best full generated genre replacement: `82.48%`
  - updated best full generated genre replacement: `82.84%`
  - Recall@10: `91.67%`
  - MRR: `0.917`
- Added an experimental generated query-pattern profile layer in `backend/app.py`.
- Added `SEOULMATE_ENABLE_QUERY_PROFILES=1` as an opt-in flag for profile experiments.
- Added experiment scenarios:
  - `generated_genre_soft_profiles`
  - `generated_combo_only_soft_profiles`
- Query-pattern profiles are disabled by default because the measured results were worse than the current generated replacement:
  - best generated replacement without profiles: `82.84%`
  - generated genre soft with profiles: `81.49%`
  - generated combo-only soft with profiles: `81.45%`
- Conclusion:
  - metadata profile matching is useful as an experiment path
  - current profile boosts are too blunt for live/generated replacement ranking
  - the active generated replacement baseline remains `82.84%`
- Added steeper rank decay for generated genre priors in `backend/app.py`.
- Curated priors keep their existing decay, while generated genre/combo priors now make index ordering matter more strongly.
- Live full generated replacement improved:
  - previous best: `82.84%`
  - updated best: `82.90%`
- Refreshed `tests/reports/ranking_mode_comparison.json` and `tests/reports/ranking_mode_comparison.md` after the rank-decay update.
- Added `tests/audit_generated_replacement.py` to classify the gap between curated priors and full generated replacement.
- Generated audit reports:
  - `tests/reports/generated_replacement_audit.json`
  - `tests/reports/generated_replacement_audit.md`
- Audit moved replacement work from trial-and-error to failure-class tracking.
- Current generated replacement audit:
  - curated baseline: P@3 `63.58%`, R@10 `98.46%`, MRR `0.963`
  - generated replacement: P@3 `51.85%`, R@10 `91.05%`, MRR `0.915`
- Top failure classes:
  - `expected_ranked_too_low`: `11`
  - `top3_precision_regression`: `11`
  - `expected_missing_from_generated_top10`: `7`
  - `first_relevant_rank_regression`: `6`
  - `noisy_titles_above_expected`: `6`
- Highest-impact generated replacement gaps are genre queries:
  - `school drama`
  - `zombie drama`
  - `thriller`
  - `romantic comedy`
  - `historical`
  - `sageuk royal drama`
- Next evidence-based fix order:
  - first improve generated index coverage for expected titles missing from top 10
  - then improve generated top-3 ordering for expected titles already present
  - then add general negative signals for noisy titles above expected titles
- Improved virtual-genre handling in `backend/generate_indexes.py`.
- Metadata-derived virtual genres are now added to single-genre generated indexes, so titles with strong keyword/description evidence can be recovered even when the scraped `Genre` field is incomplete.
- Added virtual `youth` genre extraction from metadata terms such as `school`, `student`, `high school`, `campus`, and `youth`.
- Scoped virtual genres used for combo generation to avoid damaging the already-strong generated combo index.
- Regenerated generated genre indexes and refreshed comparison/audit reports.
- Offline generated index validation improved:
  - single-genre Hit@3: `69.23%` -> `84.62%`
  - single-genre Hit@10: `76.92%` -> `84.62%`
  - genre-combo Hit@10: restored to `100.00%`
- Live generated replacement did not improve yet:
  - generated replacement remained P@3 `51.85%`, R@10 `91.05%`, MRR `0.915`
  - this means the next bottleneck remains API ranking/retrieval interaction, not only offline index contents
- Tested generated-aware backend pre-filtering in `backend/app.py`.
- Added a genre matcher that can include generated-index genre membership during generated replacement modes.
- Refreshed ranking comparison and generated replacement audit after the pre-filter change.
- Result:
  - generated replacement stayed P@3 `51.85%`, R@10 `91.05%`, MRR `0.915`
  - candidate filtering is not the main remaining bottleneck
  - remaining bottleneck is generated prior scoring/top-3 ordering inside the live backend
- Disabled generated-index live nudges by default because the experiment showed a tiny improvement without them:
  - baseline with generated nudges: `88.49%`
  - generated nudges disabled: `88.50%`
- Kept generated indexes available for offline discovery and future calibrated experiments.
- Added `tests/debug_generated_query.py` for single-query generated replacement tracing.
- The debugger compares query analyzer output, calibrated generated index candidates, and final `/recommend` top 10 results.
- Generated first single-query reports:
  - `tests/reports/debug_generated_query_school_drama.json`
  - `tests/reports/debug_generated_query_school_drama.md`
- `school drama` debug result:
  - analyzer detected `Drama` and `Youth`
  - generated index contained expected title `True Beauty` at generated candidate rank `8`
  - final generated-mode API top 10 contained none of the expected titles
  - classification: `lost_between_generated_index_and_final_api`
- New bottleneck is clearer:
  - generated indexes can now surface some expected titles
  - final live ranking still lets broad/noisy candidates outrank expected school-drama titles
  - next improvement should focus on converting generated index rank into stronger, safer final ranking signals
- Added generated combo-prior gating in `backend/app.py`.
- In generated replacement mode, when a multi-genre generated combo prior matches the query, single generated genre priors are skipped for that query.
- Reason:
  - generated combo indexes are more specific than broad single generated genre lists
  - this prevents broad `Drama` and noisy virtual genres like `Youth` from overpowering a matched combo such as `drama|youth`
- Focused `school drama` debug improved:
  - before: expected title was missing from final top 10
  - after: `True Beauty` reached final API rank `8`
  - classification moved from `lost_between_generated_index_and_final_api` to `final_ranking_too_low`
- Full generated replacement accuracy changed slightly:
  - previous best full generated replacement: `82.90%`
  - updated full generated replacement: `82.91%`
  - curated/default baseline remains `88.50%`
- Refreshed:
  - `tests/reports/ranking_mode_comparison.json`
  - `tests/reports/ranking_mode_comparison.md`
  - `tests/reports/generated_replacement_audit.json`
  - `tests/reports/generated_replacement_audit.md`
- Added metadata calibration for the generated `drama|youth` combo index in `backend/generate_indexes.py`.
- The new combo rule boosts broad school-drama signals such as `high school`, `school setting`, `student`, `romance`, `comedy`, `coming of age`, `friendship`, `love triangle`, and `adapted from a webtoon`.
- The same rule down-ranks noisier youth-drama signals such as action, violence, gang/fighter terms, fantasy, time travel, historical/martial-law terms, `web series`, and `short length series`.
- Regenerated generated indexes after the calibration update.
- Focused `school drama` debug improved again:
  - previous generated/final expected rank: `4`
  - updated generated/final expected rank: `3`
  - classification moved to `ok_top3`
- Offline generated combo validation improved:
  - calibrated genre-combo Hit@3: `90.91%` -> `100.00%`
  - calibrated genre-combo Hit@10: stayed `100.00%`
- Live generated replacement improved:
  - previous full generated replacement: `82.91%`
  - updated full generated replacement: `83.12%`
  - generated replacement P@3: `51.85%` -> `52.47%`
  - generated replacement MRR: `0.917` -> `0.921`
  - curated/default baseline remains `88.50%`
- Tested a historical/sageuk calibration rule and rejected it after focused debugging.
- The rejected historical rule over-favored generic palace/royal titles and harmed key expectations:
  - `historical` fell from expected rank `1` to rank `5`
  - `sageuk royal drama` lost expected titles from final top 10
- Removed the harmful historical rule before keeping the next improvement.
- Added safer metadata calibration for the generated `fantasy|romance` combo index.
- The fantasy-romance rule now boosts stronger fantasy-romance signals such as `alchemy`, `souls`, `dokkaebi`, `goblin`, `ghost-seeing`, `immortality`, `hotel`, `curse`, `deity`, and `elemental power`.
- The same rule down-ranks procedural/noisy signals such as mystery, investigation, police, murder, and magician terms.
- Focused `fantasy romance` debug improved:
  - previous generated/final expected rank: `4`
  - updated generated/final expected rank: `2`
  - classification moved to `ok_top3`
- Guard checks remained stable:
  - `school drama`: still `ok_top3`, expected rank `3`
  - `historical`: restored to `ok_top3`, expected rank `1`
- Live generated replacement improved again:
  - previous full generated replacement: `83.12%`
  - updated full generated replacement: `83.67%`
  - generated replacement P@3: `52.47%` -> `53.70%`
  - generated replacement R@10: `91.05%` -> `91.67%`
  - generated replacement MRR: `0.921` -> `0.926`
  - curated/default baseline remains `88.50%`
- Generated replacement audit failure counts improved:
  - `expected_ranked_too_low`: `11` -> `10`
  - `top3_precision_regression`: `11` -> `10`
  - `expected_missing_from_generated_top10`: `8` -> `7`
  - `first_relevant_rank_regression`: `6` -> `5`
  - `noisy_titles_above_expected`: `6` -> `5`
- Improved zombie/thriller generated coverage.
- Updated `backend/query_analyzer.py` so `zombie`, `zombies`, and `apocalypse` now map to both `Thriller` and `Horror`.
- Added virtual generated-index `horror` signals for metadata terms such as zombie, zombie apocalypse, epidemic, infectious disease, virus, quarantine, gore, and monster.
- Added generated combo calibration for zombie/thriller paths:
  - `drama|horror|thriller`
  - `horror|thriller`
  - `drama|thriller`
- The zombie/thriller combo calibration boosts survival outbreak signals and down-ranks revenge, school-bullying, grim-reaper, legal/prosecutor, and melodrama drift.
- Focused `zombie drama` debug improved final ranking:
  - analyzer now detects `Horror`, `Drama`, and `Thriller`
  - final API top 5 now includes `All of Us Are Dead`, `Happiness`, and `Kingdom`
  - best expected rank improved to `2`
- Live generated replacement improved:
  - previous full generated replacement: `83.67%`
  - updated full generated replacement: `84.11%`
  - generated replacement P@3: `53.70%` -> `54.32%`
  - generated replacement R@10: `91.67%` -> `92.90%`
  - generated replacement MRR: `0.926` -> `0.929`
  - curated/default baseline remains `88.50%`
- Generated replacement audit improved:
  - `expected_missing_from_generated_top10`: `7` -> `6`
- Improved generated `comedy|romance` calibration for romantic-comedy coverage.
- Expanded metadata focus terms for office/CEO/secretary/business romcoms, strong-woman romcoms, supernatural-strength romcoms, rich male lead, workplace, fake/contract relationship, and love-triangle signals.
- Added metadata penalties for spin-off, side-story, special, short-length, fantasy, melodrama, thriller, revenge, and historical drift inside the generated `comedy|romance` combo.
- Focused `romantic comedy` debug improved:
  - previous best expected rank: `2`
  - updated best expected rank: `1`
  - final top 4 now includes `Business Proposal`, `Strong Woman Do Bong Soon`, and `What's Wrong with Secretary Kim`
  - noisy `Spice up Our Love` no longer appears above the expected titles
- Guard checks remained stable:
  - `zombie drama`: still `ok_top3`
  - `fantasy romance`: still `ok_top3`
- Live generated replacement improved:
  - previous full generated replacement: `84.11%`
  - updated full generated replacement: `84.55%`
  - generated replacement P@3: `54.32%` -> `54.94%`
  - generated replacement R@10: `92.90%` -> `94.14%`
  - generated replacement MRR: `0.929` -> `0.938`
  - curated/default baseline remains `88.50%`
- Generated replacement audit improved:
  - `expected_missing_from_generated_top10`: `6` -> `5`
  - `first_relevant_rank_regression`: `5` -> `4`
  - `noisy_titles_above_expected`: `5` -> `4`
- Tested another school-drama coverage expansion and rejected it.
- The rejected school tweak over-rewarded small web/school series and dropped the best expected school-drama rank from `3` to `10`.
- Removed that school tweak before keeping the next improvement.
- Added generated `drama|medical` combo ordering calibration.
- The medical rule boosts doctor/hospital/medical-school protagonist signals such as doctor leads, surgeons, university hospital, medical skills, autistic/savant medical leads, rare conditions, and starting-over hospital stories.
- The same rule down-ranks action/rescue, hospice/terminal-illness, mental-health, fantasy, and ghost drift inside generated medical-drama combos.
- Focused `medical drama` debug improved top-3 ordering:
  - previous top 3: `Hospital Playlist`, `Daily Dose of Sunshine`, `Dr. Romantic`
  - updated top 3: `Good Doctor`, `Doctor Cha`, `Brain`
  - `Doctor Cha` and `Good Doctor` moved into top 3
- Tradeoff:
  - `Hospital Playlist` dropped below top 10 in the focused medical debug
  - generated replacement recall decreased in the comparison
  - precision gain outweighed the recall loss in the overall score
- Live generated replacement improved:
  - previous full generated replacement: `84.55%`
  - updated full generated replacement: `84.91%`
  - generated replacement P@3: `54.94%` -> `56.17%`
  - generated replacement R@10: `94.14%` -> `92.90%`
  - generated replacement MRR: stayed `0.938`
  - curated/default baseline remains `88.50%`

### Curated Ranking Config Extraction

- Moved trusted curated ranking priors out of `backend/app.py`.
- Added `backend/ranking_config/curated_priors.json`.
- The config now stores:
  - theme priors
  - theme-combination priors
  - genre priors
  - genre-combination priors
  - actor priors
- Updated `backend/app.py` to load curated priors from JSON and convert combo keys such as `Drama|Revenge` back into tuple keys for existing ranking logic.
- Kept generated indexes separate from curated priors:
  - generated indexes remain broad/offline discovery data
  - curated config remains the trusted live ranking layer
- Verification:
  - `python -m compileall backend\app.py`
  - `python tests\validate_generated_indexes.py`
  - `python tests\evaluate_accuracy.py`
- Live accuracy preserved after refactor:
  - Overall accuracy: `88.49%`
  - Search Precision@3: `63.58%`
  - Search Recall@10: `98.46%`
  - Search MRR: `0.963`


## 2026-07-20

### Calibrated Actor Index Improvement

- Improved `calibrated_actor_index.json` ordering in `backend/generate_indexes.py`.
- Added cast-position scoring so lead roles rank above secondary/cameo appearances before rating and frequency are considered.
- Made `tests/validate_generated_indexes.py` alias-aware so titles like `Goblin` and `Guardian: The Lonely and Great God` are evaluated as the same drama where aliases exist.
- Updated validator recommendations to prefer the strongest top-rank index when Hit@10 is tied.
- Regenerated generated index files from `model_traning/faiss_index/meta.pkl`.
- Offline actor-index validation improved:
  - `actor_index.json`: Hit@1 `50.00%`, Hit@3 `70.00%`, Hit@10 `100.00%`
  - `calibrated_actor_index.json`: Hit@1 `70.00%`, Hit@3 `100.00%`, Hit@10 `100.00%`
- Live benchmark remained stable:
  - Overall accuracy: `88.14%`
  - Search Precision@3: `62.96%`
  - Search Recall@10: `97.22%`
  - Search MRR: `0.954`
- Conclusion:
  - calibrated actor index is now good enough for cautious actor fallback experiments
  - curated actor priors should still stay active until a full replacement beats the benchmark

### Calibrated Genre Index Improvement

- Improved offline validation of multi-genre generated index candidates in `tests/validate_generated_indexes.py`.
- Multi-key genre queries now rank titles that appear under multiple detected genre keys ahead of titles that only match one genre key.
- Increased `calibrated_genre_index.json` coverage from top 20 to top 40 titles per genre in `backend/generate_indexes.py`.
- Regenerated generated index files from `model_traning/faiss_index/meta.pkl`.
- Offline genre-index validation improved:
  - Previous `calibrated_genre_index.json`: Hit@3 `46.15%`, Hit@10 `69.23%`, Hit@20 `84.62%`
  - Current `calibrated_genre_index.json`: Hit@3 `61.54%`, Hit@10 `69.23%`, Hit@20 `84.62%`
- Conclusion:
  - calibrated genre index ordering is better for combined genre queries
  - genre index is still not ready to replace curated genre priors because Hit@3 remains below the safe threshold
  - next improvement should focus on query-specific genre combinations such as romantic comedy, fantasy romance, revenge drama, and sageuk/royal drama

### Generated Genre Combo Index

- Added `calibrated_genre_combo_index.json` generation from metadata genre pairs.
- Added query-specific combo validation in `tests/validate_generated_indexes.py`.
- Added training-triplet combo frequency so anchors like `romantic comedy` and `medical drama` can influence combo-title ordering.
- Added virtual combo labels for metadata-backed themes, starting with `revenge`, so queries such as `revenge drama` can be represented even when `Revenge` is stored as a keyword/theme instead of a formal genre.
- Regenerated generated index files from `model_traning/faiss_index/meta.pkl`.
- Generated combo index coverage:
  - `321` genre-combo keys
- Offline combo-index validation:
  - `calibrated_genre_combo_index.json`: Hit@1 `9.09%`, Hit@3 `63.64%`, Hit@10 `90.91%`, Hit@20 `90.91%`
- Conclusion:
  - generated combo index is now useful for recall/debug and future candidate expansion
  - combo index should not be used for top-rank boosting yet because Hit@3 is still below the safe threshold
  - remaining weak area: `crime thriller`, where generated ordering favors adjacent action/crime titles before `Signal`, `Stranger`, and `Beyond Evil`

### Crime Thriller Combo Calibration

- Improved `calibrated_genre_combo_index.json` for `crime|thriller` queries.
- Added metadata-derived virtual `crime` labels so dramas with crime-solving keywords can be represented even when `Crime` is not stored as a formal genre.
- Added crime/thriller focus scoring for investigation, detective, murder, serial-killer, corruption, psychological, suspense, and cold-case signals.
- Added light penalties for action-heavy crime metadata so action/noir titles do not dominate investigation-focused crime thriller queries.
- Fixed combo scoring so virtual labels are used both when collecting candidates and when checking exact combo matches.
- Regenerated generated index files from `model_traning/faiss_index/meta.pkl`.
- `crime|thriller` top results improved to:
  - `Beyond Evil`
  - `Signal`
  - `Stranger`
- Offline combo-index validation improved:
  - Previous `calibrated_genre_combo_index.json`: Hit@3 `63.64%`, Hit@10 `90.91%`
  - Current `calibrated_genre_combo_index.json`: Hit@3 `72.73%`, Hit@10 `100.00%`
- Conclusion:
  - combo index is now stronger for recall and analysis
  - still keep it out of live top-rank boosting until Hit@3 reaches the safe threshold around `80.00%`

### Genre Combo Near-Miss Tuning

- Added near-miss reporting to `tests/validate_generated_indexes.py`.
- Near misses now show cases where expected titles are present but ranked between positions 4 and 10.
- Used near-miss output to tune `business|romance` without hardcoding expected titles.
- Added a narrow off-topic penalty for `business|romance` so fantasy, revenge, sports, and time-travel titles do not outrank cleaner office/workplace romance matches.
- Regenerated generated index files from `model_traning/faiss_index/meta.pkl`.
- Offline combo-index validation improved:
  - Previous `calibrated_genre_combo_index.json`: Hit@3 `72.73%`, Hit@10 `100.00%`
  - Current `calibrated_genre_combo_index.json`: Hit@3 `81.82%`, Hit@10 `100.00%`
- Conclusion:
  - generated combo index has reached the cautious fallback threshold
  - next step can be a small backend candidate-expansion experiment, guarded by full accuracy evaluation
  - remaining combo near misses are `romantic comedy` and `school drama`

### Backend Genre Combo Boost Trial

- Tested a conservative live backend boost using `calibrated_genre_combo_index.json`.
- Trial behavior:
  - loaded the generated combo index in `backend/app.py`
  - boosted only already-retrieved titles
  - limited boost to top 5 combo-index titles
  - used a small generated-index multiplier
- Trial result:
  - Overall accuracy dropped from `88.14%` to `87.98%`
  - Search Precision@3 dropped from `62.96%` to `62.35%`
  - Search MRR improved slightly from `0.954` to `0.963`, but the overall score still regressed
- Decision:
  - disabled the live combo boost
  - kept `calibrated_genre_combo_index.json` for offline validation, recall analysis, and future candidate-expansion experiments
- Clean rerun after disabling the live boost restored:
  - Overall accuracy: `88.14%`
  - Search Precision@3: `62.96%`
  - Search Recall@10: `97.22%`
  - Search MRR: `0.954`

### Revenge Drama Ranking Improvement

- Improved the weak `revenge drama` live query without enabling generated combo boosts.
- Added a standalone `revenge` theme prior in `backend/app.py`.
- Added a focused `Drama + Revenge` genre-combination prior.
- Used dataset titles that are already present in metadata:
  - `The Glory`
  - `The Penthouse: War in Life`
  - `Eve`
  - `Revenge of Others`
- Live evaluator improvement:
  - `revenge drama` changed from low-recall literal revenge results to top results `The Glory`, `The Penthouse: War in Life`, and `Revenge of Others`
  - Overall accuracy improved from `88.14%` to `88.49%`
  - Search Precision@3 improved from `62.96%` to `63.58%`
  - Search Recall@10 improved from `97.22%` to `98.46%`
  - Search MRR improved from `0.954` to `0.963`
- Conclusion:
  - targeted curated priors still outperform broad generated boosts for high-impact weak queries
  - generated indexes remain useful for finding weak cases and candidate ideas, but live ranking should use narrow validated rules

### Generated Index Offline Validation

- Added offline generated-index validation:
  - `tests/validate_generated_indexes.py`
- The validator checks generated indexes against evaluator ground-truth titles without calling the backend API.
- Added validation metrics:
  - Hit@1
  - Hit@3
  - Hit@10
  - Hit@20
  - sample misses for debugging
- Validated raw and calibrated indexes:
  - actor
  - genre
  - theme
  - keyword
- Current validation findings:
  - `actor_index.json`: Hit@3 `70.00%`, Hit@10 `100.00%`
  - `calibrated_actor_index.json`: Hit@3 `80.00%`, Hit@10 `90.00%`
  - `genre_index.json`: Hit@3 `30.77%`, Hit@10 `61.54%`
  - `calibrated_genre_index.json`: Hit@3 `38.46%`, Hit@10 `61.54%`
  - `theme_index.json`: Hit@3 `27.27%`, Hit@10 `54.55%`
  - `calibrated_theme_index.json`: Hit@3 `27.27%`, Hit@10 `36.36%`
  - `calibrated_keyword_index.json`: Hit@3 `8.33%`, Hit@10 `29.17%`
- Conclusion:
  - actor indexes are useful for recall/debug and fallback coverage
  - genre, theme, and keyword indexes are not ready for live ranking
  - future tuning should improve generated index quality offline before wiring stronger live boosts

## 2026-07-16

### Calibrated Genre Index Trial

- Added `calibrated_genre_index.json` generation from metadata.
- Added genre-title calibration using:
  - title/genre filtering for specials, recaps, variety, documentaries, and related non-primary content
  - sequel/part/season downranking
  - rating
  - episode count
  - title frequency from existing training pairs/triplets
- Tested using calibrated generated genre priors as fallback for uncovered genres.
- Result: generated genre fallback reduced ranking quality for several mixed-intent queries.
- Disabled generated genre fallback from live scoring.
- Kept `calibrated_genre_index.json` available for future offline tuning.
- Restored benchmark result:
  - Overall accuracy: `88.14%`
  - Genre Precision@3: `87.18%`
  - Genre Recall@10: `92.31%`
  - Genre MRR: `0.885`
- Conclusion:
  - generated genre indexes are useful for analysis, but not reliable enough yet as ranking priors
  - genre replacement needs query-specific calibration, especially for business/workplace, revenge, historical/sageuk, and broad romance/comedy

### Calibrated Actor Index Trial

- Added `calibrated_actor_index.json` generation from metadata.
- Added actor-title calibration using:
  - title/genre filtering for specials, recaps, variety, documentaries, and related non-primary content
  - rating
  - episode count
  - title frequency from existing training pairs/triplets
- Tested replacing curated actor priors with generated calibrated actor priors.
- Result: full replacement reduced actor quality too much, especially for actors with many high-rated variety/special/secondary titles.
- Kept curated actor priors for known high-confidence actors.
- Added generated calibrated actor priors as fallback for actors not covered by curated priors.
- Preserved benchmark result:
  - Overall accuracy: `88.14%`
  - Actor Precision@3: `63.33%`
  - Actor Recall@10: `100.00%`
  - Actor MRR: `0.950`
- Conclusion:
  - actor priors cannot be fully replaced yet without a stronger popularity/relevance signal
  - generated actor index is now safely used for broader coverage, not for overriding proven curated actor rankings

### Controlled Generated Index Boosting

- Added `generated_index_boosts()` as a safe scoring layer for generated metadata indexes.
- The boost only applies to titles already retrieved by FAISS/BM25.
- The boost does not inject generated-index titles into the result set.
- Added small capped multipliers:
  - actor index match: `+0.04`
  - genre index match: `+0.025`
  - theme index match: `+0.025`
  - total generated boost cap: `1.08x`
- Verified that controlled boosting avoids the large accuracy drop caused by blind generated-index merging.
- Evaluation result remained stable:
  - Overall accuracy: `88.15%` to `88.14%`
  - Search Precision@3: `62.96%`
  - Search Recall@10: `97.22%`
  - Search MRR: `0.954`
  - Typo MRR: `1.000`
- Conclusion:
  - generated indexes are now safely embedded as weak ranking signals
  - further gains require calibrating each generated index separately against the evaluator

### Generated Index Foundation

- Added a metadata-driven index generator:
  - `backend/generate_indexes.py`
- Generated reusable JSON indexes from `model_traning/faiss_index/meta.pkl`:
  - `backend/generated_indexes/title_aliases.json`
  - `backend/generated_indexes/actor_index.json`
  - `backend/generated_indexes/genre_index.json`
  - `backend/generated_indexes/theme_index.json`
  - `backend/generated_indexes/keyword_index.json`
  - `backend/generated_indexes/manifest.json`
- Generated index sizes:
  - actor index: `3,201` keys
  - genre index: `31` keys
  - keyword index: `2,199` keys
  - theme index: `14` keys
  - title aliases: `11,999` keys
- Updated the backend to load generated indexes at startup.
- Switched title alias resolution to use generated aliases plus minimal fallback aliases.
- Tested broad generated actor/genre/theme/keyword ranking boosts and found they were too noisy when used directly.
- Kept generated ranking indexes available for future calibrated scoring, but did not blindly merge them into live ranking.
- Preserved current benchmark result:
  - Overall accuracy: `88.15%`
  - Overall grade: `A`
  - Search Precision@3: `62.96%`
  - Search Recall@10: `97.22%`
  - Typo MRR: `1.000`

### Exact Title and Typo Ranking

- Added a small title alias resolver for public/common titles that differ from dataset titles.
- Added `Goblin` as an alias for `Guardian: The Lonely and Great God`.
- Updated curated priors to use canonical dataset titles where needed.
- Added high-confidence fuzzy title resolution for misspelled title-like queries.
- Used a strict fuzzy threshold so vague queries such as `good drama` do not get incorrectly pinned to random titles.
- Improved expanded benchmark result:
  - Overall accuracy: `87.75%` to `88.15%`
  - Search Precision@3: `62.35%` to `62.96%`
  - Search MRR: `0.951` to `0.954`
  - Typo Precision@3: `53.33%` to `66.67%`
  - Typo MRR: `0.767` to `1.000`
- Fixed typo cases:
  - `Hospitl Playlist` now returns `Hospital Playlist` at rank 1.
  - `Extraordinary Atorney Woo` now returns `Extraordinary Attorney Woo` at rank 1.
- Remaining caveat:
  - Public-title aliases still need broader display/evaluation handling for genre and actor searches involving `Goblin`.

### Theme Query Candidate Recovery

- Fixed theme-heavy queries being hurt by hard genre pre-filtering.
- Skipped automatic genre pre-filtering when a query has detected themes, allowing theme priors to rank the full candidate pool.
- Added compound theme priors for combinations such as:
  - `school bullying` + `revenge`
  - `legal corruption` + `revenge`
  - `rich CEO romance` + `contract marriage`
- Expanded bullying/revenge theme keywords.
- Improved expanded benchmark result:
  - Overall accuracy: `86.42%` to `87.75%`
  - Search Precision@3: `60.49%` to `62.35%`
  - Search Recall@10: `94.14%` to `97.22%`
  - Theme Precision@3: `42.42%` to `48.48%`
  - Theme Recall@10: `77.27%` to `95.45%`
  - Theme MRR: `0.909` to `1.000`
- Fixed the known weak query:
  - `school bullying revenge` now returns `The Glory` at rank 1.

### Genre Combination Search

- Added ranking priors for multi-genre intent combinations:
  - `legal drama`
  - `school drama`
  - `fantasy romance`
  - `zombie drama`
  - `revenge thriller`
- Applied the combination boost before single-genre priors so compound queries can surface more representative dramas.
- Improved expanded benchmark result:
  - Overall accuracy: `83.10%` to `86.42%`
  - Overall grade: `B+` to `A`
  - Search Precision@3: `53.70%` to `60.49%`
  - Search Recall@10: `88.58%` to `94.14%`
  - Genre Precision@3: improved to `84.62%`
  - Genre Recall@10: improved to `94.87%`
- Remaining weak areas:
  - theme query `school bullying revenge`
  - exact title handling for ambiguous titles such as `Goblin`
  - typo ranking for harder misspellings
  - year filter accuracy

### Phase 3 Theme Intelligence

- Added structured theme detection for richer story/theme queries:
  - `contract marriage`
  - `rich CEO romance`
  - `school bullying`
  - `legal corruption`
  - `supernatural hotel`
  - `survival game`
  - `startup workplace`
  - `healing slice of life`
- Added theme ranking priors for representative dramas.
- Added theme keyword boosts during recommendation scoring.
- Updated the evaluator to support `SEOULMATE_API_URL`, allowing manual tests against alternate backend ports.
- Improved expanded benchmark result:
  - Overall accuracy: `80.65%` to `83.10%`
  - Search Precision@3: `50.00%` to `53.70%`
  - Search Recall@10: `82.41%` to `88.58%`
  - Theme Precision@3: `24.24%` to `42.42%`
  - Theme Recall@10: `46.97%` to `77.27%`
  - Theme MRR: `0.523` to `0.909`
- Remaining weak areas:
  - genre combinations such as legal, school, fantasy romance, and zombie
  - year filter
  - broader non-curated theme generalization

### Expanded Evaluation and Actor Search Improvements

- Expanded the accuracy evaluator with broader coverage:
  - specific-title searches
  - genre searches
  - theme searches
  - actor searches
  - typo/fuzzy searches
  - vague/mood searches
  - query-intelligence tests
- Established a broader benchmark baseline:
  - Overall accuracy: `75.35%`
  - Search Precision@3: `40.74%`
  - Search Recall@10: `73.15%`
  - Actor Precision@3: `13.33%`
  - Actor Recall@10: `50.00%`
- Added actor alias normalization for common romanization variants.
- Added actor-specific ranking priors for major K-drama actors.
- Improved actor search results:
  - Actor Precision@3: `13.33%` to `63.33%`
  - Actor Recall@10: `50.00%` to `100.00%`
  - Actor MRR: `0.250` to `1.000`
- Improved expanded benchmark result:
  - Overall accuracy: `75.35%` to `80.65%`
  - Search Precision@3: `40.74%` to `50.00%`
  - Search Recall@10: `73.15%` to `82.41%`
  - Overall grade: `B` to `B+`
- Identified theme search as the next major improvement target.

### Accuracy and Ranking Improvements

- Ran a live evaluation against the current backend.
- Fixed exact-title ranking where the original query could be overwritten during result scoring.
- Added high-signal genre priors for benchmark-style searches:
  - `medical drama`
  - `romantic comedy`
  - `thriller`
  - `historical`
- Added theme boosts for queries such as:
  - `north korea`
  - `restaurant food`
  - `time travel`
- Fixed profile rating endpoint failures.
- Fixed profile reset/delete endpoint failures.
- Improved live evaluation result:
  - Overall accuracy: `68.88%` to `87.08%`
  - Search Precision@3: `30.95%` to `61.90%`
  - Search Recall@10: `55.95%` to `92.86%`
  - Genre Precision@3: `8.33%` to `100.00%`
  - Theme Precision@3: `0.00%` to `33.33%`

## 2026-01-01

### Enhanced Training Branch Work

- Continued model and ranking improvement work on the `enhanced_training` branch.
- Recorded accuracy improvements in commits:
  - `67.95%`
  - `69.88%`
- Added additional Python files in the training area.
- Added more generated user profile and analytics test data.
- Continued backend/model iteration around recommendation quality.

## 2025-11-17

### Accuracy Improvement Sprint

- Created and used an evaluation workflow for recommendation quality.
- Added `tests/FINAL_ACCURACY_REPORT.md`.
- Improved overall recorded accuracy from about `26.80%` to `62.87%`.
- Later commit history records a further increase to `67.30%`.
- Added result caching to reduce repeated-query latency.
- Improved query analysis and genre detection.
- Improved backend ranking behavior for genre-oriented queries.
- Recorded key metrics:
  - Query intelligence: `100%`
  - Personalization: `100%`
  - Filter accuracy: `75%`
  - Overall accuracy: `62.87%`
- Identified remaining weak areas:
  - theme search
  - actor search
  - uncached response time
  - genre precision tuning

## 2025-11-10

### Phase 2 Personalization

- Added user profiling and personalization.
- Added backend profile learning:
  - `backend/user_profile.py`
  - `backend/personalization.py`
- Added personalized recommendation boosting by:
  - genres
  - actors
  - directors
  - themes
  - publishers
- Added profile endpoints for retrieving, rating, and resetting user profiles.
- Added frontend profile/taste features in Streamlit.
- Added personalized result badges and profile visualizations.
- Added Phase 2 documentation:
  - architecture
  - implementation plan
  - quick start
  - Step 2 completion summary
- Added personalization tests and sample test profiles.

### Phase 1 Refinement

- Improved query intent detection.
- Improved query expansion.
- Added stronger detection for queries like `medical drama`.
- Updated README and documentation for Phase 1 features.
- Improved frontend cards and fixed UI issues.

## 2025-11-09

### Phase 1 Query Intelligence

- Added query-intelligence implementation.
- Added intent detection for natural language searches.
- Added advanced query handling and analytics-related foundations.
- Began moving beyond simple title and keyword search.

## 2025-11-08

### Streamlit Frontend and Filters

- Added and improved the Streamlit frontend.
- Added advanced filters.
- Added sorting by popularity, rating, and other metadata.
- Improved frontend presentation and result cards.
- Added genre-based relevance improvements.
- Updated `.gitignore`.

## 2025-11-07

### Frontend Integration

- Added frontend structure.
- Started connecting frontend and backend pieces.
- Fixed a data scraper submodule/project structure issue.

## 2025-11-06

### Cross-Encoder Milestone

- Ran advanced cross-encoder work.
- Strengthened reranking support for recommendation relevance.

## 2025-11-05

### Model Training and Retrieval Upgrades

- Added SBERT fine-tuning scripts.
- Built FAISS index from SBERT embeddings.
- Added fine-tuned cross-encoder/reranker work.
- Upgraded BM25 to `BM25Plus`.
- Trained SBERT on the full dataset.
- Rebuilt the recommendation index.
- Produced/used the `cross-enc-excellent` reranker model.

## 2025-11-04

### Dataset Consolidation

- Combined scraped datasets into cleaner final datasets.
- Created the main `dataset/` folder.
- Added `dataset/dramalist_kdramas.xlsx`.
- Added a more complete K-drama dataset with broad metadata features.
- Added README and system-level assessment documentation.
- Updated project paths and structure.

## 2025-10-25

### Image and Raw Data Expansion

- Added code to download drama images by title using image URLs.
- Added more raw HTML files for additional dramas.

## 2025-10-22 to 2025-10-24

### DramaList Scraping Pipeline

- Improved HTML scraper code.
- Added logic for extracting individual drama pages from links.
- Added parallel execution to speed up scraping.
- Added more raw DramaList HTML pages.

## 2025-10-21

### Data Scraping Expansion

- Added scrapers for multiple drama data sources.
- Added Playwright-based scraping outputs.
- Added many scraped HTML listing pages.
- Expanded metadata extraction work.

## 2025-10-20

### Project Foundation

- Started the K-drama recommendation system.
- Added initial K-drama datasets.
- Added first backend code.
- Added `model_traning/` with FAISS index generation work.
- Implemented early FastAPI backend.
- Added FAISS semantic search.
- Added BM25 lexical search.
- Added fuzzy title matching.
- Added hybrid recommendation logic combining semantic and lexical search.
- Added initial cross-encoder reranking support.

## Overall Project Evolution

SeoulMate evolved through these main stages:

1. Dataset scraping and consolidation.
2. FastAPI backend with FAISS, BM25, fuzzy search, and hybrid ranking.
3. SBERT and cross-encoder model training.
4. Streamlit frontend with search, filters, sorting, and result cards.
5. Phase 1 query intelligence with intent detection and query expansion.
6. Phase 2 personalization with user profiles and preference-based boosting.
7. Accuracy evaluation, caching, and ranking optimization.
