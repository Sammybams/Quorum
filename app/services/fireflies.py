"""Fireflies.ai client. Each workspace connects its own Fireflies account with its own API key."""

from __future__ import annotations

import json
import re
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

FIREFLIES_GRAPHQL_URL = "https://api.fireflies.ai/graphql"


class FirefliesError(RuntimeError):
    pass


@dataclass
class FirefliesAccount:
    email: str | None
    name: str | None


@dataclass
class FirefliesTranscriptSummary:
    id: str
    title: str | None
    date: datetime | None
    duration_minutes: float | None


@dataclass
class FirefliesTranscript:
    transcript_id: str
    title: str | None
    transcript_text: str
    attended: list[str]  # names from the call itself; empty when Fireflies didn't note who joined
    emails: dict[str, str]  # name -> email, for the people it knows


def _graphql(api_key: str, query: str, variables: dict | None = None, timeout: int = 30) -> dict:
    if not api_key:
        raise FirefliesError("Connect Fireflies for this workspace first.")
    request = Request(
        FIREFLIES_GRAPHQL_URL,
        data=json.dumps({"query": query, "variables": variables or {}}).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise FirefliesError("Fireflies rejected the API key. Check it and try again.") from exc
        detail = exc.read().decode("utf-8", errors="replace")
        raise FirefliesError(detail[:240] or str(exc)) from exc
    except (URLError, socket.timeout, TimeoutError) as exc:
        raise FirefliesError("Could not reach Fireflies. Try again in a moment.") from exc

    data = json.loads(raw)
    if data.get("errors"):
        message = str(data["errors"][0].get("message") or "Fireflies request failed")
        if "auth" in message.lower() or "api key" in message.lower():
            raise FirefliesError("Fireflies rejected the API key. Check it and try again.")
        raise FirefliesError(message[:240])
    return data.get("data") or {}


def verify_fireflies_key(api_key: str) -> FirefliesAccount:
    user = _graphql(api_key, "query { user { email name } }").get("user")
    if not user:
        raise FirefliesError("Fireflies did not return an account for this API key.")
    return FirefliesAccount(email=user.get("email"), name=user.get("name"))


def list_fireflies_transcripts(api_key: str, limit: int = 15) -> list[FirefliesTranscriptSummary]:
    query = """
    query RecentTranscripts($limit: Int) {
      transcripts(limit: $limit) { id title date duration }
    }
    """
    items = _graphql(api_key, query, {"limit": limit}).get("transcripts") or []
    summaries = []
    for item in items:
        raw_date = item.get("date")
        date = None
        if isinstance(raw_date, (int, float)):
            date = datetime.fromtimestamp(raw_date / 1000, tz=timezone.utc).replace(tzinfo=None)
        summaries.append(
            FirefliesTranscriptSummary(
                id=str(item.get("id")),
                title=item.get("title"),
                date=date,
                duration_minutes=item.get("duration"),
            )
        )
    return summaries


def fetch_fireflies_transcript(*, api_key: str, transcript_id: str) -> FirefliesTranscript:
    query = """
    query TranscriptById($transcriptId: String!) {
      transcript(id: $transcriptId) {
        id
        title
        sentences { text speaker_name }
      }
    }
    """
    transcript = _graphql(api_key, query, {"transcriptId": transcript_id}, timeout=45).get("transcript")
    if not transcript:
        raise FirefliesError("Transcript not found in this Fireflies account.")

    speakers = []
    lines = []
    for sentence in transcript.get("sentences") or []:
        text = (sentence.get("text") or "").strip()
        if not text:
            continue
        speaker = (sentence.get("speaker_name") or "").strip()
        speakers.append(speaker)
        lines.append(f"{speaker}: {text}" if speaker else text)
    transcript_text = "\n".join(lines).strip()
    if not transcript_text:
        raise FirefliesError("This Fireflies transcript has no text yet. Try again once Fireflies finishes processing.")

    return FirefliesTranscript(
        transcript_id=str(transcript.get("id") or transcript_id),
        title=transcript.get("title"),
        transcript_text=transcript_text,
        **_who_joined(api_key, transcript_id, speakers),
    )


def _who_joined(api_key: str, transcript_id: str, speakers: list[str]) -> dict:
    """Everyone who joined, spoke or not. The transcript is still worth having if this part fails."""
    query = """
    query WhoJoined($transcriptId: String!) {
      transcript(id: $transcriptId) {
        meeting_attendance { name }
        meeting_attendees { displayName name email }
      }
    }
    """
    try:
        found = _graphql(api_key, query, {"transcriptId": transcript_id}).get("transcript") or {}
    except (FirefliesError, ValueError):
        found = {}
    joined = [(person.get("name") or "").strip() for person in found.get("meeting_attendance") or []]
    emails = {
        name: person["email"]
        for person in found.get("meeting_attendees") or [] if person.get("email")
        for name in (person.get("displayName"), person.get("name")) if name
    }
    generic = re.compile(r"(speaker|unknown)\b.*|.*notetaker.*|fireflies.*|fred", re.IGNORECASE)
    attended = [name for name in dict.fromkeys([*joined, *speakers]) if name and not generic.fullmatch(name)]
    return {"attended": attended, "emails": emails}
