"""The Quorum team, checking an association, and what the public sees of it."""

import pytest

from app import team
from app.database import store
from tests.helpers import Phone, pw
from tests.test_security import P, join, register, role_of, wid_of

PDF = b"%PDF-1.4 a letter from the dean"
FOUND = [{"kind": "school_staff", "found": "Called Dr Secret on 0801 234 5678."}]


@pytest.fixture
def acme(client):
    _, headers = register(client)
    return wid_of("acme"), headers


def person(client, slug, email, confirmed=True, phone=True):
    _, headers = register(client, slug, email)
    store.update_one("users", {"email": email}, {"email_verified": confirmed})
    return Phone(client, headers, pw(slug)) if phone else headers


def user(email):
    return store.find_one("users", {"email": email})


@pytest.fixture
def creator(client):
    phone = person(client, "hq", "boss@quorum.example")
    team.put(store, user("boss@quorum.example"), team.CREATOR, None)
    return phone


def add(client, creator, email, role="reviewer", code=None):
    return client.post(f"{P}/team", headers=creator.headers, json={"email": email, "role": role, "code": code or creator.next_code()})


def ask(client, wid, headers):
    return client.post(f"{P}/workspaces/{wid}/verification", headers=headers,
                       json={"school": "University of Lagos", "proof": "Our faculty page names me as president.", "link": "https://unilag.example/exco"})


def upload(client, wid, who, data=PDF, name="Dean's letter.exe"):
    return client.post(f"{P}/verification/{wid}/files", headers=who.headers, params={"name": name}, content=data)


def decide(client, wid, who, approve=True, **extra):
    body = {"approve": approve, "name": "acme union", "slug": "acme", "checks": FOUND if approve else [], **extra}
    return client.post(f"{P}/verification/{wid}", headers=who.headers, json=body)


def badge(client, slug="acme"):
    return client.get(f"{P}/public/portal/{slug}").json()["workspace"]["verified"]


# --- The team --------------------------------------------------------------------------------


def test_a_creator_adds_and_removes_people(client, creator):
    helper = person(client, "helper", "helper@x.com")
    assert client.get(f"{P}/verification", headers=helper.headers).status_code == 403
    added = add(client, creator, "HELPER@x.com")
    assert [(m["email"], m["role"], m["ready"]) for m in added.json()] == [("boss@quorum.example", "creator", True), ("helper@x.com", "reviewer", True)]
    assert client.get(f"{P}/verification", headers=helper.headers).status_code == 200
    assert client.get(f"{P}/auth/two-step", headers=helper.headers).json()["reviews_associations"] is True
    gone = client.post(f"{P}/team/{user('helper@x.com').id}/remove", headers=creator.headers, json={"code": creator.next_code()})
    assert len(gone.json()) == 1
    assert client.get(f"{P}/verification", headers=helper.headers).status_code == 403


def test_a_reviewer_cannot_change_the_team(client, creator):
    helper = person(client, "helper", "helper@x.com")
    person(client, "pal", "pal@x.com")
    add(client, creator, "helper@x.com")
    assert client.get(f"{P}/team", headers=helper.headers).status_code == 403
    assert add(client, helper, "pal@x.com").status_code == 403
    assert add(client, helper, "helper@x.com", "creator").status_code == 403
    assert client.post(f"{P}/team/{user('boss@quorum.example').id}/remove", headers=helper.headers, json={"code": helper.next_code()}).status_code == 403


def test_every_team_change_needs_a_fresh_code(client, creator):
    person(client, "pal", "pal@x.com")
    for code in (None, "", creator.wrong()):
        r = client.post(f"{P}/team", headers=creator.headers, json={"email": "pal@x.com", "role": "reviewer", "code": code})
        assert r.status_code == 403
    used = creator.next_code()
    assert add(client, creator, "pal@x.com", code=used).status_code == 200
    assert client.post(f"{P}/team/{user('pal@x.com').id}/remove", headers=creator.headers, json={"code": used}).status_code == 403
    assert store.count("quorum_team") == 2


def test_who_can_be_added(client, creator):
    person(client, "new", "new@x.com", confirmed=False, phone=False)
    assert add(client, creator, "nobody@x.com").status_code == 404
    assert add(client, creator, "new@x.com").status_code == 409
    client.post(f"{P}/auth/demo-login")
    demo = store.find_one("workspace_members", {"is_demo": True})
    assert add(client, creator, store.find_by_id("users", demo.user_id).email).status_code == 422


def test_being_on_the_list_is_not_enough(client, creator):
    """No two-step sign-in, or an email that stops being confirmed, means no access."""
    headers = person(client, "helper", "helper@x.com", phone=False)
    assert add(client, creator, "helper@x.com").json()[1]["ready"] is False
    refused = client.get(f"{P}/verification", headers=headers)
    assert refused.status_code == 403 and "two-step" in refused.json()["detail"]
    assert client.get(f"{P}/team/me", headers=headers).json() == {"role": "reviewer", "two_step_on": False}
    helper = Phone(client, headers, pw("helper"))
    assert client.get(f"{P}/verification", headers=helper.headers).status_code == 200
    store.update_one("users", {"email": "helper@x.com"}, {"email_verified": False})
    assert client.get(f"{P}/verification", headers=helper.headers).status_code == 403


def test_there_is_always_a_creator(client, creator):
    me = user("boss@quorum.example").id
    leave = lambda: client.post(f"{P}/team/{me}/remove", headers=creator.headers, json={"code": creator.next_code()})
    assert leave().status_code == 409
    assert add(client, creator, "boss@quorum.example", "reviewer").status_code == 409
    person(client, "next", "next@x.com")
    add(client, creator, "next@x.com", "creator")
    assert leave().json() == []
    assert client.get(f"{P}/team", headers=creator.headers).status_code == 403


def test_the_creators_hear_about_every_change(client, creator, monkeypatch):
    told = []
    monkeypatch.setattr(team, "run_in_background", lambda _name, _send, **kw: told.append((kw["to_email"], kw["what"])))
    person(client, "pal", "pal@x.com")
    add(client, creator, "pal@x.com")
    assert {to for to, _ in told} == {"boss@quorum.example", "pal@x.com"} and "a reviewer" in told[0][1]


# --- Checking an association -----------------------------------------------------------------


def test_a_checked_association_gets_the_badge(client, acme, creator):
    wid, headers = acme
    assert ask(client, wid, headers).json()["status"] == "pending" and not badge(client)
    row = client.get(f"{P}/verification", headers=creator.headers).json()[0]
    assert (row["name"], row["owner_email"], row["status"]) == ("acme union", "owner@x.com", "pending")
    assert upload(client, wid, creator).json()["name"] == "Deans letter.pdf"
    assert decide(client, wid, creator, public_note="Checked with the faculty office.", private_note="Ask again in June.").json()["status"] == "verified"
    assert badge(client) and client.get(f"{P}/workspaces/slug/acme").json()["verified"]
    assert store.find_one("notifications", {"workspace_id": wid}).title == "acme union is now verified"
    assert ask(client, wid, headers).status_code == 409


def test_a_badge_needs_checks_and_evidence(client, acme, creator):
    wid, headers = acme
    assert upload(client, wid, creator).status_code == 409, "they haven't asked"
    ask(client, wid, headers)
    assert decide(client, wid, creator).status_code == 422, "no file"
    upload(client, wid, creator)
    assert decide(client, wid, creator, checks=[]).status_code == 422
    assert decide(client, wid, creator, checks=[{"kind": "school_staff", "found": " "}]).status_code == 422
    assert decide(client, wid, creator, checks=[{"kind": "a_hunch", "found": "Seems fine to me"}]).status_code == 422
    assert decide(client, wid, creator, approve=False).status_code == 422, "no reason"
    assert not badge(client) and store.count("verification_reviews") == 0


@pytest.mark.parametrize("data, expected", [
    (PDF, 201), (b"\x89PNG\r\n\x1a\n...", 201), (b"<html><script>alert(1)</script>", 422), (b"<svg onload=alert(1)>", 422), (b"", 422),
    (b"%PDF-" + b"x" * 4_000_000, 413),
])
def test_evidence_files(client, acme, creator, data, expected):
    wid, headers = acme
    ask(client, wid, headers)
    assert upload(client, wid, creator, data).status_code == expected


def test_evidence_is_kept_with_the_decision_and_private(client, acme, creator):
    wid, headers = acme
    ask(client, wid, headers)
    spare, kept = upload(client, wid, creator).json()["id"], upload(client, wid, creator, name='a"\r\nX-Bad: 1.pdf').json()["id"]
    assert client.delete(f"{P}/verification/{wid}/files/{spare}", headers=creator.headers).status_code == 200
    decide(client, wid, creator, private_note="Ask again in June.")
    assert client.delete(f"{P}/verification/{wid}/files/{kept}", headers=creator.headers).status_code == 404, "part of the record now"
    decide(client, wid, creator, approve=False, reason="No longer in office.")
    assert not badge(client)
    assert client.get(f"{P}/workspaces/{wid}/verification", headers=headers).json()["reason"] == "No longer in office."
    record = client.get(f"{P}/verification/{wid}", headers=creator.headers).json()
    assert [r["decision"] for r in record["reviews"]] == ["declined", "verified"] and record["waiting_files"] == []
    first = record["reviews"][1]
    assert first["checks"] == FOUND and first["files"][0]["id"] == kept and first["reviewer"] == "Owner One"
    got = client.get(f"{P}/verification/files/{kept}", headers=creator.headers)
    assert got.content == PDF and got.headers["content-disposition"].startswith("attachment") and "x-bad" not in got.headers
    for path in (f"files/{kept}", f"{wid}"):
        assert client.get(f"{P}/verification/{path}", headers=headers).status_code == 403
        assert client.get(f"{P}/verification/{path}").status_code == 401


def test_what_people_see_when_they_tap_the_badge(client, acme, creator):
    wid, headers = acme
    assert client.get(f"{P}/public/verified/acme").status_code == 404
    ask(client, wid, headers)
    upload(client, wid, creator)
    decide(client, wid, creator, public_note="Checked with the faculty office.", private_note="Ask again in June.")
    shown = client.get(f"{P}/public/verified/acme")
    assert shown.json()["checks"][0]["title"] == "Confirmed by school staff"
    assert (shown.json()["school"], shown.json()["note"]) == ("University of Lagos", "Checked with the faculty office.")
    for private in ("Secret", "0801", "June", "letter.pdf", "owner@x.com", "boss"):
        assert private not in shown.text
    client.patch(f"{P}/workspaces/{wid}", headers=headers, json={"name": "Someone Else"})
    assert client.get(f"{P}/public/verified/acme").status_code == 404


@pytest.mark.parametrize("change", [{"name": "Unilag Student Union"}, {"slug": "unilag-su"}])
def test_the_badge_does_not_follow_a_new_name_or_address(client, acme, creator, change):
    wid, headers = acme
    ask(client, wid, headers)
    upload(client, wid, creator)
    decide(client, wid, creator)
    client.patch(f"{P}/workspaces/{wid}", headers=headers, json=change)
    assert not badge(client, change.get("slug", "acme"))
    assert client.get(f"{P}/workspaces/{wid}/verification", headers=headers).json()["status"] == "changed"


def test_a_name_changed_during_the_review_is_not_approved(client, acme, creator):
    wid, headers = acme
    ask(client, wid, headers)
    upload(client, wid, creator)
    client.patch(f"{P}/workspaces/{wid}", headers=headers, json={"name": "Unilag Student Union"})
    assert decide(client, wid, creator).status_code == 409


def test_associations_cannot_verify_themselves(client, acme, creator):
    wid, headers = acme
    ask(client, wid, headers)
    upload(client, wid, creator)
    client.patch(f"{P}/workspaces/{wid}", headers=headers, json={"verification": {"status": "verified"}, "verified": True})
    owner = Phone(client, headers, pw("acme"))
    assert decide(client, wid, owner).status_code == 403
    member, _ = join(client, "acme", "m@x.com", role_of("acme", "core_member").id)
    assert ask(client, wid, member).status_code == 403
    # Nor can a reviewer who belongs to it.
    store.update_one("users", {"email": "owner@x.com"}, {"email_verified": True})
    add(client, creator, "owner@x.com")
    refused = decide(client, wid, owner)
    assert refused.status_code == 403 and "someone else" in refused.json()["detail"]
    assert upload(client, wid, owner).status_code == 403
    assert not badge(client)
