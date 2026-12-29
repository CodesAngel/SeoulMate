# Production plan: ten changes

The plan for the "Production list" in `SESSION.md`, approved on 2026-12-29. Each change is its own commit. A change
is ticked in `SESSION.md` only when it is live, not when it is merged.

Measured on the live API before starting (2026-12-29):

| What | Value |
|---|---|
| A 20-result search | 40,587 bytes, sent uncompressed (13,856 with gzip) |
| Database timeouts set by the API | none; the website gives up after 10 s |
| Request limits | none |
| Database backups | none found in the repository |
| Tests on a real PostgreSQL | none; pytest uses SQLite |

## The changes

### 1. Automated backups
- `.github/workflows/backup.yml` runs `scripts/backup.py` every day.
- Saves: the `public` schema, the sign-in accounts (`auth.users`, `auth.identities`), avatars, and the taste profiles,
  which exist only as files on the server.
- Everything goes into one file, encrypted before it leaves the job, in a **private** Hugging Face dataset. The script
  stops if the dataset is not private. Keeps 7 daily and 4 weekly copies.
- Every run decrypts its own file, restores it into an empty PostgreSQL and compares the row count of every table.
- Posters and the search index are not included: the catalog workflow already keeps both.

### 2. Rate limiting
- In the API, not in Nginx: an Nginx refusal has no CORS headers, so the browser would show a network error.
- Per visitor: 60 searches a minute, 50 suggestions per 10 seconds, 300 other requests a minute.
- Per account: 5 posts an hour, 20 comments, 60 likes per 10 minutes, 20 reports an hour.
- A trusted key (`SEOULMATE_TRUSTED_KEY`) skips the visitor limits: for the test suites and Vercel's own servers.
- If Nginx doesn't pass on the visitor's address, everyone would look like one visitor. The visitor limits then switch
  themselves off and log a warning, rather than block the whole site.

### 3. Compression
- gzip in the API for answers over 1,000 bytes.

### 4. Database timeouts
- API only: connect 5 s, wait for a free connection 5 s, query 5 s, lock 3 s, idle transaction 15 s.
- A timeout becomes a 503 with a clear message instead of a request that hangs.
- The catalog import and migrations keep long limits, set explicitly.

### 6. Structured logging (built before 5, which reads it)
- One JSON line per request: request id, method, route, status, milliseconds. The id is also sent as `X-Request-ID`.
- `print` in the API becomes logging. Lines that contain what somebody searched for are debug only, so off.

### 5. P95 latency monitoring
- The API keeps the last hour of timings per route. `/ops/latency` shows count, P50, P95, P99 and errors (trusted key only).
- `/health` says whether the database answers and which commit is running.
- `.github/workflows/api-monitor.yml` checks both every hour and fails, which sends an email, when the API is down or P95
  is over the limit.
- `scripts/latency_report.py` gives the same numbers from the log, for any period.

### 7. Integration tests
- `tests/integration/` on a real PostgreSQL 17 in GitHub, with a stand-in for Supabase's `auth` and `storage` schemas.
- Covers: migrations up, down and up; models match the database; access rules; real signed tokens; the main API
  flows; timeouts, limits, compression; backup and restore.

### 8. Server code rollback
- `scripts/deploy_server.sh` on the server: update, install packages if they changed, restart, check, test search. If a
  check fails it returns to the previous commit by itself. `--rollback` does it by hand.
- It never undoes a migration. It stops when a migration is waiting, unless started with `--migrate`. So migrations must
  keep working with the previous version of the code.

### 9. Moderator role
- A Report button on posts and comments; moderators get a page with reports, hide, restore and dismiss.
- Hiding is reversible and hides from everyone except the author and moderators, also in Supabase's own API.
- Moderators are added on the server with `scripts/set_moderator.py`. Nobody can become one through the website.

### 10. Page transitions
- A short cross-fade between pages, with the header staying still. Off for people who prefer reduced motion, and simply
  absent in browsers without support.

## Going live

See `docs/deployment/OPERATIONS.md` for the exact steps, in order.
