# School Automation System

Multi-tenant school operations for staff, with parent communication on WhatsApp.

Staff use a web application to manage students, notices, attendance, exams, fees, results, and admissions. Parents receive school messages on WhatsApp and can send an admission inquiry to the school’s WhatsApp number.

This repository follows `docs/architecture.md`. Milestone 1 is project setup only: API and web skeletons, database migrations for the tenant root, background workers, local Docker Compose, lint, tests, and CI.

## Prerequisites

- Docker Desktop with Compose
- Git

Optional host tooling, only if you run processes outside Compose:

- Python 3.12
- Node.js 22

## Run locally with Docker Compose

From the repository root:

```powershell
Copy-Item .env.example .env
docker compose -f infra/compose/docker-compose.yml --env-file .env up --build -d
```

On macOS or Linux, copy the env file with `cp .env.example .env`.

Compose starts PostgreSQL, Redis, the API, the Celery worker, Celery Beat, and the web app. The API container runs `alembic upgrade head` before Uvicorn starts.

Published host ports:

| Service | Host port | Why it is published |
| --- | --- | --- |
| Web | 3000 | Open the staff UI |
| API | 8000 | Call health checks and the API directly |
| PostgreSQL | 5433 | Host-side Alembic, pytest, and a GUI client. Native PostgreSQL often already uses 5432. Production must not publish this port. |
| Redis | 6379 | Host-side API or worker during local development. Production must not publish this port. |

Check that the stack is ready:

```powershell
curl http://127.0.0.1:8000/health/live
curl http://127.0.0.1:8000/health/ready
curl http://127.0.0.1:3000/api/health/live
```

Then open:

- Staff login placeholder: http://127.0.0.1:3000/login
- API liveness: http://127.0.0.1:8000/health/live
- API readiness: http://127.0.0.1:8000/health/ready

`/health/ready` returns `{"status":"ok","postgres":true,"redis":true}` when PostgreSQL and Redis are reachable.

Stop the stack:

```powershell
docker compose -f infra/compose/docker-compose.yml --env-file .env down
```

## Configuration

Copy `.env.example` to `.env`. Do not commit `.env`.

| Variable | Purpose |
| --- | --- |
| `ENVIRONMENT` | Runtime name. Local default is `local`. |
| `LOG_LEVEL` | Log verbosity. Local default is `DEBUG`. |
| `POSTGRES_USER` | Compose PostgreSQL user. |
| `POSTGRES_PASSWORD` | Compose PostgreSQL password. |
| `POSTGRES_DB` | Compose PostgreSQL database name. |
| `DATABASE_URL` | SQLAlchemy URL. Host processes use `localhost:5433`. Compose overrides this to the `postgres` service. |
| `REDIS_URL` | Redis URL. Host processes use `localhost:6379`. Compose overrides this to the `redis` service. |
| `CELERY_BROKER_URL` | Celery broker URL. Same Redis instance as `REDIS_URL` in milestone 1. |
| `API_INTERNAL_URL` | Next.js rewrite target for `/api/*`. Host `next dev` uses `http://localhost:8000`. The web image is built with `http://api:8000`. |

## Optional host processes

Start PostgreSQL and Redis with Compose first, then run the API, worker, Beat, or web app on the host.

API, from `apps/api`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
$env:DATABASE_URL="postgresql+psycopg://school:school@localhost:5433/schoolsystem"
$env:REDIS_URL="redis://localhost:6379/0"
$env:CELERY_BROKER_URL="redis://localhost:6379/0"
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Worker and Beat, from `apps/api` with the same environment variables:

```powershell
celery -A app.worker.celery_app worker --loglevel=INFO
celery -A app.worker.celery_app beat --loglevel=INFO
```

Web, from `apps/web`:

```powershell
npm ci
npm run dev
```

## First school and admin

The API does not create a default admin on startup. Against an empty database, from `apps/api`:

```powershell
python -m app.cli bootstrap --school-name "Example School" --slug example --timezone Asia/Karachi --admin-email admin@example.test --admin-password "change-me-now" --admin-name "School Admin"
```

A second run fails if a school already exists. Use a local password only. Do not commit real credentials.

## Application database role for audit logs

Milestone 3 creates `users`, `refresh_tokens`, and `audit_logs`. The application role `school_app` may `INSERT` and `SELECT` on `audit_logs` and may not `UPDATE` or `DELETE` those rows. Alembic keeps using a separate migration role. Local Compose still connects as the bootstrap superuser until production roles land in milestone 10. The grant statements live in `infra/scripts/grant_audit_app_role.sql`.

## Lint and tests

API, from `apps/api`:

```powershell
ruff check app tests
pytest
```

Web, from `apps/web`:

```powershell
npm run lint
npm run typecheck
```
