# Ahoum Events

A Django REST API for organizing events and booking seats. **Facilitators** manage their events and track availability. **Seekers** search, enroll, cancel and review their bookings.

[Run locally](#run-locally) · [Postman](#postman) · [Swagger UI](http://localhost:8000/docs) · [API reference](docs/reference.md) · [Assignment audit](docs/audit.md)

## System design

```mermaid
flowchart LR
    Client[Swagger UI or API client] -->|HTTP| API[Django REST API]
    API -->|Users, events and bookings| DB[(PostgreSQL)]
    API -->|Rate limits| Redis[(Redis)]
    API -->|Verification codes| Mail[Mailpit]
    Beat[Celery Beat] -->|Every 30 seconds| Redis
    Redis -->|Queued tasks| Worker[Celery worker]
    Worker -->|Check bookings and record delivery| DB
    Worker -->|Follow-ups and reminders| Mail
```

### Booking flow

1. **Verify** · Sign up with an email, password and role. Enter the six-digit code from Mailpit, then log in for a JWT.
2. **Publish** · A Facilitator creates an event with a future start time and optional capacity.
3. **Book** · A Seeker finds the event and enrolls. PostgreSQL locks the event while checking seats. Cancellation releases a seat.
4. **Track** · Each user sees their own dashboard. Celery schedules a follow-up one hour after enrollment and a reminder one hour before the event for eligible bookings.

## Tech stack

| Layer                    | Tools                                                                             |
| ------------------------ | --------------------------------------------------------------------------------- |
| API and authentication   | Python 3.13, Django 5.2, Django REST Framework, SimpleJWT                         |
| Data and background jobs | PostgreSQL 17, Redis 7, Celery, Celery Beat                                       |
| Local development        | Docker Compose, Mailpit, [VS Code Dev Container](.devcontainer/devcontainer.json) |
| Quality checks           | pytest, coverage, Ruff, ESLint, Prettier, Husky                                   |

## Run locally

For hosting, see the [Render deployment guide](docs/render.md).

Start Docker Desktop with Linux containers, or Docker Engine with Compose v2+. From the project root, run one command.

```sh
docker compose up -d --build --wait --wait-timeout 240
```

Compose runs migrations and waits for all six services. Ports `8000` and `8025` must be free. Local defaults work without an `.env` file. To override `DB_PASSWORD` or `SECRET_KEY`, copy [.env.example](.env.example) to `.env` before the first launch.

| Open                                         | What to do                                                            |
| -------------------------------------------- | --------------------------------------------------------------------- |
| [Health check](http://localhost:8000/health) | Confirm `{"status":"ok"}`.                                            |
| [Swagger UI](http://localhost:8000/docs)     | Try `POST /auth/signup` with role `Facilitator` or `Seeker`.          |
| [Mailpit](http://localhost:8025)             | Copy the code into `POST /auth/verify-email`. Local email stays here. |

In Swagger, call `POST /auth/login` and paste the returned `access` token into **Authorize**. Create an event as a Facilitator, then switch to a Seeker token to book it.

| Task                     | Command                                       |
| ------------------------ | --------------------------------------------- |
| Check services           | `docker compose ps`                           |
| Run all checks and tests | `docker compose exec -T web sh scripts/check` |
| Stop and keep data       | `docker compose down`                         |

## Postman

Import the [collection](docs/postman/Ahoum.postman_collection.json) and [environment](docs/postman/Local.postman_environment.json) in Postman Desktop. Select **Ahoum Local** and run all folders once in order, without delays. The collection reads verification codes from Mailpit, manages both JWTs and checks expected errors. It deletes its event and logs out both users. Two disposable accounts and their local emails remain. [Runner instructions and examples](docs/postman/README.md)

## Design decisions

Django's default User stores credentials. A profile adds role and unique email, while the server generates the internal username. Locking each event prevents overbooking but serializes writes for that event. Synchronous OTP delivery lets signup roll back on mail failure. Celery handles scheduled mail separately, with up to 30 seconds between scans. [Trade-offs and retry behavior](docs/reference.md#scheduled-email)
