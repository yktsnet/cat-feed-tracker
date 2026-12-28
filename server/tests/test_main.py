import os
import pytest
from datetime import datetime, timezone
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch

# Environment variables for the tests
os.environ["DEVICE_TOKEN"] = "test-token"
os.environ["LINE_CHANNEL_SECRET"] = "test-secret"
os.environ["LINE_CHANNEL_ACCESS_TOKEN"] = "test-access-token"
os.environ["DB_NAME"] = "test-db"
os.environ["TIMEZONE"] = "Asia/Tokyo"
os.environ["NOTIFY_SLOTS"] = "11:00,16:00,21:00"

from app.main import app

client = TestClient(app)

# Guarantee: GET /healthz returns 200 with {"status": "ok"}.
def test_healthz():
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

# Guarantee: POST /api/events returns 401 with {"detail": "unauthorized"} if the Authorization header is present but is not a Bearer token that matches DEVICE_TOKEN.
@patch("app.api.events.get_conn")
def test_events_unauthorized(mock_get_conn):
    response = client.post(
        "/api/events",
        headers={"Authorization": "Bearer invalid-token"},
        json={"note": "test"},
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "unauthorized"}

# Guarantee: POST /api/events returns 403 with {"detail": "device not registered"} if the device is not registered, even when the token is correct.
@patch("app.api.events.get_conn")
def test_events_device_not_registered(mock_get_conn):
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_get_conn.return_value = mock_conn

    # When no device is registered
    mock_cur.fetchone.return_value = None

    response = client.post(
        "/api/events",
        headers={"Authorization": "Bearer test-token"},
        json={"note": "test"},
    )
    assert response.status_code == 403
    assert response.json() == {"detail": "device not registered"}

# Guarantee: POST /api/events returns 200 with {"status": "duplicate", "ignored": true} if there is an event from the same device within the last 30 seconds.
@patch("app.api.events.get_conn")
def test_events_duplicate(mock_get_conn):
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_get_conn.return_value = mock_conn

    # The 1st fetchone gives device ID=1, the 2nd detects an existing duplicate event
    mock_cur.fetchone.side_effect = [(1,), (999,)]

    response = client.post(
        "/api/events",
        headers={"Authorization": "Bearer test-token"},
        json={"note": "test"},
    )
    assert response.status_code == 200
    assert response.json() == {"status": "duplicate", "ignored": True}

# Guarantee: POST /api/events returns 201 with a body containing status: "ok", event_id, and received_at when it accepts an event.
@patch("app.api.events.get_conn")
def test_events_success(mock_get_conn):
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_get_conn.return_value = mock_conn

    # The 1st fetchone gives device ID=1, the 2nd no duplicate (None), the 3rd the RETURNING(id, received_at) of the INSERT
    now = datetime.now(timezone.utc)
    mock_cur.fetchone.side_effect = [(1,), None, (10, now)]

    response = client.post(
        "/api/events",
        headers={"Authorization": "Bearer test-token"},
        json={"note": "test"},
    )
    assert response.status_code == 201
    res_json = response.json()
    assert res_json["status"] == "ok"
    assert res_json["event_id"] == 10
    assert "received_at" in res_json

# Guarantee: build_today_message() returns a body containing "今日の記録" if there are events for the current day.
# Guarantee: build_today_message() lists the time of each event as HH:MM.
# Guarantee: build_today_message() appends the time since the previous event to every time after the first, as +N分 under 60 minutes, +N時間 for whole hours, and +N時間M分 otherwise.
# Guarantee: build_today_message() includes "本日計N回" at the end.
@patch("app.line.notify.get_conn")
def test_build_today_message(mock_get_conn):
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_get_conn.return_value = mock_conn

    # Events at 10:00 and 11:30 JST
    dt1 = datetime(2026, 6, 15, 1, 0, tzinfo=timezone.utc)
    dt2 = datetime(2026, 6, 15, 2, 30, tzinfo=timezone.utc)
    mock_cur.fetchall.return_value = [(dt1,), (dt2,)]

    from app.line.notify import build_today_message
    message = build_today_message()
    
    assert message is not None
    assert "今日の記録" in message
    assert "10:00" in message
    assert "11:30  +1時間30分" in message
    assert "本日計2回" in message

# Guarantee: build_scheduled_message(slot_idx) includes "給餌まとめ（〜HH:MM）" in the heading, with the end time of that time slot.
# Guarantee: build_scheduled_message(slot_idx) lists the times, as HH:MM, of the current day's events up to the end of that time slot.
# Guarantee: build_scheduled_message(slot_idx) includes "本日計N回" at the end.
@patch("app.line.notify.get_conn")
def test_build_scheduled_message_morning(mock_get_conn):
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_get_conn.return_value = mock_conn

    # An event at 10:00 JST
    dt1 = datetime(2026, 6, 15, 1, 0, tzinfo=timezone.utc)
    mock_cur.fetchall.return_value = [(dt1,)]

    from app.line.notify import build_scheduled_message
    message = build_scheduled_message(0)

    assert message is not None
    assert "給餌まとめ（〜11:00）" in message
    assert "10:00" in message
    assert "本日計1回" in message

# Guarantee: build_scheduled_message(slot_idx) includes "給餌まとめ（〜HH:MM）" in the heading, with the end time of that time slot.
# Guarantee: build_scheduled_message(slot_idx) lists the times, as HH:MM, of the current day's events up to the end of that time slot.
# Guarantee: build_scheduled_message(slot_idx) appends the time since the previous event to every time after the first, as +N分 under 60 minutes, +N時間 for whole hours, and +N時間M分 otherwise.
# Guarantee: build_scheduled_message(slot_idx) inserts the divider line "─────────" between two consecutive events when the end hour of an earlier time slot is later than the first event's hour and no later than the second event's hour.
@patch("app.line.notify.get_conn")
def test_build_scheduled_message_afternoon(mock_get_conn):
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_get_conn.return_value = mock_conn

    # Events at 10:00 and 12:00 JST (across 11:00)
    dt1 = datetime(2026, 6, 15, 1, 0, tzinfo=timezone.utc)
    dt2 = datetime(2026, 6, 15, 3, 0, tzinfo=timezone.utc)
    mock_cur.fetchall.return_value = [(dt1,), (dt2,)]

    from app.line.notify import build_scheduled_message
    message = build_scheduled_message(1)

    assert message is not None
    assert "給餌まとめ（〜16:00）" in message
    assert "10:00" in message
    assert "─────────" in message
    assert "12:00  +2時間" in message

# Guarantee: POST /api/webhook/line returns 400 with {"detail": "invalid signature"} if verification of X-Line-Signature fails.
@patch("app.api.webhook.parser")
def test_line_webhook_invalid_signature(mock_parser):
    from linebot.v3.exceptions import InvalidSignatureError
    mock_parser.parse.side_effect = InvalidSignatureError()

    response = client.post(
        "/api/webhook/line",
        headers={"X-Line-Signature": "invalid-sig"},
        content="test-body",
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "invalid signature"}

# Guarantee: POST /api/webhook/line returns 200 with {"status": "ok"} even if parsing a UTF-8 body fails for a reason other than signature verification.
@patch("app.api.webhook.parser")
def test_line_webhook_parse_error_returns_ok(mock_parser):
    # Parse failures other than signature verification (such as a verification request with an empty body) swallow the exception and return 200
    mock_parser.parse.side_effect = Exception("boom")

    response = client.post(
        "/api/webhook/line",
        headers={"X-Line-Signature": "some-sig"},
        content="",
    )
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

# Guarantee: POST /api/webhook/line returns 200 with {"status": "ok"} when it receives a text message correctly signed with LINE_CHANNEL_SECRET.
# Guarantee: POST /api/webhook/line passes the sender, reply token, and text of a correctly signed text message to handle_message once.
def test_line_webhook_valid_signature_dispatches_to_handle_message():
    # Normal case: go through the real parser with a real signature (HMAC-SHA256) and verify that handle_message is reached
    import base64
    import hashlib
    import hmac
    import json

    body = json.dumps({
        "destination": "Udestination",
        "events": [{
            "type": "message",
            "mode": "active",
            "timestamp": 1750000000000,
            "webhookEventId": "01TESTEVENTID",
            "deliveryContext": {"isRedelivery": False},
            "source": {"type": "user", "userId": "U-test-user"},
            "replyToken": "reply-token-1",
            "message": {"type": "text", "id": "100001", "quoteToken": "q", "text": "ごはん"},
        }],
    })
    signature = base64.b64encode(
        hmac.new(b"test-secret", body.encode("utf-8"), hashlib.sha256).digest()
    ).decode()

    with patch("app.api.webhook.handle_message") as mock_handle:
        response = client.post(
            "/api/webhook/line",
            headers={"X-Line-Signature": signature},
            content=body,
        )

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    mock_handle.assert_called_once_with(
        user_id="U-test-user", reply_token="reply-token-1", text="ごはん"
    )

def test_events_missing_authorization_header():
    response = client.post(
        "/api/events",
        json={"note": "test"},
    )
    assert response.status_code == 422

# Guarantee: build_today_message() returns None if there are no events for the current day.
@patch("app.line.notify.get_conn")
def test_build_today_message_no_events_returns_none(mock_get_conn):
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_get_conn.return_value = mock_conn

    mock_cur.fetchall.return_value = []

    from app.line.notify import build_today_message
    assert build_today_message() is None

# Guarantee: build_scheduled_message(slot_idx) returns None if there are no events on the current day before the end of that time slot.
@patch("app.line.notify.get_conn")
def test_build_scheduled_message_no_events_returns_none(mock_get_conn):
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_get_conn.return_value = mock_conn

    mock_cur.fetchall.return_value = []

    from app.line.notify import build_scheduled_message
    assert build_scheduled_message(0) is None

# Guarantee: build_today_message() expresses times in the time zone of the TIMEZONE environment variable.
@patch("app.line.notify.get_conn")
def test_build_today_message_respects_timezone_env(mock_get_conn, monkeypatch):
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_get_conn.return_value = mock_conn

    # An event at 10:00 UTC. The display should change: 10:00 with the UTC setting, 19:00 with JST
    dt1 = datetime(2026, 6, 15, 10, 0, tzinfo=timezone.utc)
    mock_cur.fetchall.return_value = [(dt1,)]

    monkeypatch.setenv("TIMEZONE", "UTC")

    from app.line.notify import build_today_message
    message = build_today_message()

    assert message is not None
    assert "10:00" in message
    assert "19:00" not in message

# Guarantee: POST /api/events records an accepted event as one row in feed_events.
@patch("app.api.events.get_conn")
def test_events_success_inserts_feed_event(mock_get_conn):
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_get_conn.return_value = mock_conn

    now = datetime.now(timezone.utc)
    mock_cur.fetchone.side_effect = [(1,), None, (10, now)]

    response = client.post(
        "/api/events",
        headers={"Authorization": "Bearer test-token"},
        json={"note": "test"},
    )
    assert response.status_code == 201
    inserts = [
        c for c in mock_cur.execute.call_args_list
        if "INSERT INTO feed_events" in c.args[0]
    ]
    assert len(inserts) == 1

# Guarantee: Scheduled notifications are registered to be sent every day at each time in NOTIFY_SLOTS, in the TIMEZONE time zone.
def test_scheduler_registers_notify_slots_in_timezone():
    from zoneinfo import ZoneInfo
    from app.main import scheduler
    from app.line.notify import send_scheduled_notify

    with TestClient(app):
        jobs = [j for j in scheduler.get_jobs() if j.func is send_scheduled_notify]
        assert sorted(j.args[0] for j in jobs) == [0, 1, 2]
        for job in jobs:
            fields = {f.name: str(f) for f in job.trigger.fields}
            expected_hour = ["11", "16", "21"][job.args[0]]
            assert fields["hour"] == expected_hour
            assert fields["minute"] == "0"
            assert job.trigger.timezone == ZoneInfo("Asia/Tokyo")

# Guarantee: A scheduled notification sends a body containing "給餌まとめ（〜HH:MM）" and "この時間帯の記録はありません" if there are no events on the current day up to the end of that time slot.
@patch("app.line.notify._get_line_api")
@patch("app.line.notify.get_conn")
def test_send_scheduled_notify_empty_slot_message(mock_get_conn, mock_get_api):
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_get_conn.return_value = mock_conn
    mock_cur.fetchone.return_value = ("true",)
    mock_cur.fetchall.return_value = []

    from app.line.notify import send_scheduled_notify
    send_scheduled_notify(0)

    api = mock_get_api.return_value
    api.broadcast.assert_called_once()
    body = api.broadcast.call_args.args[0].messages[0].text
    assert "給餌まとめ（〜11:00）" in body
    assert "この時間帯の記録はありません" in body

# Guarantee: Scheduled notifications are not sent when notify_enabled is false.
@patch("app.line.notify._get_line_api")
@patch("app.line.notify.get_conn")
def test_send_scheduled_notify_disabled_sends_nothing(mock_get_conn, mock_get_api):
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_get_conn.return_value = mock_conn
    mock_cur.fetchone.return_value = ("false",)

    from app.line.notify import send_scheduled_notify
    send_scheduled_notify(0)

    mock_get_api.return_value.broadcast.assert_not_called()

# Guarantee: The limit alert is not sent when notify_enabled is false.
@patch("app.line.notify._get_line_api")
@patch("app.line.notify.get_conn")
def test_send_alert_if_needed_disabled_sends_nothing(mock_get_conn, mock_get_api):
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    mock_get_conn.return_value = mock_conn
    # Values with alert_limit=1 and notify_enabled=false, and from there on over the limit and not yet fired even if called
    mock_cur.fetchone.side_effect = [("1",), ("false",), None, (100,)]

    from app.line.notify import send_alert_if_needed
    send_alert_if_needed()

    mock_get_api.return_value.broadcast.assert_not_called()
