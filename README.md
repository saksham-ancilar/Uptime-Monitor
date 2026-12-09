# Uptime Monitor

Self-hosted website uptime monitor: add a URL, and background workers check it on a schedule, record response times, track outages and alert Slack when a site goes down or recovers.

## Run

Requires only Docker.

```
docker compose up
```

- App: http://localhost:3000
- API docs: http://localhost:8000/docs

## Stack

React + Vite · FastAPI · Celery + Redis · PostgreSQL · Docker Compose

Work in progress — full documentation follows once the build is complete.
