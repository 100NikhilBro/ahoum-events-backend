# Ahoum Events

A Django REST API for publishing events and booking seats. **Facilitators** manage their events and track availability. **Seekers** discover events, enroll, cancel and review their bookings.

[Run locally](#run-locally) · [Tech stack](#tech-stack) · [Postman](#postman) · [Assignment audit](docs/audit.md) · [Deployment guide](docs/render.md)

| Public demo        | Link                                                                                                                                        |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------- |
| Base URL           | `https://ahoum-events-backend.onrender.com`                                                                                                 |
| Explore the API    | [Swagger UI](https://ahoum-events-backend.onrender.com/docs) · [OpenAPI JSON](https://ahoum-events-backend.onrender.com/schema?format=json) |
| Check availability | [Health](https://ahoum-events-backend.onrender.com/health)                                                                                  |

The first request may take longer while Render starts the service. Live signup sends real email. For a walkthrough without an external inbox, use the local Postman collection.

## System design

```mermaid
flowchart LR
    Client[Swagger or Postman] --> API[Django REST API]
    API --> DB[(PostgreSQL)]
    API -->|Rate limits| Cache[(Redis)]
    API -->|Local OTP| Inbox[Mailpit]
    subgraph Local
        Beat[Celery Beat] -->|Every 30 seconds| Broker[Redis queue]
        Broker --> Worker[Celery worker]
        Worker -->|Scheduled mail| Inbox
    end
    Worker -->|Bookings and delivery records| DB
    subgraph Production
        Q[Upstash QStash] -->|Authenticated POST every 5 minutes| Dispatch[Django dispatch endpoint]
        Dispatch -->|Scheduled mail| Brevo[Brevo]
    end
    Dispatch -->|Bookings and delivery records| DB
    API -->|Live OTP| Brevo
```

## Tech stack

| Layer                   | Local development                                               | Production demo                                                                                            |
| ----------------------- | --------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| Runtime                 | Python 3.13 in Docker Compose                                   | Python 3.13 in a non-root Docker container on Render                                                       |
| Web server              | Django development server                                       | Gunicorn                                                                                                   |
| API                     | Django 5.2, Django REST Framework                               | Django 5.2, Django REST Framework                                                                          |
| Authentication          | Django User, SimpleJWT, email OTP                               | Django User, SimpleJWT, email OTP                                                                          |
| Database                | PostgreSQL 17 via Django ORM and psycopg                        | Prisma Postgres via Django ORM and psycopg over TLS                                                        |
| Redis                   | Redis 7 for rate limits and Celery jobs                         | Upstash Redis over TLS for rate limits                                                                     |
| Scheduled mail          | Celery Beat and a Celery worker                                 | Upstash QStash calls Django over HTTPS                                                                     |
| Email delivery          | SMTP captured by Mailpit                                        | Brevo transactional email API                                                                              |
| API documentation       | drf-spectacular, Swagger UI, Postman                            | OpenAPI, Swagger UI, read-only Postman checks                                                              |
| Development and release | [VS Code Dev Container](.devcontainer/devcontainer.json), Husky | [GitHub Actions](https://github.com/100NikhilBro/ahoum-events-backend/actions/workflows/ci.yml) and Render |

## Booking flow

| Step                 | API behavior                                                                                                                                                                                                 |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1. Verify an account | `POST /auth/signup` accepts only `email`, `password` and `role` (`Seeker` or `Facilitator`). Submit the six-digit OTP to `POST /auth/verify-email`. Codes expire after five minutes or five failed attempts. |
| 2. Sign in           | Verification is required. `POST /auth/login` returns a 15-minute access JWT and a seven-day refresh JWT. `POST /auth/refresh` rotates the refresh token.                                                     |
| 3. Publish           | Facilitators create events with UTC start and end times and optional capacity. Only the creator can edit or delete an event. `GET /events/mine` shows active enrollments and available seats.                |
| 4. Discover          | `GET /events` lists upcoming events first. Filter by `location`, `language`, `starts_after`, `starts_before` and `q` for title or description.                                                               |
| 5. Book              | Seekers enroll once per event while seats remain. Cancellation releases a seat. Review bookings at `/enrollments/upcoming` and `/enrollments/past`.                                                          |
| 6. Notify            | Eligible active bookings receive a follow-up one hour after enrollment and a reminder one hour before the event starts.                                                                                      |

Paginated lists return `count`, `next`, `previous` and `results`. Errors return `detail` and `code`. See the [API reference](docs/reference.md) and [requirement-by-requirement audit](docs/audit.md).

## Run locally

Install Docker Desktop with Linux containers or Docker Engine with Compose v2. Keep ports `8000` and `8025` free.

```sh
git clone https://github.com/100NikhilBro/ahoum-events-backend.git
cd ahoum-events-backend
docker compose up -d --build --wait --wait-timeout 240
```

Compose applies migrations and starts six services. Local defaults work without an `.env` file. To override `DB_PASSWORD` or `SECRET_KEY`, copy [.env.example](.env.example) to `.env` before first launch. [Production environment variables](docs/render.md#environment) are configured separately.

1. Check [health](http://localhost:8000/health) for `{"status":"ok"}` and open [Swagger UI](http://localhost:8000/docs).
2. Sign up, copy the OTP from [Mailpit](http://localhost:8025), verify your email and log in.
3. Paste the access token into **Authorize**. Create an event as a Facilitator, then use a verified Seeker account to book it.

## Tests and deployment

| Task                                                                                                     | Command                                       |
| -------------------------------------------------------------------------------------------------------- | --------------------------------------------- |
| Check services                                                                                           | `docker compose ps`                           |
| Run Django checks, migration checks, OpenAPI validation, Ruff, ESLint, Prettier and pytest with coverage | `docker compose exec -T web sh scripts/check` |
| Test the production image with a temporary database from Bash                                            | `sh scripts/render-smoke`                     |
| Stop services and keep local data                                                                        | `docker compose down`                         |

GitHub Actions tests pushes and pull requests, including a 90% coverage threshold, the local Postman walkthrough and a production Docker smoke test. **Pushing to `main` automatically deploys the tested commit to Render after all checks pass.** The workflow verifies the live commit and runs the read-only production collection. Pull requests and other branches run tests only.

## Postman

Import a collection and its matching environment in Postman Desktop.

| Target     | Collection                                              | Environment                                                  | What it checks                                                                        |
| ---------- | ------------------------------------------------------- | ------------------------------------------------------------ | ------------------------------------------------------------------------------------- |
| Local      | [Ahoum](docs/postman/Ahoum.postman_collection.json)     | [Ahoum Local](docs/postman/Local.postman_environment.json)   | Both roles, Mailpit OTPs, JWTs, event CRUD, booking, cancellation and expected errors |
| Production | [Ahoum Live](docs/postman/Live.postman_collection.json) | [Ahoum Render](docs/postman/Render.postman_environment.json) | Read-only availability, schema and access checks                                      |

Run all local folders once in order without delays. The run deletes its event and leaves two disposable accounts and their local mail. [Newman commands and response examples](docs/postman/README.md)

## Design decisions and trade-offs

- **Identity.** Django’s built-in User stores credentials. A profile holds the role and unique email. The server generates the internal username.
- **Booking integrity.** A PostgreSQL row lock serializes seat checks per event. A conditional unique constraint prevents duplicate active enrollments. Migrations include indexes on start time, language and location.
- **Email timing.** Synchronous OTP delivery allows signup to roll back on failure. Scheduled mail can arrive after its target time because of polling, retries or cold starts. Each production scan attempts up to two reminders and two follow-ups. [Delivery and retry rules](docs/reference.md#scheduled-email)
