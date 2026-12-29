"""Run interactively in the development container after the Render health check passes."""

import json
import re
from getpass import getpass
from http.client import HTTPSConnection

PATH = "/internal/notifications/dispatch"
QSTASH = "qstash-eu-central-1.upstash.io"


def post(host, path, headers):
    connection = HTTPSConnection(host, timeout=90)
    try:
        connection.request("POST", path, body=b"{}", headers=headers)
        response = connection.getresponse()
        if response.status not in (200, 201):
            raise RuntimeError(f"{host} returned HTTP {response.status}")
        return json.loads(response.read())
    finally:
        connection.close()


def configure(host, secret, token):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.onrender\.com", host):
        raise ValueError("Enter your exact Render hostname without https:// or a path")
    if len(secret) < 32 or not token or token == secret:
        raise ValueError("Provide distinct Render cron and EU QStash credentials")
    auth = f"Bearer {secret}"
    if post(host, PATH, {"Authorization": auth, "X-Dispatch-Check": "1"}) != {
        "ready": True
    }:
        raise RuntimeError("Render scheduler check failed")
    return post(
        QSTASH,
        f"/v2/schedules/https://{host}{PATH}",
        {
            "Authorization": f"Bearer {token}",
            "Upstash-Forward-Authorization": auth,
            "Upstash-Method": "POST",
            "Upstash-Cron": "*/5 * * * *",
            "Upstash-Schedule-Id": "ahoum-notifications",
            "Upstash-Retries": "1",
            "Content-Type": "application/json",
        },
    )["scheduleId"]


if __name__ == "__main__":
    result = configure(
        input("Your deployed Render hostname: ").strip(),
        getpass("Render CRON_SECRET: ").strip(),
        getpass("EU QStash token: ").strip(),
    )
    print("Configured schedule", result)
