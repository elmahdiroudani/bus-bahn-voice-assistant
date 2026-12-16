"""Structured JSON logging with redaction of credentials and personal data.

Redaction is defence in depth: code must still avoid logging callback numbers, item
descriptions, transcripts and secrets in the first place.
"""

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import cast

REDACTED = "[REDACTED]"
REDACTED_PHONE = "[REDACTED_PHONE]"

# Keys are split into words ("callback_number" -> callback, number) so that metric names
# such as "prompt_tokens" are not mistaken for secrets.
_SENSITIVE_KEY_WORDS = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "token",
        "authorization",
        "apikey",
        "credential",
        "credentials",
        "cookie",
        "callback",
        "phone",
        "description",
        "transcript",
    }
)
_KEY_WORD_SPLIT = re.compile(r"[^a-z0-9]+")
# scheme://user:password@host  ->  scheme://user:[REDACTED]@host
# The password runs to the last "@" before the path, so a raw "@" in it is covered too.
_URL_CREDENTIALS = re.compile(r"(?P<prefix>[a-zA-Z][\w+.-]*://[^:/@\s]+:)[^\s/]*@")
# Phone-like: starts with "+" or "0", digits with common separators, at least 7 digits total.
# Must not touch a word, time, decimal or UUID segment on either side.
_PHONE_CANDIDATE = re.compile(r"(?<![\w+:.,/-])(?:\+|0)\d[\d /()-]*\d(?![\w-])")
_DASHED_DATE = re.compile(r"\d{2}-\d{2}-\d{4}")
_MIN_PHONE_DIGITS = 7

_RESERVED_ATTRS = frozenset(
    logging.LogRecord("", 0, "", 0, "", None, None).__dict__.keys()
    | {"message", "asctime", "color_message"}  # color_message: uvicorn's ANSI duplicate
)


def _is_sensitive_key(key: str) -> bool:
    words = [word for word in _KEY_WORD_SPLIT.split(key.lower()) if word]
    joined = "".join(words)
    return "apikey" in joined or any(word in _SENSITIVE_KEY_WORDS for word in words)


def _redact_phone(match: re.Match[str]) -> str:
    text = match.group(0)
    if _DASHED_DATE.fullmatch(text):
        return text
    digits = sum(ch.isdigit() for ch in text)
    return REDACTED_PHONE if digits >= _MIN_PHONE_DIGITS else text


def _redact_text(text: str) -> str:
    text = _URL_CREDENTIALS.sub(rf"\g<prefix>{REDACTED}@", text)
    return _PHONE_CANDIDATE.sub(_redact_phone, text)


def redact(value: object) -> object:
    """Return a copy of ``value`` with sensitive keys and text patterns redacted."""
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, dict):
        mapping = cast(dict[object, object], value)
        return {
            str(key): REDACTED if _is_sensitive_key(str(key)) else redact(item)
            for key, item in mapping.items()
        }
    if isinstance(value, list | tuple):
        return [redact(item) for item in cast(list[object] | tuple[object, ...], value)]
    if value is None or isinstance(value, bool | int | float):
        return value
    return _redact_text(str(value))


class JsonFormatter(logging.Formatter):
    """Render a log record as one JSON object per line, with redaction applied."""

    def format(self, record: logging.LogRecord) -> str:
        # Untrusted content (message, extras, exception) is redacted; the formatter's own
        # fields are not, so the timestamp cannot be mistaken for a phone number.
        content: dict[str, object] = {"message": record.getMessage()}
        content.update({k: v for k, v in record.__dict__.items() if k not in _RESERVED_ATTRS})
        if record.exc_info:
            content["exception"] = self.formatException(record.exc_info)
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
        }
        payload.update(cast(dict[str, object], redact(content)))
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str) -> None:
    """Install a single JSON stdout handler on the root logger (idempotent)."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if isinstance(handler.formatter, JsonFormatter):
            root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(level)
    # Route uvicorn's loggers through the root JSON handler.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
