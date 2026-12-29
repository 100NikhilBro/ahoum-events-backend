# API and design notes

[Back to the README](../README.md) · [OpenAPI schema](http://localhost:8000/schema?format=json)

## Quality checks

Run `docker compose exec web sh scripts/check` for dependency consistency, Django checks, migrations, OpenAPI validation, formatting, linting and the PostgreSQL-backed test suite. The deployment check uses temporary credentials and a placeholder domain. HSTS is enabled for five minutes in production settings. Review subdomain coverage and preload eligibility on the final host before changing either setting. The gate reports W005 and W021 and fails on other deployment warnings or errors.

For an isolated rebuild, use a new Compose project with the QA override. This stack publishes no ports and uses the image contents instead of workspace mounts. Run from the repository root.

```sh
docker build --no-cache --target development -t ahoum-qa10:local .
docker compose -p ahoumqa10 -f compose.yaml -f compose.qa.yaml up -d --no-build --wait --wait-timeout 240
docker compose -p ahoumqa10 -f compose.yaml -f compose.qa.yaml exec -T web sh scripts/check
docker compose -p ahoumqa10 -f compose.yaml -f compose.qa.yaml down -v
```

The last command removes only that disposable project's containers and volumes. Keep its project name separate from development.

## Scheduled email

Docker Compose starts one Celery Beat scheduler and a worker with two processes. Beat queues a scan every 30 seconds through Redis. The scheduler health check expects a recent completed scan. Run `docker compose logs -f worker beat` to inspect processing and `docker compose restart worker beat` after editing task code.

- A follow-up is due one hour after each active enrollment, even if the event has since ended.
- Reminders are due one hour before the current start time. Bookings made after that cutoff skip the reminder. A delayed scan may catch up until the event starts.
- Workers recheck cancellation, account eligibility and current event times. Rescheduling to a new start permits a new reminder. Canceled and deleted bookings are ignored.
- SMTP failures retry after 1, 2 and 4 minutes, subject to the same eligibility checks. Inspect unsent Delivery records with four attempts for exhausted retries.

PostgreSQL locks and unique delivery records suppress repeat jobs. A crash after SMTP acceptance but before database commit can still cause a duplicate. The worker holds an event lock during the SMTP call, which can briefly delay edits and bookings. OTP delivery remains synchronous for signup rollback. Local scheduled mail goes to Mailpit. Tests use an isolated in-memory Celery broker and eager execution.

## Personal dashboards

Send a Bearer access token with these GET requests. All three routes use standard pagination and scope results to the signed-in user.

| Path                    | Role        | Results                                       |
| ----------------------- | ----------- | --------------------------------------------- |
| `/enrollments/upcoming` | Seeker      | Ongoing and future events in start-time order |
| `/enrollments/past`     | Seeker      | Ended events, most recent end first           |
| `/events/mine`          | Facilitator | All events you created, in discovery order    |

Seeker results include the current nested event and an `event_state` of `upcoming`, `ongoing` or `ended`. At the exact start an event becomes ongoing. At the exact end it moves to past. Both lists exclude canceled enrollments.

Facilitator results include `total_enrollments` counting only active bookings and `available_seats`. A full event has 0 available seats. Unlimited capacity returns null. These responses do not include attendee identities.

## Enrollment

Verified Seekers can send either request with a Bearer access token and no body. The URL identifies the event and the token identifies the Seeker.

| Request                               | Success                          |
| ------------------------------------- | -------------------------------- |
| `POST /events/{id}/enroll`            | 201 with the new enrollment      |
| `POST /events/{id}/cancel-enrollment` | 200 with the canceled enrollment |

Booking and cancellation remain open until the event ends. A missing event or missing active booking on cancellation returns 404. Duplicate enrollment, a full event and an ended event return 409. Cancellation frees a seat immediately after commit. Rebooking creates a new row, preserving canceled records until the event or user is deleted.

PostgreSQL enforces one active enrollment per Seeker and event. Booking, cancellation and event edits lock the same event row before checking availability. PUT and PATCH reject capacity below the active count with HTTP 400 and `capacity_below_enrollments`. Use the enrollment services for writes because the cross-row capacity check depends on that transaction.

## Events

### Discovery

Both verified roles can browse `GET /events`. Combine filters to narrow results, for example `/events?location=Delhi&language=Hindi&q=yoga&page_size=10`.

| Parameter                       | Behavior                                                                                                                                                                                  |
| ------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `location`, `language`          | Case-insensitive exact matches                                                                                                                                                            |
| `q`                             | Case-insensitive literal substring in title or description, up to 200 characters                                                                                                          |
| `starts_after`, `starts_before` | Exclusive ISO 8601 bounds on the start time. Encode a positive offset's plus sign as `%2B`.                                                                                               |
| `ordering`                      | Default `upcoming` shows nearest upcoming events, then ongoing events, then most recently ended events. Use `starts_at` or `-starts_at` for chronological or reverse chronological order. |
| `page`, `page_size`             | Pages start at 1. Default size 20, maximum 100.                                                                                                                                           |

Equal start times within a group use the event ID as a final tie-breaker. Unknown or repeated parameters, blank search filters and empty or reversed time ranges return HTTP 400. A valid search with no matches returns an empty first page.

### Managing events

Verified Facilitators create events with `POST /events`. Both verified roles can read `GET /events/{id}`. Only the original Facilitator may use `PUT`, `PATCH` or `DELETE` on that path. The server sets the creator, ID and timestamps. Omit those fields from writes.

Send title, description, language, location, starts_at and ends_at. Use ISO 8601 timestamps with an offset or Z. Times without an offset are interpreted as UTC. New or rescheduled starts must be in the future. The end must be later than the start.

Capacity is optional. Use a positive integer up to 2147483647 or null for unlimited seats. Omitting capacity on a full replacement resets it to unlimited. Partial updates preserve omitted fields. Updates lock the event row before validation to keep concurrent edits consistent.

## Authorization

Use `GET /auth/me` with an access token to read your own email and role. It accepts no profile changes. Anonymous requests receive 401. Authenticated callers without a verified profile and recognized role receive 403.

Use `IsVerifiedUser`, `IsSeeker` or `IsFacilitator` on protected business views. The permissions read the current profile, ignoring role claims and staff flags. For creator-only operations use `IsEventOwner` and call DRF object checks on the stored event. Private lists must use `IsEventOwner.owned_queryset(request, queryset)` because list responses skip per-object checks. Assign ownership from the authenticated user on creation.

## Authentication

The six authentication actions below accept JSON via POST. Use the [local inbox](http://localhost:8025) for verification.

1. Send `email`, `password` and `role` (`Seeker` or `Facilitator`) to `/auth/signup`. The server generates a username. Extra fields are rejected.
2. Send `email` and the six-digit `otp` string to `/auth/verify-email`. Codes expire after five minutes and allow five guesses. Send `email` to `/auth/resend-otp` after 60 seconds for a replacement.
3. Send `email` and `password` to `/auth/login`. Use the 15-minute access token in the Authorization header as `Bearer <access>`.
4. Send `refresh` to `/auth/refresh` and replace both tokens. Refresh tokens last seven days and are single-use.
5. Send `refresh` to `/auth/logout` with the matching account's access token. This revokes the refresh token. Discard both tokens locally since issued access tokens remain valid until expiry.

The profile's normalized unique email is the login identifier. Django's default user holds the password and an internal UUID username. OTP delivery currently runs synchronously so an SMTP failure rolls back registration or replacement. Mailpit captures local mail only.

## Local development

Install Docker with Compose. Optionally copy `.env.example` to `.env` before first launch. The defaults are for local development only.

```sh
docker compose up -d --build --wait
docker compose exec web npm run prepare
docker compose exec web sh scripts/check
```

Alternatively use **Dev Containers: Reopen in Container** and run `sh scripts/check` in its terminal. Git hooks require the web service running when committing from the host. Use conventional messages such as `feat: add event search`.

- [Readiness](http://localhost:8000/health) checks PostgreSQL and Redis.
- [Mailpit](http://localhost:8025) captures local SMTP messages.

Use `docker compose down` to stop. Named volumes retain database and Node dependencies. After package lock changes run `docker compose exec web npm ci`. Rebuild for Python dependency changes. Django migrations run on web startup. Tests use a separate PostgreSQL test database.

## API conventions

Visit [Swagger UI](http://localhost:8000/docs) or download the [schema](http://localhost:8000/schema?format=json).
Use paths without trailing slashes. Version 1 is the default. Send `Accept: application/json; version=1` to select it explicitly.

API views require Bearer JWT authentication by default. Readiness and documentation are public. Rate limits are 60 requests per minute per anonymous IP and 300 per authenticated user. Readiness bypasses throttling. Development uses Redis for counters and tests use isolated memory.

Pages contain `count`, `next`, `previous` and `results`. Use `page` and `page_size` (default 20, maximum 100). Errors contain `detail` and `code`. Validation returns the first field error.

Local Django management commands use development settings. Pytest selects testing settings. Render uses [production settings](render.md) with explicit hosts and credentials. See the [live API](https://ahoum-events-backend.onrender.com/docs).
