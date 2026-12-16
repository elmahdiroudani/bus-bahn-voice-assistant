import json
import logging
import sys

import pytest

from bus_bahn_hotline.logging_setup import JsonFormatter, configure_logging, redact


def format_record(
    msg: str,
    *args: object,
    extra: dict[str, object] | None = None,
    exc: bool = False,
) -> dict[str, object]:
    record = logging.LogRecord("bbh.test", logging.INFO, __file__, 1, msg, args, None)
    if exc:
        try:
            raise RuntimeError("connect to postgresql+asyncpg://bbh_app:pw-xyz@db:5432/x failed")
        except RuntimeError:
            record.exc_info = sys.exc_info()
    for key, value in (extra or {}).items():
        setattr(record, key, value)
    payload: dict[str, object] = json.loads(JsonFormatter().format(record))
    return payload


def test_output_is_json_with_standard_fields() -> None:
    payload = format_record("hello %s", "world")

    assert payload["message"] == "hello world"
    assert payload["level"] == "INFO"
    assert payload["logger"] == "bbh.test"
    assert isinstance(payload["timestamp"], str)


def test_extra_fields_are_included() -> None:
    payload = format_record("event", extra={"tenant_slug": "test-a", "duration_ms": 12})

    assert payload["tenant_slug"] == "test-a"
    assert payload["duration_ms"] == 12


@pytest.mark.parametrize(
    "key",
    [
        "password",
        "db_password",
        "api_key",
        "token",
        "authorization",
        "secret",
        "callback_number",
        "phone",
        "item_description",
        "transcript",
    ],
)
def test_sensitive_extra_keys_are_redacted(key: str) -> None:
    payload = format_record("event", extra={key: "synthetic-sensitive"})

    assert payload[key] == "[REDACTED]"


def test_url_credentials_are_redacted_in_message() -> None:
    payload = format_record("using %s", "postgresql+asyncpg://bbh_app:pw-xyz@localhost:55432/bbh")

    assert payload["message"] == "using postgresql+asyncpg://bbh_app:[REDACTED]@localhost:55432/bbh"


@pytest.mark.parametrize("number", ["+49 170 1234567", "0170/1234567", "+491701234567"])
def test_phone_numbers_are_redacted_in_message(number: str) -> None:
    payload = format_record(f"caller left {number} as callback")

    assert number not in str(payload["message"])
    assert "[REDACTED_PHONE]" in str(payload["message"])


def test_short_numbers_are_kept() -> None:
    payload = format_record("line 302 departs in 5 minutes on 2026-12-01")

    assert payload["message"] == "line 302 departs in 5 minutes on 2026-12-01"


def test_timestamp_field_is_not_redacted() -> None:
    record = logging.LogRecord("bbh.test", logging.INFO, __file__, 1, "x", None, None)
    record.created = 1_764_608_885.123456  # seconds field "05" followed by microseconds

    payload = json.loads(JsonFormatter().format(record))

    assert "REDACTED" not in payload["timestamp"]


@pytest.mark.parametrize(
    "text",
    ["started at 2026-12-01T17:08:05.123456+00:00", "took 0.1234567 seconds", "at 17:08:05.123456"],
)
def test_timestamps_and_decimals_in_messages_are_kept(text: str) -> None:
    assert format_record(text)["message"] == text


@pytest.mark.parametrize(
    "text",
    [
        "tenant 3f2a9c1e-0123-4567-8901-abcdef123456",
        "date 01-12-2026",
        "request 0a1b2c3d-0000-4000-8000-000000000001 done",
    ],
)
def test_uuids_and_dashed_dates_are_kept(text: str) -> None:
    assert format_record(text)["message"] == text


def test_dashed_phone_number_is_redacted() -> None:
    assert format_record("call 0170-1234567 back")["message"] == "call [REDACTED_PHONE] back"


@pytest.mark.parametrize("key", ["prompt_tokens", "completion_tokens", "tokens_per_second"])
def test_token_count_metrics_are_kept(key: str) -> None:
    assert format_record("usage", extra={key: 42})[key] == 42


def test_password_containing_at_sign_is_fully_redacted() -> None:
    payload = format_record("dsn postgresql+asyncpg://u:p@ss@h:5432/db")

    assert payload["message"] == "dsn postgresql+asyncpg://u:[REDACTED]@h:5432/db"


def test_uvicorn_color_message_is_dropped() -> None:
    payload = format_record("plain", extra={"color_message": "\x1b[36mcolored\x1b[0m"})

    assert "color_message" not in payload


def test_exception_text_is_redacted() -> None:
    payload = format_record("boom", exc=True)

    assert "pw-xyz" not in str(payload["exception"])
    assert "RuntimeError" in str(payload["exception"])


def test_redact_handles_nested_structures() -> None:
    assert redact({"outer": {"password": "x"}, "items": ["+49 170 1234567"]}) == {
        "outer": {"password": "[REDACTED]"},
        "items": ["[REDACTED_PHONE]"],
    }


def test_configure_logging_installs_single_json_handler() -> None:
    configure_logging("WARNING")
    configure_logging("INFO")

    root = logging.getLogger()
    assert root.level == logging.INFO
    json_handlers = [h for h in root.handlers if isinstance(h.formatter, JsonFormatter)]
    assert len(json_handlers) == 1
