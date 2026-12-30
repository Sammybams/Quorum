"""Checks for values people type, shared by the request schemas."""

import re
from datetime import datetime
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

_EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}")
_COMMON_PASSWORDS = {
    "password", "password1", "password12", "password123", "passw0rd", "p@ssw0rd", "p@ssword", "12345678", "123456789", "1234567890",
    "0123456789", "87654321", "987654321", "11223344", "qwertyui", "qwertyuiop", "qwerty123", "1q2w3e4r", "1qaz2wsx", "asdfghjkl",
    "iloveyou", "iloveyou1", "abc12345", "abcd1234", "admin123", "administrator", "welcome1", "welcome123", "letmein1", "letmein123",
    "sunshine", "princess", "football", "football1", "chelsea1", "arsenal1", "nigeria1", "nigeria123", "jesus123", "blessing", "blessing1",
    "computer", "superman", "trustno1", "changeme", "changeme1", "quorum123",
}


def clean_email(value: str) -> str:
    value = value.strip()
    if len(value) > 254 or not _EMAIL.fullmatch(value):
        raise ValueError("Enter a valid email address")
    return value


def clean_optional_email(value: str | None) -> str | None:
    return clean_email(value) if value and value.strip() else None


def check_new_password(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Use a password with at least 8 characters")
    if value.lower() in _COMMON_PASSWORDS or len(set(value)) < 3:
        raise ValueError("That password is too easy to guess. Try a longer one")
    return value


def clean_web_link(value: str | None) -> str | None:
    """A plain web address, or None when empty. Refuses javascript:, data: and file: links, and addresses
    written to look like another site (https://quorum.app@evil.com goes to evil.com)."""
    value = (value or "").strip()
    if not value:
        return None
    message = "Enter a web address starting with https://"
    try:
        parsed = urlparse(value)
        host = parsed.hostname
    except ValueError:
        raise ValueError(message) from None
    if parsed.scheme not in {"http", "https"} or not host or "@" in parsed.netloc or "\\" in value:
        raise ValueError(message)
    if any(char.isspace() or ord(char) < 32 for char in value):
        raise ValueError(message)
    return value


def clean_image_link(value: str | None) -> str | None:
    """A web address, or the path of a cover uploaded to Quorum."""
    value = (value or "").strip()
    return value if re.fullmatch(r"/public/events/\d+/cover(\?v=\d+)?", value) else clean_web_link(value)


def clean_meeting_time(value: str) -> str:
    """The time on the clock where the meeting is, always written the same way so meetings sort by it."""
    try:
        return datetime.fromisoformat(value.strip().replace(" ", "T")).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        raise ValueError("Choose a date and time") from None


def clean_time_zone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (KeyError, ValueError, OSError):
        return "Africa/Lagos"
    return value
