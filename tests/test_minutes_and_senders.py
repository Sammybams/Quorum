"""Transcripts from files, who was there, action items, and whose email address messages come from."""

import base64
import io
import json
import zipfile
from email import message_from_bytes, policy

import anthropic
import httpx2
import pytest

from app.attendance import match_people, speakers_in
from app.database import store
from app.security import create_access_token
from app.services import fireflies, google
from app.services.ai import anthropic_provider
from app.transcript_files import TranscriptFileError, read_transcript_file

from tests.test_meeting_invites import LATER, P, connect, council, owner_id, sent  # noqa: F401

TALK = "Olu Owner: Let's start.\nAda Obi: I'll book the hall by Friday.\nOlu Owner: Agreed."


def docx(xml: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", xml)
    return out.getvalue()


def word(*paragraphs: str) -> bytes:
    body = "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in paragraphs)
    return docx(f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')


def small_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
    parts = [
        b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 400 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    out, places = b"%PDF-1.4\n", []
    for number, part in enumerate(parts, 1):
        places.append(len(out))
        out += b"%d 0 obj" % number + part + b"endobj\n"
    table = b"".join(b"%010d 00000 n \n" % place for place in places)
    return out + b"xref\n0 6\n0000000000 65535 f \n" + table + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(out)


def test_files_become_text():
    assert read_transcript_file("docx", word("Ada Obi: We agreed.", "Bola: Fine by me.")) == "Ada Obi: We agreed.\nBola: Fine by me."
    assert "Ada Obi: We agreed a budget" in read_transcript_file("pdf", small_pdf("Ada Obi: We agreed a budget"))
    assert read_transcript_file("txt", "Adé: Ẹ káàbọ̀ gbogbo".encode("utf-16")) == "Adé: Ẹ káàbọ̀ gbogbo"
    vtt = b"WEBVTT\n\nNOTE made by Zoom\n\n1\n00:00:01.000 --> 00:00:02.000\n<v Ada Obi>We agreed</v>\n\n2\n00:00:02.000 --> 00:00:03.000\nAda Obi: the budget.\n"
    assert read_transcript_file("vtt", vtt) == "Ada Obi: We agreed the budget."


@pytest.mark.parametrize("kind, data", [
    ("exe", b"MZ" * 20), ("docx", b"not a zip at all"), ("pdf", b"%PDF-1.4 broken"), ("txt", b"  hi  "), ("txt", b"a" * 4_000_001),
    ("docx", docx('<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa">]><x>&a;</x>')), ("docx", docx("<x>" + " " * 31_000_000 + "</x>")),
])
def test_bad_files_are_refused_plainly(kind, data):
    with pytest.raises(TranscriptFileError):
        read_transcript_file(kind, data)


def test_names_are_only_matched_when_theres_no_doubt():
    roster = [
        {"id": 1, "name": "Ada Obi", "email": "ada@x.com", "role": "Secretary"},
        {"id": 2, "name": "Ada Eze", "email": "eze@x.com", "role": "Member"},
        {"id": 3, "name": "Tólá Chioma Ade", "email": "tola@x.com", "role": "Member"},
    ]
    names = ["ada obi (Host)", "Ada", "Tola Ade", "TC", "Dean Musa"]
    assert match_people(roster, names, {"TC": "eze@x.com"}) == ([1, 3, 2], ["Ada", "Dean Musa"])
    assert speakers_in("Agenda: money\n[00:12] Ada Obi: Hello\nSpeaker 1: hm\nBola (0:14): yes\nwe said: no") == ["Ada Obi", "Bola"]


def make_meeting(client, base, headers, **extra):
    made = client.post(base + "/meetings", json={"title": "Exco", "scheduled_for": "2027-01-06 10:00", **extra}, headers=headers).json()
    return base + f"/meetings/{made['id']}"


def test_reading_a_file_saves_nothing(client, council):
    base, headers, _ids, _wid = council
    url = make_meeting(client, base, headers)
    r = client.post(url + "/transcript-file?kind=docx", content=word("Ada Obi: We agreed."), headers=headers)
    assert r.json() == {"text": "Ada Obi: We agreed."}
    assert client.get(url, headers=headers).json()["transcript"] is None
    assert client.post(url + "/transcript-file?kind=docx", content=b"nope nope nope", headers=headers).status_code == 400
    ada = {"Authorization": "Bearer " + create_access_token(str(store.find_one("users", {"email": "ada@x.com"}).id))}
    assert client.post(url + "/transcript-file?kind=txt", content=b"hello there friends", headers=ada).status_code == 403


def test_attendance_says_who_counts_towards_the_quorum(client, council):
    base, headers, ids, _wid = council
    ada, olu = ids["ada@x.com"], next(key for email, key in ids.items() if email != "ada@x.com")

    def line(url, members, guests):
        return client.put(url + "/attendance", json={"member_ids": members, "others": guests}, headers=headers).json()["attendance_line"]

    nobody_invited = make_meeting(client, base, headers, quorum_threshold=2)
    assert line(nobody_invited, [ada], ["Coach"]) == "1 member and 1 guest were present. Quorum of 2 members was not met."
    assert line(nobody_invited, [ada, olu], []) == "2 members were present. Quorum of 2 members was met."
    assert line(nobody_invited, [ada], []) == "1 member was present. Quorum of 2 members was not met."
    assert line(nobody_invited, [], ["Coach", "Dean"]) == "2 guests were present. Quorum of 2 members was not met."

    ada_invited = make_meeting(client, base, headers, quorum_threshold=1, invitee_member_ids=[ada])
    assert line(ada_invited, [ada, olu], ["Coach"]) == "1 of 1 invited was present, and 1 other member and 1 guest. Quorum of 1 member was met."
    assert line(ada_invited, [olu], []) == "0 of 1 invited were present, and 1 other member. Quorum of 1 member was met."


def test_speakers_are_a_suggestion_until_someone_checks(client, council):
    base, headers, ids, _wid = council
    url = make_meeting(client, base, headers, invitee_member_ids=list(ids.values()))
    seen = client.post(url + "/transcript", json={"transcript": TALK, "draft": False}, headers=headers).json()
    assert [p["name"] for p in seen["present"]] == ["Ada Obi", "Olu Owner"] and seen["attendance_source"] == "transcript"
    assert seen["attendance_line"] is None, "people who said nothing may have been there too"

    client.patch(url + "/minutes", json={"summary": "Hall."}, headers=headers)
    seen = client.put(url + "/attendance", json={"member_ids": [*ids.values(), 9999], "others": ["Dean Musa"]}, headers=headers).json()
    count = len(ids)
    assert seen["attendance_line"] == f"{count} of {count} invited were present, and 1 guest."
    assert seen["minutes"]["attendance_summary"] == seen["attendance_line"]

    client.patch(url + "/minutes", json={"attendance_summary": "All came."}, headers=headers)
    client.put(url + "/attendance", json={"member_ids": [ids["ada@x.com"]], "others": []}, headers=headers)
    again = client.post(url + "/transcript", json={"transcript": TALK, "draft": False}, headers=headers).json()
    assert again["minutes"]["attendance_summary"] == "All came." and len(again["present"]) == 1, "what people set by hand stays"


def test_calls_say_who_joined(monkeypatch):
    def answer(_key, query, *_args, **_kwargs):
        if "meeting_attendance" not in query:
            return {"transcript": {"id": "t", "title": "T", "sentences": [{"text": "Hello", "speaker_name": "Ada Obi"}, {"text": "Hm", "speaker_name": "Speaker 2"}]}}
        if quiet["fails"]:
            raise fireflies.FirefliesError("no")
        return {"transcript": {"meeting_attendance": [{"name": "Bola"}, {"name": "Fireflies.ai Notetaker"}], "meeting_attendees": [{"displayName": "Bola", "email": "bola@x.com"}]}}
    quiet = {"fails": False}
    monkeypatch.setattr(fireflies, "_graphql", answer)
    got = fireflies.fetch_fireflies_transcript(api_key="k", transcript_id="t")
    assert got.attended == ["Bola", "Ada Obi"] and got.emails == {"Bola": "bola@x.com"}
    quiet["fails"] = True
    assert fireflies.fetch_fireflies_transcript(api_key="k", transcript_id="t").attended == ["Ada Obi"]

    pages = [{"participants": [{"signedinUser": {"displayName": "Ada Obi"}}, {"phoneUser": {"displayName": "+23***"}}], "nextPageToken": "n"},
             {"participants": [{"anonymousUser": {"displayName": "Dean"}}, {"signedinUser": {"displayName": "Ada Obi"}}]}]
    monkeypatch.setattr(google, "_google_request", lambda url, **kw: pages.pop(0))
    assert google.conference_participants(access_token="t", conference_record_name="conferenceRecords/1") == ["Ada Obi", "Dean"]


@pytest.fixture
def ai(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    state = {"prompts": [], "status": 200, "items": []}

    def handler(request):
        state["prompts"].append(json.loads(request.content)["messages"][0]["content"])
        if state["status"] != 200:
            return httpx2.Response(state["status"], json={"type": "error", "error": {"type": "overloaded_error", "message": "x"}})
        data = {"summary": "Hall agreed.", "attendance_summary": "Two spoke.", "decisions": ["Book the hall."], "action_items": state["items"],
                "minutes_markdown": "## Attendance\n- Not recorded.\n\n## Agenda\n- Hall\n\n## Decisions\n- Book the hall."}
        return httpx2.Response(200, json={
            "id": "m", "type": "message", "role": "assistant", "model": "x", "stop_reason": "end_turn", "stop_sequence": None,
            "content": [{"type": "text", "text": json.dumps(data)}], "usage": {"input_tokens": 1, "output_tokens": 1}})

    monkeypatch.setattr(anthropic_provider, "_client", lambda key: anthropic.Anthropic(
        api_key=key, max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(handler))))
    return state


def test_ai_draft_uses_the_real_count_and_survives_a_failed_retry(client, council, ai):
    base, headers, ids, _wid = council
    url = make_meeting(client, base, headers, invitee_member_ids=list(ids.values()))
    drafted = client.post(url + "/transcript", json={"transcript": TALK}, headers=headers).json()
    assert drafted["minutes"]["attendance_summary"] == "Two spoke."
    prompt = ai["prompts"][0]
    assert "Wednesday 6 January 2027" in prompt and "@x.com" not in prompt, "the AI needs the date, not people's emails"

    checked = client.put(url + "/attendance", json={"member_ids": [ids["ada@x.com"]]}, headers=headers).json()
    line = f"1 of {len(ids)} invited was present."
    assert checked["minutes"]["attendance_summary"] == line
    assert checked["minutes"]["content"].startswith(f"## Attendance\n- {line}\n- Present: Ada Obi.\n\n## Agenda")

    client.post(url + "/minutes/publish", headers=headers)
    ai["status"] = 529
    after = client.post(url + "/generate-minutes", headers=headers).json()
    assert after["minutes_state"] == "published" and after["minutes"]["summary"] == "Hall agreed." and after["minutes"]["generation_error"]


def gmail(monkeypatch, refuse=()):
    out = []

    def request(url, *, method="GET", data=None, headers=None):
        assert "gmail" in url
        token = headers["Authorization"].removeprefix("Bearer token-")
        if token in refuse:
            raise google.GoogleIntegrationError("Google refused", 403)
        message = message_from_bytes(base64.urlsafe_b64decode(json.loads(data)["raw"] + "=="), policy=policy.default)
        out.append((token, message))
        return {}

    monkeypatch.setattr(google, "_google_request", request)
    return out


def news(client, base, address):
    headers = {"Authorization": "Bearer " + create_access_token(str(store.find_one("users", {"email": address}).id))}
    return client.get(base + "/notifications", headers=headers).json(), headers


def test_owners_are_told_once_when_minutes_are_published(client, council, ai, monkeypatch):
    base, headers, ids, wid = council
    connect(wid, f"google_user:{owner_id()}", "olu@gmail.com")
    out = gmail(monkeypatch)
    ai["items"] = [{"description": f"Task {n}", "assigned_to_member_id": ids["ada@x.com"], "due_date": "2027-01-08", "priority": "high"} for n in (1, 2)]
    url = make_meeting(client, base, headers)
    items = client.post(url + "/transcript", json={"transcript": TALK}, headers=headers).json()["action_items"]
    assert not out and news(client, base, "ada@x.com")[0]["unread"] == 0, "a draft may be wrong, so nobody hears yet"

    first = next(item for item in items if item["description"] == "Task 1")
    changed = client.patch(url + f"/action-items/{first['id']}", json={"description": "Book the hall", "due_date": None}, headers=headers).json()
    assert changed["description"] == "Book the hall" and changed["assigned_to_name"] == "Ada Obi"
    client.post(url + "/minutes/publish", headers=headers)
    client.post(url + "/minutes/publish", headers=headers)
    assert [(token, m["To"]) for token, m in out] == [("olu@gmail.com", "ada@x.com")]
    message = out[0][1]
    assert message["From"] == "Olu Owner <olu@gmail.com>" and message["Subject"] == "Olu Owner gave you 2 tasks from Exco"
    words = message.get_body(("plain",)).get_content()
    assert "- Book the hall\n" in words and "- Task 2 (due Fri 8 Jan)" in words
    mine, ada = news(client, base, "ada@x.com")
    assert mine["unread"] == 1 and mine["items"][0]["link"] == "/acme/tasks"
    client.post(base + "/notifications/read", headers=ada)
    assert news(client, base, "ada@x.com")[0]["unread"] == 0

    client.patch(url + f"/action-items/{first['id']}", json={"assigned_to_member_id": ids["bola@x.com"]}, headers=headers)
    assert out[-1][1]["To"] == "bola@x.com" and len(out) == 2
    task = store.find_one("tasks", {"workspace_id": wid, "action_item_id": first["id"]})
    assert task.title == "Book the hall" and task.assigned_to_member_id == ids["bola@x.com"]
    client.delete(url + f"/action-items/{first['id']}", headers=headers)
    assert not store.find_one("tasks", {"id": task.id})


def test_people_can_move_their_own_tasks_along(client, council, sent):  # noqa: F811
    base, headers, ids, _wid = council
    sent.clear()
    task = client.post(base + "/tasks", json={"title": "Print flyers", "assigned_to_member_id": ids["ada@x.com"]}, headers=headers).json()
    assert [m["To"] for m in sent] == ["ada@x.com"] and sent[0]["Subject"] == "Olu Owner gave you a task"
    _mine, ada = news(client, base, "ada@x.com")
    _news, bola = news(client, base, "bola@x.com")
    assert client.get(base + "/tasks", headers=ada).json()["items"][0]["mine"]
    assert client.post(base + f"/tasks/{task['id']}/status", json={"status": "done"}, headers=bola).status_code == 403
    assert client.post(base + f"/tasks/{task['id']}/status", json={"status": "done"}, headers=ada).json()["status"] == "done"
    assert client.post(base + f"/tasks/{task['id']}/status", json={"status": "hidden"}, headers=ada).status_code == 422


def test_messages_come_from_whoever_is_acting(client, council, sent, monkeypatch):  # noqa: F811
    base, headers, ids, wid = council
    connect(wid, "google_workspace", "union@x.com")
    connect(wid, f"google_user:{owner_id()}", "olu@gmail.com")
    refuse = set()
    out = gmail(monkeypatch, refuse)
    sent.clear()
    book = lambda: client.post(base + "/meetings", json={"title": "Exco", "scheduled_for": LATER, "invitee_member_ids": [ids["ada@x.com"]]}, headers=headers).json()
    post = lambda: client.post(base + "/announcements", json={"title": "Hi", "body": "All", "channels": ["email"]}, headers=headers)
    assert client.get(base + "/integrations/status", headers=headers).json()["email_from"] == "olu@gmail.com"
    book()
    post()
    assert {token for token, _m in out} == {"olu@gmail.com"} and not sent
    assert "ada@x.com" in {m["To"] for _t, m in out}

    refuse.add("olu@gmail.com")
    out.clear()
    book()
    assert out[0][0] == "union@x.com" and out[0][1]["Reply-To"] == "o@x.com" and out[0][1]["From"] == "Olu Owner <union@x.com>"
    refuse.add("union@x.com")
    out.clear()
    book()
    assert not out and [m["To"] for m in sent] == ["ada@x.com"]


def test_no_way_to_email_is_said_plainly(client, council):
    base, headers, ids, _wid = council
    made = client.post(base + "/meetings", json={"title": "Exco", "scheduled_for": LATER, "invitee_member_ids": [ids["ada@x.com"]]}, headers=headers).json()
    assert "Connect your Google account" in made["scheduling_warning"]


def test_password_resets_never_come_from_a_member(client, council, sent, monkeypatch):  # noqa: F811
    _base, _headers, _ids, wid = council
    connect(wid, f"google_user:{owner_id()}", "olu@gmail.com")
    out = gmail(monkeypatch)
    sent.clear()
    client.post(P + "/auth/forgot-password", json={"email": "o@x.com"})
    assert len(sent) == 1 and "hello@quorum.test" in sent[0]["From"] and not out


def test_anyone_who_sends_things_can_connect_their_own_google(client, council, monkeypatch):
    base, _headers, _ids, _wid = council
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret")
    _news, ada = news(client, base, "ada@x.com")
    start = lambda: client.post(base + "/integrations/google/mine/start", json={"back": "settings"}, headers=ada)
    assert start().status_code == 403
    member = store.find_one("workspace_members", {"user_id": store.find_one("users", {"email": "ada@x.com"}).id})
    role = store.find_by_id("roles", member.role_id)
    store.update_one("roles", {"id": role.id}, {"permissions": [*role.permissions, "tasks.assign"]})
    url = start().json()["authorization_url"]
    state = url.split("state=")[1].split("&")[0]
    back = client.get(P + f"/integrations/google/callback?code=c&state={state}", follow_redirects=False).headers["location"]
    assert "/acme/settings/my-google?" in back
