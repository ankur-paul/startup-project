# Deploy

The whole app runs on one machine with `docker-compose.prod.yml`: Postgres with pgvector (`db`), the API (`api`),
the worker (`worker`) and Caddy (`web`). Caddy serves the built frontend, proxies `/api/*` (prefix stripped) and
`/files/*` to the API, and gets the HTTPS certificate. The browser sees one origin, so the session cookie is
first-party.

For the trial this is an AWS Lightsail instance in Mumbai (`ap-south-1`), 4 GB RAM, Ubuntu 24.04. Any Linux host
with Docker works the same way.

## Settings

Put these in `.env` next to `docker-compose.prod.yml` on the server (`chmod 600 .env`). Every other setting and its
default is in `app/config.py`.

| Variable | Value |
|---|---|
| `SITE_ADDRESS` | The public host name, e.g. `copilot.example.com`, or `13-234-5-6.sslip.io` built from the static IP when there's no domain. Caddy gets a certificate for it |
| `PUBLIC_ORIGIN` | `https://` + `SITE_ADDRESS`. The API rejects state-changing requests from any other origin |
| `ANTHROPIC_API_KEY` | The Anthropic key |
| `SESSION_SECRET` | `openssl rand -hex 32`. Changing it logs everyone out |
| `POSTGRES_PASSWORD` | `openssl rand -hex 24`. Read only when the database volume is first created |
| `ADMIN_TOKEN` | Optional, for `GET /api/admin/metrics` (`X-Admin-Token` header) |
| `CENTRE_NAME` | Optional, printed on exported Papers |

`COOKIE_SECURE` defaults to `true`; set it to `false` only for a plain-HTTP local run.

## First deploy

1. Lightsail: create the instance and attach a static IP. In its Networking tab, allow TCP 80 and 443 (22 is open
   already). Turn on automatic snapshots.
2. On the instance, install Docker: `curl -fsSL https://get.docker.com | sudo sh`, then
   `sudo usermod -aG docker ubuntu` and log in again.
3. Copy the code: `project/backend` and `project/frontend` side by side, e.g. from the repo root on your machine:
   `rsync -az --exclude node_modules --exclude .venv --exclude dist --exclude .env project/ ubuntu@<ip>:copilot/`.
4. Write `~/copilot/backend/.env` (above), then in `~/copilot/backend`:
   `docker compose -f docker-compose.prod.yml up -d --build`. The API runs `alembic upgrade head` on every start.
5. Create the Teacher (it prompts for the password):
   `docker compose -f docker-compose.prod.yml exec api python -m app.cli create-teacher --email <email> --name <name>`.
   Forgotten password: `... exec api python -m app.cli set-password --email <email>`.
6. Check it: create a separate smoke Teacher the same way, then from your machine
   `SMOKE_EMAIL=... SMOKE_PASSWORD=... scripts/smoke.sh https://<SITE_ADDRESS>/api`. It imports a fixture and builds
   a Paper in that Teacher's bank, never the real one.

## Updating

Copy the code again (step 3), then `docker compose -f docker-compose.prod.yml up -d --build`. Migrations run on
start. Run the smoke script afterwards.

Logs: `docker compose -f docker-compose.prod.yml logs -f api worker`. An unexpected error returns an `X-Request-ID`
header; search the API log for `request <id>`.

## Backups

- Lightsail automatic snapshots copy the whole disk daily (database and files), kept 7 days.
- A nightly database dump and file archive, kept 14 days, in `~/backups` (crontab -e):

  ```
  30 2 * * * cd ~/copilot/backend && docker compose -f docker-compose.prod.yml exec -T db pg_dump -U copilot -Fc copilot > ~/backups/db-$(date +\%F).dump && docker run --rm -v copilot_storage:/s:ro -v ~/backups:/b alpine tar czf /b/storage-$(date +\%F).tgz -C /s . && find ~/backups -mtime +14 -delete
  ```

  The volume name is `<compose project>_storage`; `docker volume ls` shows it. Copy `~/backups` off the machine
  now and then (e.g. `rsync` to your laptop): snapshots and dumps on the same machine don't survive losing it.
- Restore: `docker compose ... exec -T db pg_restore -U copilot -d copilot --clean < db-<date>.dump`, and untar the
  archive into the storage volume.
