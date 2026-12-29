# Community system

SeoulMate includes a spoiler-safe K-drama community where visitors can read discussions, reviews, and recommendations, and signed-in members can share insights and join conversations. This is Phase 1 (the MVP). To try it locally, see [Test the community system](QUICKSTART.md#test-the-community-system-phase-1).

## Routes

| Route | Purpose | Access |
| --- | --- | --- |
| `/community` | Feed with Trending, Recent, Reviews, Recommendations tabs, search, and drama filtering | Public read |
| `/community/new` | Post composer for discussions, reviews (with 1–10 scores), and recommendations linked to dramas | Authenticated |
| `/community/[postId]` | Complete post detail, full markdown/body, associated drama links, reaction heart, and comments | Public read, authenticated comments |
| `/community/edit/[postId]` | Post editor for authors to update their title, body, spoiler flag, and review rating | Post author only |
| `/community/moderation` | Open reports and hidden posts and comments | Moderators |

## Homepage sections

- **Trending in the community**: four engagement-ranked posts placed after the statistics strip and before "Start with these", showing drama thumbnails, short titles, post type badges, spoiler tags, comment/like counts, and participant avatars.
- **From the community**: three recent community posts placed after the mood section, showing author avatars, relative post timestamps, drama poster banners, like buttons, comment links, and a "Join the conversation" CTA.

## Database and security

The schema is managed by the Alembic migration `backend/migrations/versions/f2c84d1e9a73_add_community_system.py`:

- `community_posts`: UUID primary key, `user_id` referencing `profiles(id)` (CASCADE), nullable `drama_id` referencing `dramas(id)` (SET NULL), post type (`discussion`, `review`, `recommendation`), title (max 120 chars), body (max 2,000 chars), rating (1.0–10.0), `contains_spoilers` boolean, timestamps with triggers.
- `community_comments`: UUID primary key, `post_id` (CASCADE), `user_id` (CASCADE), body (max 1,000 chars), `contains_spoilers` boolean, timestamps.
- `community_reactions`: `post_id` (CASCADE), `user_id` (CASCADE), `reaction_type` (`like`), unique constraint on `(post_id, user_id, reaction_type)`.
- Row Level Security (RLS) is enabled on all community tables: anonymous users have read-only access; authenticated members can only create content under their own identity, edit/delete their own posts and comments, and add/remove their own reactions.

Migration `e4b9c2a7d615_add_moderators_and_reports.py` adds:

- `moderators`: who may hide content. `community_reports`: one row per member per post or comment. The public Supabase API has no access to either.
- `hidden_at`, `hidden_by` and `hidden_reason` on posts and comments. The public read rules skip hidden rows, and comments under a hidden post.
- It only adds, so the previous version of the API keeps working on it. A downgrade makes everything hidden public again.

## API endpoints

**Public:**

- `GET /community/posts`: list posts with cursor/page pagination, post-type filtering, search query, drama filter, and trending or recent sorting.
- `GET /community/posts/{post_id}`: one post with drama details, author profile, reaction counts, and author permissions.
- `GET /community/posts/{post_id}/comments`: comments, oldest first.
- `GET /community/trending`: the top 4 posts by trending score.

**Authenticated:**

- `POST /community/posts`: create a discussion, review, or recommendation (201 Created).
- `PATCH /community/posts/{post_id}`: edit the title, body, rating, or spoiler flag (author only).
- `DELETE /community/posts/{post_id}`: delete a post and cascade its reactions and comments (204 No Content, author only).
- `POST /community/posts/{post_id}/comments`: post a comment (201 Created).
- `PATCH /community/comments/{comment_id}`: edit a comment's body or spoiler flag (author only).
- `DELETE /community/comments/{comment_id}`: delete a comment (204 No Content, author only).
- `PUT /community/posts/{post_id}/like`: like a post (idempotent).
- `DELETE /community/posts/{post_id}/like`: remove the like.
- `POST /community/posts/{post_id}/report` and `POST /community/comments/{comment_id}/report`: tell the moderators, with a `reason` (`spam`, `abuse`, `spoiler`, `other`) and optional `details` (max 500 chars). Not for your own words. Reporting twice changes nothing.
- `GET /community/moderation/me`: whether you are a moderator.

**Moderators** (anyone else gets a 403):

- `GET /community/moderation/queue`: open reports per item, most reported first, and what is hidden now. It never says who reported. It holds at most the 500 oldest open reports and the 100 latest hidden items.
- `PUT /community/moderation/{posts|comments}/{id}/hidden` with `{hidden, reason}`: hide it, which closes its reports, or put it back.
- `POST /community/moderation/{posts|comments}/{id}/dismiss`: close the reports and leave it.

New posts, comments, likes and reports count towards the account limits in `backend/rate_limit.py`. Over the limit gives a 429 with the time to wait.

## Moderation

Add moderators on the server, where `backend/.env` is. Nobody can become one through the website:

```bash
python scripts/set_moderator.py add someone@example.com
python scripts/set_moderator.py remove someone@example.com
python scripts/set_moderator.py list
```

What happens to something hidden:

- It is gone from lists, search, trending, counts and avatars for everybody. Opened directly it is a 404.
- Its author and moderators can still open it. They see that a moderator hid it, and the reason.
- The author can delete it, but not edit it. Nobody can like, comment on or report it.
- The homepage and the first page of `/community` are cached, so it can stay visible there for up to 10 minutes.

A member's report counts once per item, also after it was dismissed or the item was restored. If the item gets worse later, somebody else has to report it.

## Trending formula

Trending is deterministic, with no ML model or background worker:

$$\text{Trending Score} = \text{Likes} + (\text{Comments} \times 2) + \text{Recency Bonus}$$

The recency bonus gives up to 21 points to posts active within the last 7 days: $\max(0, 7 - \text{age}_{\text{days}}) \times 3$.

## Spoilers

Any post or comment marked `contains_spoilers: true` starts masked behind a "Contains spoilers — Reveal" guard. Previews in the homepage sections, feed cards, search results, and page metadata never show unmasked spoiler text. Content is revealed only when the visitor clicks "Reveal".

## Mock mode

Run `.\scripts\run_web_frontend.ps1 -Mode mock` to use the community without PostgreSQL, Docker, or FastAPI. Mock mode provides 8+ community posts (including the 4 trending and 3 homepage items), multi-user comments, spoiler guards, and in-memory create, edit, delete, like and report actions that reset when the dev server restarts. The mock user is a moderator, with sample reports and hidden posts.

## Not in Phase 1

Left for later phases:

- Nested comment threads and replies
- Follows and direct messages
- Image or media uploads in posts
- Reactions other than "like"
- Real-time push notifications (WebSockets)
- Notifications to moderators about new reports, and to authors when something is hidden
