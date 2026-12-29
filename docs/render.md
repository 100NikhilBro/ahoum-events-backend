# Render demo deployment

Use the repository root, Docker, `./Dockerfile`, build context `.`, health path `/health`, Auto-Deploy off and empty command overrides. The last Docker stage runs migrations and starts one non-root Gunicorn process on Render's PORT. Compose explicitly builds the development stage for local work.

## Environment

| Name                   | Value                                                                                                                |
| ---------------------- | -------------------------------------------------------------------------------------------------------------------- |
| DJANGO_SETTINGS_MODULE | config.settings.production                                                                                           |
| ALLOWED_HOSTS          | Exact hostname without scheme. Render's RENDER_EXTERNAL_HOSTNAME is also accepted.                                   |
| SECRET_KEY             | Fresh random secret of at least 50 characters                                                                        |
| DATABASE_URL           | Direct Prisma Postgres URI including database, user and password. External connections require SSL.                  |
| REDIS_URL              | Optional encrypted rediss:// URI without query parameters. Remove the variable for single-process memory throttling. |
| EMAIL_PROVIDER         | brevo                                                                                                                |
| BREVO_API_KEY          | Brevo transactional HTTP key                                                                                         |
| DEFAULT_FROM_EMAIL     | Verified sender address                                                                                              |
| DEFAULT_FROM_NAME      | Ahoum Events                                                                                                         |
| CRON_SECRET            | Separate random URL-safe token of at least 32 characters                                                             |

Production fixes DEBUG to false. Never paste secret values into Git or commit populated environment files. Rotate previously shared credentials. The memory cache resets on restarts and is unsuitable for multiple processes. Only run behind a proxy that controls X-Forwarded-Proto.

## First release

Push to main, wait for the Checks test job to pass for that exact commit and confirm main has not advanced. Create the Render service manually. Confirm /health, /docs, real signup and verification. Creating the service starts the first deployment. Keep Auto-Deploy off.

Set RENDER_API_KEY and RENDER_SERVICE_ID as GitHub production environment secrets before enabling releases. Keep Render Auto-Deploy off. Each push to main triggers GitHub Actions. After the test job passes, the deployment job verifies that the tested commit is still the tip of main, deploys that commit and checks the live SHA. The read-only Postman collection then tests the public API. A failed live check marks the workflow failed without rolling back the release.

For a manual redeploy, open Actions → Checks → Run workflow, choose main and select the deploy checkbox. Leave it unchecked for a test-only run.

## Scheduled messages

For Upstash, use the Redis TLS connection string as REDIS_URL. The REST token and HTTPS Redis URL are unnecessary. Keep Docker Command and Pre-Deploy Command blank. No Celery processes run on Render.

Once the deployed health check passes, select QStash EU and copy its QStash token. From the local project root with Compose running, execute:

```sh
docker compose exec web python scripts/setup_qstash.py
```

Enter your own Render hostname without a scheme, the deployed CRON_SECRET and the EU QStash token at the prompts. The script checks authorization without sending email, then creates or updates the single schedule named `ahoum-notifications`. It sends an empty JSON object every five minutes and allows one retry. Check the destination URL and HTTP 200 delivery in QStash logs. Rerun after rotating the cron secret. Do not create a second schedule.

The free web service uses an external scheduler instead of a resident worker. After deployment, schedule HTTPS POST requests to /internal/notifications/dispatch every five minutes with an Authorization header containing Bearer followed by a space and the cron secret. No request body is necessary. Keep the secret out of URLs. Check that an unauthenticated POST returns 403. A successful response counts processed jobs, including failed attempts, not confirmed deliveries.

Each invocation attempts at most two reminders and two follow-ups, checking eligibility and retry times in PostgreSQL. Retries wait for the next scan after the backoff. Cold starts and polling can delay email. For higher volume use dedicated workers. Local Compose still uses Celery and Mailpit.

## Regression checks

Run `sh scripts/render-smoke` from Git Bash or Linux with Docker running. It builds the production image, uses temporary PostgreSQL, dummy mail settings and a dedicated Compose project named ahoumrenderqa, then removes its volumes. It never sends real mail.
