# Backups

Every day at 20:41 UTC the workflow **Backup** (`.github/workflows/backup.yml`, `scripts/backup.py`) saves what exists
nowhere else, encrypts it, checks it by restoring it, and stores it in the private Hugging Face dataset
`mehmoodulhaq570/seoulmate-backups`.

**The passphrase is the only key. Without it every backup is worthless, and nobody can recover it.**

## What is saved

One file per run, for example `seoulmate-2026-12-29T2041Z.tar.gpg`, with:

| Part | Content |
|---|---|
| `public.dump` | Every table in schema `public` (catalog, profiles, watchlists, ratings, notes, posts, comments, shares) with its access rules |
| `auth.dump` | The accounts: `auth.users` and `auth.identities`, including emails and hashed passwords |
| `storage.dump` | The access rules for avatars |
| `avatars.tar` | The avatar pictures |
| `user_profiles.tar` | The taste profiles, which exist only as files on the server |
| `manifest.json` | Time, migration, PostgreSQL version, rows per table, size and checksum of each part |

The dumps and the row counts come from the same moment, also while people use the site.

**Kept:** the newest copy of each of the last 7 days, and the newest copy of each of the last 4 calendar weeks (this week
included). Older copies are removed for good, also from the dataset's history, but only after a new copy was checked and
uploaded.

**Not included:**

- Posters, the search index and the search model: the catalog workflow keeps them in its own private Hugging Face repos.
- Search and click logs (`backend/runtime_data/analytics`) and the server's own logs.
- Settings and secrets: `backend/.env`, GitHub secrets, Vercel variables, and everything set in the Supabase dashboard
  (redirect URLs, email texts, SMTP). The email texts are also in `supabase/templates/`.
- Sessions: after a restore into a new project everybody has to sign in again. Their passwords still work.
- Everything written after the last backup: up to 24 hours.

## Setup (once)

1. **Make the passphrase.** In a terminal (Git Bash works too):

   ```bash
   openssl rand -base64 33
   ```

   Save the result **first** in your password manager, and a second time somewhere that doesn't depend on that computer or on
   GitHub, for example on paper. GitHub never shows a secret again, so it is not a place to keep it.

2. **Add the secrets.** GitHub → the repository → **Settings** → **Secrets and variables** → **Actions** → tab **Secrets** →
   **New repository secret**. All of these must be under **Repository secrets**:

   | Name | Value |
   |---|---|
   | `BACKUP_PASSPHRASE` | The passphrase from step 1 (new) |
   | `DATABASE_URL` | The one in `backend/.env` on the server (session pooler, port 5432) |
   | `SUPABASE_URL` | `https://<project>.supabase.co` |
   | `VM_HOST`, `VM_USER`, `VM_SSH_KEY`, `VM_KNOWN_HOSTS` | Same values as for the catalog workflow |
   | `SEOULMATE_GITHUB_HF_TOKEN` | Exists already |

   If a name is listed only under **Environment secrets** (`catalog-approval`), add it again as a repository secret. A scheduled
   run can't use the secrets of an environment that waits for approval. GitHub doesn't show the old value, so take it from
   where it came from. What this changes: any workflow in this repository can then use these values without your approval, so
   look twice at pull requests that touch `.github/workflows/`. Workflows started from a fork don't get secrets.

3. **Check the Hugging Face token.** It needs write access. The first run creates the dataset as private. If the token is
   limited to certain repositories, that fails: create the dataset yourself on huggingface.co (**New dataset**, name
   `seoulmate-backups`, **Private**) and add it to the token's repositories with write access.

4. **Start the first run.** GitHub → **Actions** → **Backup** → **Run workflow**. The workflow must be on `main` for this.

## Check that it works

- GitHub emails you when a run fails, if **Actions** notifications are on in your GitHub settings. The run page says what went
  wrong. The page of a good run shows size, tables, rows and duration. The logs are public, so there is nothing else in them.
- Every run decrypts its own file, checks the checksums, restores it into an empty PostgreSQL 17, and compares the rows of every
  table, the migration, columns, keys, indexes, policies, grants and triggers. If anything differs, nothing is uploaded.
- If only the avatars or the taste profiles can't be fetched, the database is still saved and the run ends as failed.
- **Every few months, try it yourself.** GitHub can't check that the passphrase in your password manager is the right one. Do
  steps 1 and 2 of the restore below, with the throwaway database.

## Restore

The commands are for Linux; on Windows use Ubuntu in WSL. You need this repository, Python 3.12 or newer, `gpg`, and the
PostgreSQL 17 client tools (`pg_restore` and `psql`):

```bash
sudo apt-get install -y gpg postgresql-common
sudo /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y && sudo apt-get install -y postgresql-client-17
pip install "psycopg[binary]" requests huggingface_hub
```

The script asks for the passphrase. It only restores into an **empty** database, in one transaction: if it fails, nothing has
changed and you can try again.

### 1. Download a copy

```bash
hf auth login
hf download mehmoodulhaq570/seoulmate-backups --repo-type dataset --local-dir backups
```

If the live data is damaged rather than gone, first turn off the workflow (**Actions** → **Backup** → **⋯** → **Disable
workflow**), so that copies of the damaged data don't replace the good ones.

### 2. Into a throwaway database on your computer

To test a backup, or to look up and copy back a few lost rows by hand:

```bash
docker run --rm -d --name seoulmate-restore -e POSTGRES_PASSWORD=postgres -p 127.0.0.1:5544:5432 postgres:17
export RESTORE_DATABASE_URL=postgresql://postgres:postgres@localhost:5544/postgres
python scripts/backup.py restore backups/seoulmate-<time>.tar.gpg
psql "$RESTORE_DATABASE_URL"
docker stop seoulmate-restore    # deletes it
```

### 3. Into a new Supabase project

For when the project is lost.

1. Stop the API on the server: `sudo systemctl stop seoulmate-api`. Turn off the **Backup** and **Catalog update** workflows.
2. Create a new Supabase project (Tokyo, PostgreSQL 17). Don't run the migrations: the backup brings the tables.
3. Restore the database. The URL is under **Connect** → **Session pooler**:

   ```bash
   read -rs RESTORE_DATABASE_URL && export RESTORE_DATABASE_URL    # paste it, Enter; it stays out of the history
   python scripts/backup.py restore backups/seoulmate-<time>.tar.gpg
   ```

   This loads the accounts into Supabase's own tables, then our tables, then the trigger that makes a profile for new
   accounts, and last the avatar bucket with its rules. If only the last part fails, the message says so. Then make a public
   bucket `avatars` in the dashboard (2 MB, JPEG, PNG and WebP) and run the `CREATE POLICY` lines from
   `backend/migrations/versions/e7b4d6a19c82_add_user_avatar_storage.py` in the SQL editor.
4. Put the avatars back:

   ```bash
   export SUPABASE_URL=https://<new project>.supabase.co
   read -rs SUPABASE_SECRET_KEY && export SUPABASE_SECRET_KEY
   python scripts/backup.py upload-avatars backups/seoulmate-<time>.tar.gpg
   ```
5. Upload the posters again with `scripts/upload_posters_to_storage.py`
   ([how](../guides/QUICKSTART.md#prepare-and-upload-posters-to-local-storage)). The files are in the private dataset
   `mehmoodulhaq570/seoulmate-catalog-state`.
6. In the Supabase dashboard set the Site URL and redirect URLs, the email texts (`supabase/templates/`) and SMTP.
7. Put the new URL and keys into `backend/.env` on the server, the Vercel variables (then redeploy), the GitHub secrets, and the
   cron-job.org ping. Start the API, sign in, look at a watchlist and a post, and turn the workflows on again.

### 4. The taste profiles, on the server

```bash
python scripts/backup.py extract backups/seoulmate-<time>.tar.gpg restored
ssh <user>@<server> 'tar -C SeoulMate/backend/runtime_data -xf -' < restored/user_profiles.tar
rm -r restored    # not encrypted
```

This replaces profiles with the same name and leaves newer ones alone.

### Without the script

The format is plain `gpg`, `tar` and `pg_dump`, so a backup can be opened without this repository:

```bash
gpg --decrypt seoulmate-<time>.tar.gpg | tar -xf -
```

## What is tested

| | |
|---|---|
| Restore into a plain PostgreSQL | In every run, on the real data, and in `tests/integration/test_backup_roundtrip.py` |
| Restore into a new Supabase project | **Only on an imitation**: account tables like Supabase's, an account without superuser rights, and Supabase's default rights. Never on a real new project. Supabase has rules of its own, for example on its `storage` tables, that the imitation doesn't have |
| Upload and removal of old copies | Tests use a stand-in for Hugging Face. After the first runs, look at the dataset once: it must be private, and never hold more than 10 backups |
| Copying the taste profiles and avatars | Tests use a stand-in for the server and for Storage |

To be sure about a new Supabase project, do steps 2 to 4 once with a spare free project, and delete it afterwards.

## Privacy

- The backups hold emails, hashed passwords, private notes and watch history. They leave the job only encrypted (AES-256), into
  a dataset that must be private: the script checks that right before each upload and stops if it isn't.
- Somebody who deletes their account stays in older copies for **at most 4 weeks**, as long as the backups keep running. If they
  stop, the old copies stay too: then delete them by hand on Hugging Face, or repair the workflow.
- A restore brings back accounts that were deleted after that backup. Delete them again if you know which ones.
- Delete unpacked backups and throwaway databases when you are done.

## Changing the passphrase

Make a new one, save it, and replace the secret `BACKUP_PASSPHRASE`. Older copies still need the old passphrase, so keep it for
4 more weeks. If the passphrase may have leaked together with a backup, also delete the old copies on Hugging Face.

## When a run fails

| Message | What to do |
|---|---|
| Missing repository secrets | Setup, step 2 |
| `dramas` has 0 rows | Look at the live database before anything else |
| `server version mismatch` | Supabase runs a newer PostgreSQL: raise 17 in `backup.yml` (the image, the client package and `PG_BIN`) |
| The restored database differs, or PostgreSQL refused the restore | Nothing was uploaded; the older copies are still there. The message names the step and PostgreSQL's error code |
| The dataset is not private | Make it private on Hugging Face. Then change the passphrase, because the files could be downloaded |
