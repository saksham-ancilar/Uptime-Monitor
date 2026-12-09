# Uptime Monitor

A self-hosted website uptime monitor. Add a URL in the browser and background workers check it on a schedule, record its response time, track every outage with its start, end and duration, and tell Slack when the site goes down and when it recovers.

## Run it

The only requirement is Docker.

```
docker compose up
```

- **App:** http://localhost:3000
- **API docs:** http://localhost:8000/docs

The first run builds the images, which takes a few minutes. No `.env` file, database setup or other command is needed. Stop with `Ctrl+C`, or `docker compose down` (add `-v` to also delete the stored history).

## What it does

- **Add a website** with a URL, an optional name and a check interval (30 seconds, 1 minute or 5 minutes). It is checked immediately and then on its interval.
- **Status page** lists every website with its current status, latest response time, 24-hour uptime and its last 30 checks.
- **Website page** shows uptime over 24 hours, 7 days and 30 days, a response-time chart (1 hour to 30 days), every outage with start time, end time, duration and cause, and the latest individual checks.
- **Slack alerts** when a website goes down and when it recovers, including how long it was down.
- **Pause, resume, check now and delete** for each website.

### When is a website "down"?

A check fails when the site does not answer within 10 seconds, cannot be reached (DNS, connection or TLS error), or answers with an HTTP status of 400 or higher. Redirects are followed.

A website is marked down after **two failed checks in a row**, so a single network blip does not open an outage or send an alert. After a first failure the site is re-checked 10 seconds later. The outage is dated from the first failed check, and ends at the first successful one.

## Slack alerts

1. Create an Incoming Webhook for your workspace: https://api.slack.com/messaging/webhooks
2. Copy `.env.example` to `.env` and set `SLACK_WEBHOOK_URL` to the webhook URL.
3. Restart: `docker compose up -d`

Without a webhook the alerts are written to the worker's log instead (`docker compose logs worker`). An alert that Slack does not accept is retried every minute for up to 24 hours.

## Configuration

All settings are optional and go in `.env` (see `.env.example`).

| Variable | Default | Meaning |
|---|---|---|
| `SLACK_WEBHOOK_URL` | empty | Slack Incoming Webhook for alerts |
| `CHECK_TIMEOUT_SECONDS` | `10` | How long to wait for a site |
| `FAILURE_THRESHOLD` | `2` | Failed checks in a row before a site is down |
| `RETRY_INTERVAL_SECONDS` | `10` | Delay before re-checking after a first failure |
| `CHECK_RETENTION_DAYS` | `30` | Days of check history to keep |
| `WORKER_CONCURRENCY` | `8` | Checks one worker runs at the same time |
| `FRONTEND_PORT` / `API_PORT` | `3000` / `8000` | Ports on your machine |

## Architecture

```
 browser ──▶ frontend (nginx + React) ──/api──▶ api (FastAPI) ──▶ db (PostgreSQL)
                                                   │                  ▲
                                                   ▼                  │
              beat (Celery scheduler) ──▶ redis (queue) ──▶ worker (Celery) ──▶ websites, Slack
```

| Service | Role |
|---|---|
| `frontend` | React app built with Vite, served by nginx, which also proxies `/api` to the API |
| `api` | FastAPI REST API; applies database migrations on start |
| `worker` | Celery worker: runs the checks, records outages, sends Slack alerts |
| `beat` | Celery beat: every 5 seconds queues a check for each website that is due |
| `redis` | Celery message broker |
| `db` | PostgreSQL 16 with a named volume, so history survives restarts |

Every 5 seconds `beat` runs a dispatcher that claims all due websites with a single atomic `UPDATE … RETURNING` and queues one check per website. Any worker picks a check up, makes the HTTP request, and in one transaction stores the result, updates the website's status and opens or closes an outage. A status change queues a Slack alert.

### Scaling

Checks are independent queue messages, so adding workers adds capacity:

```
docker compose up --scale worker=4
```

Keep `beat` at one instance. Because websites are claimed atomically in the database, a website is never checked twice for the same interval however many workers run.

## Development

```
docker compose up --build            # rebuild after changing code or dependencies
docker compose run --rm api pytest   # backend tests (use a separate test database)
docker compose logs -f worker        # watch checks and alerts
```

Project layout:

```
backend/app/        FastAPI app, Celery tasks, models
backend/alembic/    database migrations
backend/tests/      pytest suite
frontend/src/       React + TypeScript app
docker-compose.yml  all six services
```

### API

| Method | Path | |
|---|---|---|
| `GET` | `/api/monitors` | All websites with status, uptime and recent checks |
| `POST` | `/api/monitors` | Add a website: `{url, name?, interval_seconds}` |
| `GET` | `/api/monitors/{id}` | One website |
| `PATCH` | `/api/monitors/{id}` | Rename, change interval, pause or resume |
| `DELETE` | `/api/monitors/{id}` | Remove a website and its history |
| `POST` | `/api/monitors/{id}/check-now` | Run a check immediately |
| `GET` | `/api/monitors/{id}/response-times?hours=24` | Response times, averaged into time buckets |
| `GET` | `/api/monitors/{id}/outages` | Outages, newest first |
| `GET` | `/api/monitors/{id}/checks?limit=50` | Latest individual checks |
| `GET` | `/api/health` | Database and Redis reachability |

## Security note

The worker requests whatever URL is entered, including addresses on your local network, and the app has no login. It is meant to run on your own machine or a trusted network. Put it behind authentication and restrict the addresses it may check before exposing it to the internet.
