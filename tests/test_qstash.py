from unittest.mock import patch

import pytest

from scripts.setup_qstash import PATH, QSTASH, configure


def test_scheduler_probe_without_delivery(api_client, settings):
    settings.CRON_SECRET = "c" * 48
    headers = {"HTTP_X_DISPATCH_CHECK": "1"}
    assert api_client.post(PATH, **headers).status_code == 403
    headers["HTTP_AUTHORIZATION"] = "Bearer " + settings.CRON_SECRET
    assert api_client.post(PATH, **headers).json() == {"ready": True}


def test_schedule_request():
    with patch(
        "scripts.setup_qstash.post",
        side_effect=[{"ready": True}, {"scheduleId": "ahoum-notifications"}],
    ) as send:
        assert (
            configure("demo.onrender.com", "x" * 48, "eu-token")
            == "ahoum-notifications"
        )
    check, create = send.call_args_list
    assert check.args[2]["X-Dispatch-Check"] == "1"
    assert create.args[:2] == (QSTASH, "/v2/schedules/https://demo.onrender.com" + PATH)
    headers = create.args[2]
    assert headers["Upstash-Cron"] == "*/5 * * * *"
    assert headers["Upstash-Forward-Authorization"] == "Bearer " + "x" * 48
    assert headers["Authorization"] == "Bearer eu-token"
    assert "eu-token" not in str(check)


@pytest.mark.parametrize(
    "host,token",
    [
        ("demo.onrender.com/path", "token"),
        ("demo.onrender.com", ""),
        ("other.test", "token"),
    ],
)
def test_invalid_schedule(host, token):
    with pytest.raises(ValueError):
        configure(host, "s" * 48, token)


def test_failed_probe_blocks_schedule():
    with (
        patch("scripts.setup_qstash.post", return_value={}) as send,
        pytest.raises(RuntimeError),
    ):
        configure("demo.onrender.com", "x" * 48, "token")
    assert send.call_count == 1
