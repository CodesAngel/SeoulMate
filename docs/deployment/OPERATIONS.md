# Running SeoulMate: deploy, undo, limits, logs, alerts

What to do on the server (Azure VM), in GitHub and in Vercel. Backups have their own page: [BACKUPS.md](BACKUPS.md).

## Going live the first time

For the ten changes of 2026-12-29. Do these in order; afterwards only "Update the server" is needed.

1. **Before the merge:** make the trusted key and the backup passphrase, and save them ("The trusted key" below, and
   "Setup" in [BACKUPS.md](BACKUPS.md)).
2. **On the server**, see which settings start to count now. Until now, `SEOULMATE_` lines in this file did nothing:

   ```bash
   grep '^SEOULMATE_' ~/SeoulMate/backend/.env | cut -d= -f1
   ```

3. **Merge** when all checks are green. Vercel then deploys the website by itself. Until step 5, reporting a post fails.
4. **Backup:** in GitHub, Actions > Backup > Run workflow. Go on only when it is green.
5. **Update the server.** The deploy script isn't there yet, so take it from `main` this one time:

   ```bash
   cd ~/SeoulMate && git fetch origin main && git show origin/main:scripts/deploy_server.sh > /tmp/deploy.sh && bash /tmp/deploy.sh --migrate
   ```

6. **Check:** run "API monitor" by hand in GitHub Actions. It should be green, without "Visitor limits are off". If that
   warning shows, see "Request limits".
7. **Add yourself as moderator** (last section), and open a few pages: search, a drama, the community.
8. **Run both search suites** against the live API, as `SESSION.md` says, and tick the list there.

## Update the server

```bash
bash ~/SeoulMate/scripts/deploy_server.sh
```

It updates the code, installs packages if the list changed, checks the code, restarts, waits until the new version
answers and tries one search. If something fails, it puts the previous version back by itself and says so. Search is
offline for one to two minutes during a restart, because the search model has to load.

- **There is a new migration:** the script stops and changes nothing. Make sure a backup from today exists, then:

  ```bash
  bash ~/SeoulMate/scripts/deploy_server.sh --migrate
  ```

- **Undo the last update:**

  ```bash
  bash ~/SeoulMate/scripts/deploy_server.sh --rollback
  ```

  The database keeps its newest migration. That is safe as long as migrations only add things.

- **What runs now, and what is waiting:**

  ```bash
  bash ~/SeoulMate/scripts/deploy_server.sh --status
  ```

A catalog release and a deploy never run at the same time: both take the lock `~/.seoulmate-deploy.lock`.

The website is separate: Vercel deploys every push to `main`. To undo it, use "Instant Rollback" in the Vercel dashboard.

## The trusted key

One random key lets our own programs skip the per-visitor limits and read the response times. It gives no access to
accounts or data. Make one:

```bash
openssl rand -hex 32
```

Save the same value as `SEOULMATE_TRUSTED_KEY` in:

1. `backend/.env` on the server (then restart)
2. GitHub: Settings > Secrets and variables > Actions, for the hourly check
3. Vercel: Settings > Environment Variables (never with `NEXT_PUBLIC_` in front), then redeploy

Without it everything still works: the hourly check then only looks at whether the API is up, and a crawler that opens
many pages at once could make Vercel's servers hit the visitor limit.

## Request limits

| Who | What | Limit |
|---|---|---|
| Visitor (address) | Searches | 60 a minute |
| Visitor | Suggestions while typing | 50 in 10 seconds |
| Visitor | Everything else | 300 a minute |
| Account | Posts | 10 an hour |
| Account | Comments | 30 in 10 minutes |
| Account | Likes | 100 in 10 minutes |
| Account | Reports | 20 an hour |

The numbers are at the top of `backend/rate_limit.py`. To switch all limits off without a code change, put
`SEOULMATE_RATE_LIMITS=0` in `backend/.env` and restart.

**Check once after going live** that Nginx passes on the visitor's address:

```bash
grep -rn "X-Forwarded-For" /etc/nginx/sites-enabled/
```

It must show `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`. If it is missing, nobody is limited,
and the "API monitor" run warns "Visitor limits are off". Add the line inside the `location` block that has `proxy_pass`, then:

```bash
sudo nginx -t && sudo systemctl reload nginx
```

## Logs

One JSON object per line. Follow them:

```bash
journalctl -u seoulmate-api -o cat -f
```

Only errors and slow requests of the last hour, for example over 2 seconds:

```bash
journalctl -u seoulmate-api -o cat --since "1 hour ago" | grep '"msg": "request"' | python3 -c 'import json,sys; [print(l, end="") for l in sys.stdin if (r := json.loads(l))["status"] >= 500 or r["ms"] > 2000]'
```

Every answer has an `X-Request-ID` header, and the same id is in the log line. The request lines hold no search text,
addresses, emails or account ids. Two exceptions to know about: `SEOULMATE_LOG_LEVEL=DEBUG` adds what people searched
for, so only use it to find a problem, and Nginx keeps its own `/var/log/nginx/access.log`, which has addresses and full
links with the search in them.

## Response times

P95 is the time that 95 of 100 requests stay under. For any period:

```bash
journalctl -u seoulmate-api -o cat --since "24 hours ago" | ~/SeoulMate/.venv/bin/python ~/SeoulMate/scripts/latency_report.py
```

`.github/workflows/api-monitor.yml` checks every hour and fails when the API is down or too slow. GitHub then emails the
person who last changed the schedule, if their notification settings allow it (GitHub > Settings > Notifications >
Actions).

## Moderators

```bash
cd ~/SeoulMate && .venv/bin/python scripts/set_moderator.py add someone@example.com
```

`remove` and `list` work the same way. Moderators get a "Moderation" page in the community. See
[COMMUNITY.md](../guides/COMMUNITY.md).
