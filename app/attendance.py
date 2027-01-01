"""Who was actually at a meeting: from the call or the transcript, then corrected by hand."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

from .database import MongoStore

# "Label: text" lines in a document that aren't somebody speaking.
NOT_PEOPLE = {
    "agenda", "attendance", "present", "absent", "apologies", "date", "time", "venue", "title", "subject", "topic", "meeting", "note", "notes",
    "decision", "decisions", "action", "actions", "action item", "action items", "summary", "minutes", "next steps", "discussion", "recording",
    "transcript", "unknown", "unknown speaker", "speaker", "host", "location", "duration", "participants", "attendees", "motion", "resolved", "link",
}


def _plain(name: str) -> str:
    """Compare names without accents, dots, case or a note such as "(Host)"."""
    name = re.sub(r"\(.*?\)|\[.*?\]", " ", name)
    letters = unicodedata.normalize("NFKD", name)
    letters = "".join(char for char in letters if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^\w\s-]", " ", letters).casefold().split())


def speakers_in(transcript: str) -> list[str]:
    """Names at the start of "Ada Obi: we agreed…" lines, in the order they first spoke."""
    said = Counter()
    for line in transcript.splitlines():
        found = re.match(r"\s*(?:\[?\(?\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\]?\)?\s*[-–]?\s*)?([^\W\d_][^:\n]{1,58}?)\s*(?:\(\d{1,2}:\d{2}(?::\d{2})?\))?\s*:\s+\S", line)
        if not found:
            continue
        name = found.group(1).strip(" -–*\t")
        plain = _plain(name)
        if plain and plain not in NOT_PEOPLE and len(name.split()) <= 5 and not re.fullmatch(r"speaker \w{1,3}", plain) and name[0].isupper():
            said[name] += 1
    return list(said)


def match_people(roster: list[dict], names: list[str], emails: dict[str, str] | None = None) -> tuple[list[int], list[str]]:
    """Turn the names from a call into members, by email where there is one. Returns (member ids, names not matched).

    A name only counts when it points at exactly one member, so two people called Ada are left for a person to tick.
    """
    by_email = {(person.get("email") or "").lower(): person["id"] for person in roster}
    words = {person["id"]: _plain(person["name"]).split() for person in roster}
    known_emails = {_plain(name): address.lower() for name, address in (emails or {}).items()}
    found, others = [], []
    for name in names:
        plain = _plain(name)
        if not plain:
            continue
        member = by_email.get(name.strip().lower()) or by_email.get(known_emails.get(plain, ""))
        if member is None:
            wanted = set(plain.split())
            same = [key for key, parts in words.items() if set(parts) == wanted]
            # "Ada", or "Ada Obi" for "Ada Chioma Obi" (and the other way round when they share two names).
            partly = [key for key, parts in words.items() if wanted < set(parts) or (len(wanted & set(parts)) >= 2 and set(parts) < wanted)]
            titled = [person["id"] for person in roster if _plain(person.get("role") or "") == plain]
            member = next((options[0] for options in (same, partly, titled) if len(options) == 1), None)
        if member is not None:
            found.append(member)
        elif name.strip() not in others:
            others.append(name.strip())
    return list(dict.fromkeys(found)), others


def invited_ids(db: MongoStore, meeting) -> set[int]:
    if not meeting.get("invite_members"):
        return set(meeting.get("invitee_member_ids") or [])
    return {member.id for member in db.find_many("workspace_members", {"workspace_id": meeting.workspace_id, "status": "active"})}


def names_present(db: MongoStore, meeting) -> list[str]:
    members = db.find_by_ids("workspace_members", meeting.get("present_member_ids") or [])
    users = db.find_by_ids("users", (member.user_id for member in members.values()))
    return sorted(user.full_name for user in users.values()) + (meeting.get("present_others") or [])


def _count(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'}"


def attendance_line(db: MongoStore, meeting) -> str | None:
    """"5 of 7 invited were present, and 1 guest." Counted from the list, never guessed.

    Only members count towards the quorum, so guests are always named apart from them.

    A transcript only shows who spoke, so that list isn't counted until someone has checked it.
    """
    present = meeting.get("present_member_ids")
    if present is None or meeting.get("attendance_source") == "transcript":
        return None
    guests = len(meeting.get("present_others") or [])
    invited = invited_ids(db, meeting)
    came = len(invited & set(present))
    if invited:
        line = f"{came} of {len(invited)} invited {'was' if came == 1 else 'were'} present"
        uninvited = len(present) - came
        extra = [_count(uninvited, "other member")] if uninvited else []
        extra += [_count(guests, "guest")] if guests else []
        if extra:
            line += f", and {' and '.join(extra)}"
    else:
        who = [_count(len(present), "member")] if present or not guests else []
        who += [_count(guests, "guest")] if guests else []
        line = f"{' and '.join(who)} {'was' if len(present) + guests == 1 else 'were'} present"
    quorum = meeting.get("quorum_threshold")
    if quorum:
        line += f". Quorum of {_count(quorum, 'member')} was {'met' if len(present) >= quorum else 'not met'}"
    return line + "."


def section_in(content: str | None) -> str | None:
    """What's written under "## Attendance" in the full minutes."""
    found = re.search(r"(?ms)^## Attendance[ \t]*\n(.*?)(?=^## |\Z)", content or "")
    return found.group(1).strip() or None if found else None


def fill_in_minutes(db: MongoStore, meeting, minutes) -> None:
    """Put the count and names into the minutes, unless a person has written their own. Changes `minutes`; doesn't save."""
    line = attendance_line(db, meeting)
    if not line or not (minutes.get("summary") or minutes.get("content")):
        return
    if not minutes.get("attendance_typed"):
        minutes["attendance_summary"] = line
    ours = minutes.get("attendance_section")
    if ours and ours in (minutes.get("content") or ""):
        names = names_present(db, meeting)
        section = f"- {line}" + (f"\n- Present: {', '.join(names)}." if names else "")
        minutes["content"] = minutes["content"].replace(ours, section, 1)
        minutes["attendance_section"] = section


def set_present(db: MongoStore, meeting, member_ids: list[int], others: list[str], source: str) -> None:
    """Record who was there, and bring the minutes along."""
    meeting["present_member_ids"] = member_ids
    meeting["present_others"] = others
    meeting["attendance_source"] = source
    meeting["attendee_count"] = len(member_ids) + len(others)
    db.save("meetings", meeting)
    minutes = db.find_one("meeting_minutes", {"meeting_id": meeting.id})
    if minutes and minutes.get("ai_status") != "generating":
        fill_in_minutes(db, meeting, minutes)
        db.save("meeting_minutes", minutes)
