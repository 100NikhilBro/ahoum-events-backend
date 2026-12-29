# Run the Ahoum API walkthrough

[Project setup](../../README.md#run-locally) · [Collection](Ahoum.postman_collection.json) · [Environment](Local.postman_environment.json)

## Live checks

Import [Ahoum Live](Live.postman_collection.json) and [Render](Render.postman_environment.json). Select **Ahoum Render** and run the read-only collection. For a manual account test, use [Swagger](https://ahoum-events-backend.onrender.com/docs) with your own email, verify the six-digit code and log in. Keep tokens private.

## Local checks

1. Start the Docker stack. Check [readiness](http://127.0.0.1:8000/health) and [Mailpit](http://127.0.0.1:8025).
2. Import both JSON files in Postman Desktop. Choose **Ahoum Local** and open **Run collection**.
3. Run all six folders in sequence, one iteration, zero delay. Leave variable persistence off. Each run creates new local addresses and a random password. No real inbox or API key is needed.

| Folder | Checks                                                                                      |
| ------ | ------------------------------------------------------------------------------------------- |
| 01     | Health and fresh credentials, dates and event identifier                                    |
| 02–03  | Both signup flows, Mailpit OTP lookup, verification, login, refresh and profile             |
| 04     | Creator CRUD, prohibited Seeker edit and combined search                                    |
| 05     | Booking, duplicate rejection, both Seeker lists, availability before and after cancellation |
| 06     | Event deletion and logout for each account                                                  |

Expect 31 passing assertions including **403** for unverified login and unauthorized edits, **429** for immediate OTP resend and **409** for duplicate enrollment. The past list is empty for a new account. Automated tests cover completed and ongoing events. A normal run takes less than the 60-second resend cooldown. If you pause, restart at folder 01. Frequent runs can hit the per-minute throttle.

## Docker runner

From the project root, run the following with the stack healthy. The command downloads Newman inside the web container and uses the internal Mailpit hostname.

```sh
docker compose exec -T web npx --yes newman@6 run docs/postman/Ahoum.postman_collection.json -e docs/postman/Local.postman_environment.json --env-var mailpit=http://mailpit:8025 --bail failure
```

Keep this walkthrough local. Do not export populated tokens. If interrupted after event creation, delete the test event with its creator token before starting another run.

## Response examples

A successful booking returns HTTP 201. IDs and timestamps below are illustrative.

```json
{
  "id": 17,
  "event": 8,
  "seeker": 4,
  "status": "enrolled",
  "created_at": "2026-12-01T09:00:00Z",
  "updated_at": "2026-12-01T09:00:00Z"
}
```

A second active booking for the same Seeker and event returns HTTP 409.

```json
{ "detail": "Already enrolled.", "code": "already_enrolled" }
```

A new Seeker's past bookings return HTTP 200.

```json
{ "count": 0, "next": null, "previous": null, "results": [] }
```
