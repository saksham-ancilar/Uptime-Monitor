# Uptime Monitor

Self-hosted website uptime monitor. A URL is added in the React frontend, Celery workers check it on its own interval, and the status page shows current status, uptime, response-time history and every outage (start, end, duration). Slack is notified when a site goes down and when it recovers.

## Git rules (hard rules)

1. **Claude pushes on the user's behalf.** After a change is verified and committed, push the branch to `origin` with a plain `git push` (`-u` the first time) using the user's own credentials. Pushes are always made as the user; nothing pushed may identify Claude (see rule 2). Do not merge pull requests, delete remote branches or tags, or change repository settings unless the user asks.
2. **No Claude attribution — Claude is never a collaborator.** Commits and pull request text must not contain `Co-Authored-By: Claude …`, "Generated with Claude Code", or any other line naming Claude or Anthropic as author or collaborator. Commits carry only the user's configured git identity. Never change `git config user.name` / `user.email`.
3. **Conventional Commits.** `type(scope): imperative summary`, summary under ~72 characters, body explaining *why* when it is not obvious.
   - Types: `feat`, `fix`, `test`, `docs`, `chore`, `refactor`, `ci`
   - Scopes: `api`, `worker`, `frontend`, `compose`, `db`
4. **Small, atomic commits.** One logical change per commit, and only after it has been verified working.
5. **Feature branches.** Never commit or push directly to `main` after the initial commit. Branch from an up-to-date `main` (`feat/…`, `fix/…`, `docs/…`) and push the branch; the user merges through a pull request, or explicitly asks for a local merge.
6. **Never commit secrets.** `.env` stays untracked; `.env.example` holds placeholders only. Check `git status` and the staged diff before every commit, and stage files by name rather than `git add -A`.
7. **Never rewrite pushed history.** No force-push, and no amend, rebase or reset of commits that may already be on the remote.

## Running

Everything runs in Docker. Nothing is installed or run on the host.

```
docker compose up                    # whole application
docker compose up --build            # after changing code or dependencies
docker compose up --scale worker=3   # more check capacity
docker compose run --rm api pytest   # backend tests
docker compose down                  # stop (add -v to also delete the database)
```

- App: http://localhost:3000
- API docs: http://localhost:8000/docs

A plain `docker compose up` on a machine with only Docker must always bring up the complete working application: no manual migration, no required `.env`, no host tooling. Keep it that way when changing anything.

On this machine the `docker` CLI is not on the default PATH; it lives in `~/.docker/bin`.

## Architecture

| Service | Role |
|---|---|
| `db` | PostgreSQL 16, named volume |
| `redis` | Celery broker |
| `api` | FastAPI on :8000; runs `alembic upgrade head` before serving |
| `worker` | Celery worker: runs checks, Slack alerts, cleanup. Scalable |
| `beat` | Celery beat scheduler. Exactly one instance |
| `frontend` | React (Vite) build served by nginx on :3000, proxies `/api` to `api` |

`api`, `worker` and `beat` share the `backend/` image; only the command differs.

Check flow: `beat` runs `dispatch_due_checks` every 5s → it atomically claims due monitors in Postgres and enqueues one `check_monitor(id)` each → a worker does the HTTP request and, in one transaction, writes the check, updates the monitor and opens/closes an outage → on a status change it enqueues `send_slack_alert`.

## Layout

- `backend/app/` — `config.py`, `db.py`, `models.py`, `schemas.py`, `main.py`, `routers/`, `stats.py`, `celery_app.py`, `tasks.py`, `checker.py`, `transitions.py`, `slack.py`
- `backend/alembic/` — migrations. Schema changes always go through a new Alembic revision.
- `backend/tests/` — pytest
- `frontend/src/` — React + TypeScript; `api.ts` is the only place that talks to the backend

## Conventions

- Timestamps are `timestamptz` in UTC in the database and API; the frontend converts to local time.
- A site is **down** on a timeout, connection/DNS error, or HTTP status ≥ 400, confirmed after `FAILURE_THRESHOLD` consecutive failures. The outage start is the first failed check of the streak.
- All configuration comes from environment variables with defaults set in `docker-compose.yml`.
