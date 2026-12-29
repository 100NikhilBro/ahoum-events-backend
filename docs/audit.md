# Assignment audit

[README](../README.md) · [Design notes](reference.md) · [Postman](postman/README.md)

Reviewed against the supplied Ahoum Backend Task, pages 1–2. Page 3 contains no additional requirements. All eight core sections and the response conventions are covered locally. The public demo is deployed on Render.

| PDF requirement                       | Implementation and verification                                                                                                                                                                                                                                                                            |
| ------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1. Django 4+, DRF, JWT, default User  | [Dependencies](../requirements.txt) and [profile](../apps/accounts/models.py). Django 5.2 retains the built-in User. Signup accepts only email, password and Seeker or Facilitator role.                                                                                                                   |
| 1. Signup and email verification      | [Verification service](../apps/accounts/services/verification.py) creates an inactive account, emails six digits, stores a keyed digest, expires codes at five minutes and limits guesses to five. [Account tests](../tests/test_accounts.py) cover username rejection, expiry, reuse and real local SMTP. |
| 1 and 6. Login and token lifecycle    | [Token service](../apps/accounts/services/tokens.py) blocks unverified login. Email and password issue a 15-minute access JWT and a seven-day rotating refresh JWT. [Postman](postman/README.md) exercises the four specified auth paths plus resend, profile and logout.                                  |
| 2. Roles and ownership                | [Permission tests](../tests/test_permissions.py) and [event tests](../tests/test_events.py) check role changes, unauthorized actions, creator ownership and private lists.                                                                                                                                 |
| 3. Event                              | [Model](../apps/events/models.py) stores title, description, language, location, UTC start and end, optional positive capacity, creator FK and inherited [timestamps](../core/models.py).                                                                                                                  |
| 3. Enrollment                         | [Model](../apps/enrollments/models.py) stores event and Seeker FKs, enrolled or canceled status and timestamps. A conditional unique constraint allows only one active booking per pair.                                                                                                                   |
| 4. Discovery                          | [Discovery tests](../tests/test_discovery.py) verify location, language, starts_after, starts_before, q across title and description, pagination, combined filters and upcoming-first order.                                                                                                               |
| 4. Capacity and enrollment history    | [Booking tests](../tests/test_enrollments.py) cover concurrent writes and cancellation. [Dashboard tests](../tests/test_dashboards.py) check both personal lists, exact end times and rescheduling. Ongoing events remain in upcoming until they end.                                                      |
| 5. Facilitator CRUD and statistics    | [Event views](../apps/events/views.py) restrict creation to Facilitators and mutations to the creator. The private list counts active bookings and reports remaining seats, with null for unlimited capacity.                                                                                              |
| 7. PostgreSQL, migrations and indexes | PostgreSQL 17. [Accounts](../apps/accounts/migrations/), [events](../apps/events/migrations/), [enrollments](../apps/enrollments/migrations/) and [notifications](../apps/notifications/migrations/) include migrations. Event indexes cover start, language and location.                                 |
| 8. Documentation                      | [README](../README.md) covers environment variables, startup, tests, decisions and trade-offs. [Collection and environment](postman/README.md) cover every documented API operation. [Contract tests](../tests/test_postman.py) compare method and path coverage against OpenAPI.                          |
| Responses                             | [Infrastructure tests](../tests/test_infrastructure.py) verify count, next, previous and results plus the detail and code error contract.                                                                                                                                                                  |
| Bonus 1–2. Docker and scheduled mail  | [Compose](../compose.yaml) runs Django, PostgreSQL, Redis, Mailpit, Celery worker and Beat.                                                                                                                                                                                                                |
| Bonus 3–4. Timed notifications        | [Notification tests](../tests/test_notifications.py) cover follow-ups one hour after enrollment and reminders one hour before start, retries, cancellations and duplicate jobs. Late signups skip reminders whose cutoff has passed.                                                                       |
| Bonus 5. Public URL                   | [Base URL](https://ahoum-events-backend.onrender.com) · [Swagger](https://ahoum-events-backend.onrender.com/docs) · [Health](https://ahoum-events-backend.onrender.com/health). [GitHub deployment](https://github.com/100NikhilBro/ahoum-events-backend/actions/runs/52593933010) passed for `a754400`.   |

## Data relationships

```mermaid
erDiagram
    USER ||--o| USER_PROFILE : has
    USER_PROFILE ||--o| EMAIL_OTP : verifies
    USER ||--o{ EVENT : creates
    USER ||--o{ ENROLLMENT : books
    EVENT ||--o{ ENROLLMENT : receives
    ENROLLMENT ||--o{ DELIVERY : triggers
```

## Reproduce the audit

| Check           | Evidence                                                                                                                                                                 |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Local workflow  | 31 Postman assertions across both roles, including email verification through Mailpit.                                                                                   |
| Public contract | All 19 method and path pairs in the live OpenAPI schema match the local collection.                                                                                      |
| Live smoke test | [Read-only collection](postman/Live.postman_collection.json) checks health, Swagger, schema, two protected endpoints and the error contract.                             |
| Scheduled mail  | The deployed dispatch endpoint returned `{"ready":true}` with an authenticated no-send probe. A successful probe does not confirm scheduled execution or inbox delivery. |

Run the [local checks](../README.md#run-locally) and the [Postman walkthrough](postman/README.md). The [cross-role workflow](../tests/test_workflows.py) also tests seat contention, cancellation, rebooking, scheduled messages and token revocation. Automated mail tests use local infrastructure. Live checks cover HTTPS readiness, documentation, schema and anonymous access controls. Confirm QStash delivery history and Brevo inbox delivery separately.
