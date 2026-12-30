"""Removing members and changing their role: who may do it, what stops at once, what is kept, and ways round it."""

import pytest
from fastapi import HTTPException

from app.database import store
from app.rbac import OWNER_PERMISSIONS
from app.routers import invitations as invitation_routes, members as member_routes
from tests.helpers import pw
from tests.test_security import P, join, register, role_of, wid_of


@pytest.fixture
def acme(client):
    _, headers = register(client)
    return wid_of("acme"), headers


def me(wid, headers, client):
    return client.get(f"{P}/workspaces/{wid}/members", headers=headers)


def custom_role(client, wid, headers, name, permissions):
    r = client.post(f"{P}/workspaces/{wid}/roles", headers=headers, json={"name": name, "permissions": permissions})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def invite(client, wid, headers, email, key="core_member"):
    r = client.post(f"{P}/workspaces/{wid}/invitations", headers=headers, json={"email": email, "role_id": role_of("acme", key).id})
    assert r.status_code == 201, r.text
    return r.json()["token"]


def accept(client, token, email, path="invites"):
    body = {"full_name": "Sam Past", "password": pw("past"), **({"email": email} if path == "join" else {})}
    return client.post(f"{P}/{path}/{token}/accept", json=body)


def joined(client, wid, owner, email="past@x.com", key="secretary"):
    """Someone who accepted an invitation, with a real password and sign-in."""
    r = accept(client, invite(client, wid, owner, email, key), email)
    assert r.status_code == 200, r.text
    return r.json(), {"Authorization": "Bearer " + r.json()["access_token"]}


def remove(client, wid, headers, member_id):
    return client.delete(f"{P}/workspaces/{wid}/members/{member_id}", headers=headers)


def change(client, wid, headers, member_id, role_id):
    return client.patch(f"{P}/workspaces/{wid}/members/{member_id}", headers=headers, json={"role_id": role_id})


def names(client, wid, headers):
    return {m["email"] for m in me(wid, headers, client).json()["items"]}


# --- Access ends at once ---------------------------------------------------------------------


def test_removing_someone_ends_their_access_and_sign_ins(client, acme):
    wid, owner = acme
    data, past = joined(client, wid, owner)
    assert me(wid, past, client).status_code == 200
    r = remove(client, wid, owner, data["member_id"])
    assert r.status_code == 200 and "Sam Past was removed" in r.json()["message"]

    for path in ("members", "dues-cycles", "events", "tasks", "tasks/my", "announcements", "invitations"):
        assert client.get(f"{P}/workspaces/{wid}/{path}", headers=past).status_code == 403, path
    assert client.get(f"{P}/workspaces/slug/acme/overview", headers=past).status_code == 403
    assert client.get(f"{P}/auth/me", headers=past).json()["workspaces"] == []
    assert client.post(f"{P}/auth/refresh-token", json={"refresh_token": data["refresh_token"]}).status_code == 401
    assert client.post(f"{P}/auth/login", json={"email": "past@x.com", "password": pw("past"), "workspace_slug": "acme"}).status_code == 401
    assert "past@x.com" not in names(client, wid, owner)
    assert "past@x.com" not in client.get(f"{P}/workspaces/{wid}/members/export", headers=owner).text
    assert remove(client, wid, owner, data["member_id"]).status_code == 404


def test_their_other_workspaces_still_work(client, acme):
    wid, owner = acme
    register(client, "beta", "past@x.com", password=pw("past"))
    data, past = joined(client, wid, owner)
    assert remove(client, wid, owner, data["member_id"]).status_code == 200
    assert [w["workspace_slug"] for w in client.get(f"{P}/auth/me", headers=past).json()["workspaces"]] == ["beta"]
    r = client.post(f"{P}/auth/login", json={"email": "past@x.com", "password": pw("past")})
    assert r.status_code == 200 and r.json()["workspace_slug"] == "beta"


# --- Ways back in ----------------------------------------------------------------------------


def test_old_member_records_do_not_bring_them_back(client, acme):
    wid, owner = acme
    client.post(f"{P}/workspaces/{wid}/members", headers=owner, json={"full_name": "Old Hand", "email": "old@x.com"})
    store.update_many("members", {"email": "old@x.com"}, {"email": " Old@X.com "})
    member = next(m for m in me(wid, owner, client).json()["items"] if m["email"] == "old@x.com")
    assert remove(client, wid, owner, member["id"]).status_code == 200
    store.delete_one("workspace_members", {"id": member["id"]})  # even if only the old record were left
    client.get(f"{P}/workspaces/slug/acme/overview", headers=owner)
    client.post(f"{P}/auth/login", json={"email": "old@x.com", "password": "x", "workspace_slug": "acme"})
    assert names(client, wid, owner) == {"owner@x.com"}


def test_pending_invitations_and_join_links_stop(client, acme, payments_off):
    wid, owner = acme
    data, past = joined(client, wid, owner)
    to_them = invite(client, wid, owner, "past@x.com", "secretary")
    from_them = invite(client, wid, past, "second-account@x.com", "secretary")
    unrelated = invite(client, wid, owner, "fresher@x.com", "owner")  # never shown to them
    link = client.post(f"{P}/workspaces/{wid}/invite-links", headers=owner, json={"role_id": role_of("acme", "secretary").id}).json()["token"]

    r = remove(client, wid, owner, data["member_id"])
    assert "2 pending invitations and 1 join link stopped working" in r.json()["message"]
    assert accept(client, to_them, "past@x.com").status_code == 404
    assert accept(client, from_them, "second-account@x.com").status_code == 404
    assert accept(client, link, "second-account@x.com", "join").status_code == 404
    assert accept(client, unrelated, "fresher@x.com").status_code == 200


def test_a_kept_join_link_does_not_let_them_back(client, acme):
    wid, owner = acme
    data, _ = joined(client, wid, owner, key="core_member")
    link = client.post(f"{P}/workspaces/{wid}/invite-links", headers=owner, json={"role_id": role_of("acme", "core_member").id}).json()["token"]
    assert remove(client, wid, owner, data["member_id"]).status_code == 200
    r = accept(client, link, "past@x.com", "join")
    assert r.status_code == 403 and "Ask an officer" in r.json()["detail"]
    assert accept(client, link, "fresher@x.com", "join").status_code == 200  # an ordinary member can't see links, so it stays on


def test_an_invitation_cancelled_while_its_email_is_sending_stays_cancelled(client, acme, monkeypatch):
    wid, owner = acme

    def cancelled_meanwhile(db, *, invitation, **_):
        db.update_one("invitations", {"id": invitation.id}, {"status": "cancelled"})
        raise RuntimeError("mail server down")

    monkeypatch.setattr(invitation_routes, "_send_workspace_invitation_email", cancelled_meanwhile)
    token = invite(client, wid, owner, "pal@x.com")
    saved = store.find_one("invitations", {"token": token})
    assert (saved.status, saved.email_delivery_status) == ("cancelled", "failed")


@pytest.mark.parametrize("how", ["invitation", "added by hand"])
def test_they_can_come_back_when_asked(client, acme, how):
    wid, owner = acme
    data, past = joined(client, wid, owner)
    remove(client, wid, owner, data["member_id"])
    if how == "invitation":
        r = accept(client, invite(client, wid, owner, "past@x.com"), "past@x.com")
        assert r.status_code == 200, r.text
        assert r.json()["role_key"] == "core_member"  # the new role, not the old one
    else:
        r = client.post(f"{P}/workspaces/{wid}/members", headers=owner, json={"full_name": "Sam Past", "email": "past@x.com"})
        assert r.status_code == 200, r.text
    assert me(wid, past, client).status_code == 200
    assert store.count("workspace_members", {"workspace_id": wid}) == 2
    assert {m["id"] for m in me(wid, owner, client).json()["items"]} >= {data["member_id"]}  # same record, same history
    assert remove(client, wid, owner, data["member_id"]).status_code == 200  # and can be removed again


# --- Records are kept ------------------------------------------------------------------------


def test_dues_payments_attendance_and_tasks_are_kept(client, acme):
    wid, owner = acme
    base = f"{P}/workspaces/{wid}"
    data, _ = joined(client, wid, owner)
    other, _ = joined(client, wid, owner, "unpaid@x.com", "core_member")
    cycle = client.post(f"{base}/dues-cycles", headers=owner, json={"name": "2026", "amount": 1000}).json()["id"]
    r = client.post(f"{base}/dues-cycles/{cycle}/payments/manual", headers=owner,
                    json={"member_id": data["member_id"], "method": "cash", "mark_paid": True})
    assert r.status_code == 201, r.text
    task = client.post(f"{base}/tasks", headers=owner, json={"title": "Hand over", "assigned_to_member_id": data["member_id"]}).json()
    store.insert("event_attendees", {"workspace_id": wid, "event_id": 1, "full_name": "Sam Past", "email": "past@x.com", "checked_in": True})
    before = {name: store.count(name, {"workspace_id": wid}) for name in ("dues_payments", "event_attendees", "tasks")}

    remove(client, wid, owner, data["member_id"])
    remove(client, wid, owner, other["member_id"])
    assert {name: store.count(name, {"workspace_id": wid}) for name in before} == before
    payment = client.get(f"{base}/dues-payments", headers=owner).json()["items"][0]
    assert (payment["member_name"], payment["status"]) == ("Sam Past", "paid")

    summary = client.get(f"{base}/dues-cycles/summary", headers=owner).json()
    row = summary["cycles"][0]
    assert summary["member_count"] == 1
    assert (row["paid_members"], row["collected"], row["expected"]) == (1, 1000, 2000)  # the owner, and the one who paid
    roster = client.get(f"{base}/dues-cycles/{cycle}/roster", headers=owner).json()
    assert {(p["full_name"], p["status"], p["is_former"]) for p in roster["items"]} == {("Owner One", "unpaid", False), ("Sam Past", "paid", True)}
    assert roster["counts"] == {"all": 2, "paid": 1, "pending": 0, "unpaid": 1}

    # Editing their old task still works, but nobody can give them a new one.
    r = client.patch(f"{base}/tasks/{task['id']}", headers=owner, json={"status": "done", "assigned_to_member_id": data["member_id"]})
    assert r.status_code == 200 and r.json()["assigned_to_name"] == "Sam Past"
    assert client.post(f"{base}/tasks", headers=owner, json={"title": "New", "assigned_to_member_id": data["member_id"]}).status_code == 404


# --- Who may do it ---------------------------------------------------------------------------


def test_only_people_with_the_permission_can_remove_or_change_roles(client, acme):
    wid, owner = acme
    target, _ = joined(client, wid, owner, key="core_member")
    for email, key in (("sec@x.com", "secretary"), ("core@x.com", "core_member")):
        headers, _ = join(client, "acme", email, role_of("acme", key).id)
        assert remove(client, wid, headers, target["member_id"]).status_code == 403
        assert change(client, wid, headers, target["member_id"], role_of("acme", "core_member").id).status_code == 403
        assert not any(m["can_remove"] or m["can_change_role"] for m in me(wid, headers, client).json()["items"])


def test_nobody_can_touch_or_hand_out_a_stronger_role(client, acme):
    wid, owner = acme
    core = list(role_of("acme", "core_member").permissions)
    hr_role = custom_role(client, wid, owner, "HR", core + ["members.edit", "members.remove"])
    hr, hr_member = join(client, "acme", "hr@x.com", hr_role)
    _, secretary = join(client, "acme", "sec@x.com", role_of("acme", "secretary").id)
    _, ordinary = join(client, "acme", "core@x.com", role_of("acme", "core_member").id)
    boss = store.find_one("workspace_members", {"workspace_id": wid, "role_id": role_of("acme", "owner").id})

    for stronger in (boss, secretary):
        assert remove(client, wid, hr, stronger.id).status_code == 403
        assert change(client, wid, hr, stronger.id, role_of("acme", "core_member").id).status_code == 403
    assert change(client, wid, hr, ordinary.id, role_of("acme", "owner").id).status_code == 403
    assert change(client, wid, hr, hr_member.id, role_of("acme", "owner").id).status_code in (403, 409)
    allowed = {m["id"] for m in me(wid, hr, client).json()["items"] if m["can_remove"] and m["can_change_role"]}
    assert allowed == {ordinary.id}
    assert change(client, wid, hr, ordinary.id, hr_role).status_code == 200
    assert remove(client, wid, hr, ordinary.id).status_code == 200


def test_another_associations_members_and_roles_are_out_of_reach(client, acme):
    wid, owner = acme
    data, _ = joined(client, wid, owner)
    _, stranger = register(client, "beta", "beta@x.com")
    beta = wid_of("beta")
    assert remove(client, wid, stranger, data["member_id"]).status_code == 403
    assert remove(client, beta, stranger, data["member_id"]).status_code == 404
    assert change(client, beta, stranger, data["member_id"], role_of("beta", "core_member").id).status_code == 404
    assert change(client, wid, owner, data["member_id"], role_of("beta", "owner").id).status_code == 404
    assert store.find_by_id("workspace_members", data["member_id"]).status == "active"


def test_the_last_owner_stays(client, acme, payments_closed):
    wid, owner = acme
    boss = store.find_one("workspace_members", {"workspace_id": wid})
    # Someone with every permission, but not the owner role.
    deputy, deputy_member = join(client, "acme", "vp@x.com", custom_role(client, wid, owner, "Deputy", OWNER_PERMISSIONS))
    assert remove(client, wid, owner, boss.id).status_code == 409  # not themselves
    for r in (remove(client, wid, deputy, boss.id), change(client, wid, deputy, boss.id, role_of("acme", "core_member").id)):
        assert r.status_code == 409 and "at least one owner" in r.json()["detail"]
    assert me(wid, owner, client).status_code == 200

    # With a second owner, the first can go, and the workspace's named owner moves on too.
    assert change(client, wid, owner, deputy_member.id, role_of("acme", "owner").id).status_code == 200
    assert remove(client, wid, deputy, boss.id).status_code == 200
    assert store.find_by_id("workspaces", wid).owner_user_id == deputy_member.user_id
    assert me(wid, owner, client).status_code == 403


def test_a_role_cannot_be_passed_to_someone_who_was_removed(client, acme):
    """Handing the owner role to a removed member would leave nobody in charge."""
    wid, owner = acme
    boss = store.find_one("workspace_members", {"workspace_id": wid})
    data, _ = joined(client, wid, owner)
    remove(client, wid, owner, data["member_id"])
    r = client.post(f"{P}/workspaces/{wid}/members/{boss.id}/transfer-role", headers=owner, json={
        "target_member_id": data["member_id"], "role_id": role_of("acme", "owner").id, "outgoing_member_role_id": role_of("acme", "core_member").id})
    assert r.status_code == 404
    assert change(client, wid, owner, data["member_id"], role_of("acme", "core_member").id).status_code == 404


def test_changing_a_role_takes_effect_at_once(client, acme):
    wid, owner = acme
    data, past = joined(client, wid, owner)
    kept = invite(client, wid, past, "second-account@x.com", "secretary")
    r = change(client, wid, owner, data["member_id"], role_of("acme", "core_member").id)
    assert r.status_code == 200 and "Sam Past is now Core Member. 1 pending invitation stopped working." == r.json()["message"]
    assert client.get(f"{P}/workspaces/{wid}/invitations", headers=past).status_code == 403
    assert me(wid, past, client).status_code == 200
    assert accept(client, kept, "second-account@x.com").status_code == 404
    assert store.find_by_id("workspace_members", data["member_id"]).is_general_member is True


def test_a_removed_member_cannot_start_an_online_payment(client, acme, monkeypatch):
    from app.routers import public_dues

    wid, owner = acme
    data, _ = joined(client, wid, owner)
    cycle = client.post(f"{P}/workspaces/{wid}/dues-cycles", headers=owner, json={"name": "2026", "amount": 1000}).json()["id"]
    monkeypatch.setattr(public_dues, "ready_account", lambda *_: object())
    remove(client, wid, owner, data["member_id"])
    url = next(r.path for r in public_dues.router.routes if r.path.endswith("checkout") or "POST" in r.methods)
    r = client.post(P + url.format(workspace_slug="acme", cycle_id=cycle), json={"email": "past@x.com"})
    assert r.status_code == 404 and "member list" in r.json()["detail"]


def test_two_owners_removing_each_other_at_once_leaves_one(client, acme):
    wid, owner = acme
    first = store.find_one("workspace_members", {"workspace_id": wid})
    _, second = join(client, "acme", "vp@x.com", role_of("acme", "owner").id)
    # The second owner's request was let in, then the first owner removed them before it finished.
    assert remove(client, wid, owner, second.id).status_code == 200
    with pytest.raises(HTTPException) as refused:
        member_routes._update_keeping_an_owner(store, second, first, role_of("acme", "owner"), {"status": "removed"})
    assert refused.value.status_code == 409
    assert me(wid, owner, client).status_code == 200


# --- Invitations and links kept from a stronger role -----------------------------------------


@pytest.fixture
def payments_off(monkeypatch):
    """Handing out the owner role is simplest before online payments are set up."""
    monkeypatch.delenv("PAYSTACK_SECRET_KEY", raising=False)


def make_link(client, wid, headers, role_id):
    r = client.post(f"{P}/workspaces/{wid}/invite-links", headers=headers, json={"role_id": role_id})
    assert r.status_code == 201, r.text
    return r.json()["token"]


def transfer(client, wid, headers, member_id, **body):
    return client.post(f"{P}/workspaces/{wid}/members/{member_id}/transfer-role", headers=headers, json=body)


@pytest.mark.parametrize("how", ["change role", "transfer role"])
def test_a_weaker_role_stops_stronger_invitations_and_links(client, acme, how, payments_off):
    """An owner made Secretary can still invite, but must not get back in as an owner with something they copied."""
    wid, owner = acme
    past, past_member = join(client, "acme", "past@x.com", role_of("acme", "owner").id)
    _, other = join(client, "acme", "other@x.com", role_of("acme", "core_member").id)
    secretary = role_of("acme", "secretary").id
    link = make_link(client, wid, past, role_of("acme", "owner").id)
    from_them = invite(client, wid, past, "second@x.com", "owner")
    from_someone_else = invite(client, wid, owner, "third@x.com", "owner")  # they could read this one too
    kept_link = make_link(client, wid, past, secretary)
    kept = invite(client, wid, past, "fourth@x.com", "secretary")

    if how == "change role":
        r = change(client, wid, owner, past_member.id, secretary)
    else:
        r = transfer(client, wid, owner, past_member.id, target_member_id=other.id,
                     role_id=role_of("acme", "owner").id, outgoing_member_role_id=secretary)
    assert r.status_code == 200, r.text
    assert accept(client, link, "second@x.com", "join").status_code == 404
    assert accept(client, from_them, "second@x.com").status_code == 404
    assert accept(client, from_someone_else, "third@x.com").status_code == 404
    assert accept(client, kept_link, "fifth@x.com", "join").status_code == 200
    assert accept(client, kept, "fourth@x.com").status_code == 200
    assert "2 pending invitations and 1 join link stopped working." in r.json()["message"]


def test_transferring_to_a_role_that_cannot_invite_stops_what_they_sent(client, acme, payments_off):
    wid, owner = acme
    past, past_member = join(client, "acme", "past@x.com", role_of("acme", "secretary").id)
    _, other = join(client, "acme", "other@x.com", role_of("acme", "core_member").id)
    sent = invite(client, wid, past, "second@x.com")
    unrelated = invite(client, wid, owner, "fresher@x.com", "owner")  # never shown to them
    link = make_link(client, wid, past, role_of("acme", "core_member").id)
    r = transfer(client, wid, owner, past_member.id, target_member_id=other.id,
                 role_id=role_of("acme", "secretary").id, outgoing_member_role_id=role_of("acme", "core_member").id)
    assert r.json()["message"] == "Role transferred. 1 pending invitation and 1 join link stopped working."
    assert accept(client, sent, "second@x.com").status_code == 404
    assert accept(client, link, "second@x.com", "join").status_code == 404
    assert accept(client, unrelated, "fresher@x.com").status_code == 200


def test_receiving_a_weaker_role_in_a_transfer_stops_stronger_links(client, acme, payments_off):
    wid, owner = acme
    past, past_member = join(client, "acme", "past@x.com", role_of("acme", "owner").id)
    _, secretary = join(client, "acme", "sec@x.com", role_of("acme", "secretary").id)
    link = make_link(client, wid, past, role_of("acme", "owner").id)
    r = transfer(client, wid, owner, secretary.id, target_member_id=past_member.id, role_id=role_of("acme", "secretary").id)
    assert r.json()["message"] == "Role transferred. 1 join link stopped working."
    assert accept(client, link, "second@x.com", "join").status_code == 404


def test_a_stronger_role_stops_nothing(client, acme, payments_off):
    wid, owner = acme
    _, member = join(client, "acme", "sec@x.com", role_of("acme", "secretary").id)
    core = list(role_of("acme", "secretary").permissions)
    stronger = custom_role(client, wid, owner, "Vice", core + ["members.edit"])
    link = make_link(client, wid, owner, role_of("acme", "owner").id)
    r = change(client, wid, owner, member.id, stronger)
    assert r.json()["message"].endswith("is now Vice.")
    assert accept(client, link, "new@x.com", "join").status_code == 200


def test_other_workspaces_links_are_left_alone(client, acme, payments_off):
    wid, owner = acme
    _, beta_owner = register(client, "beta", "beta@x.com")
    beta_link = make_link(client, wid_of("beta"), beta_owner, role_of("beta", "owner").id)
    _, past_member = join(client, "acme", "past@x.com", role_of("acme", "owner").id)
    assert change(client, wid, owner, past_member.id, role_of("acme", "secretary").id).status_code == 200
    assert accept(client, beta_link, "new@x.com", "join").status_code == 200


@pytest.mark.parametrize("how", ["removed", "can no longer invite", "transferred"])
def test_losing_invites_stops_invitations_they_could_have_copied(client, acme, how, payments_off):
    """An owner copies another owner's invitation links, then loses access."""
    wid, owner = acme
    past, past_member = join(client, "acme", "past@x.com", role_of("acme", "owner").id)
    _, other = join(client, "acme", "other@x.com", role_of("acme", "core_member").id)
    core = role_of("acme", "core_member").id
    for email, key in (("a@x.com", "owner"), ("b@x.com", "core_member")):
        invite(client, wid, owner, email, key)
    copied = {i["email"]: i["token"] for i in client.get(f"{P}/workspaces/{wid}/invitations", headers=past).json()["items"]}
    assert len(copied) == 2 and all(copied.values())
    if how == "removed":
        r = remove(client, wid, owner, past_member.id)
    elif how == "transferred":
        r = transfer(client, wid, owner, past_member.id, target_member_id=other.id,
                     role_id=role_of("acme", "owner").id, outgoing_member_role_id=core)
    else:
        r = change(client, wid, owner, past_member.id, core)
    assert r.status_code == 200, r.text
    for email, token in copied.items():
        assert accept(client, token, email).status_code == 404
    assert "2 pending invitations stopped working." in r.json()["message"]


def test_invitations_they_were_never_shown_keep_working(client, acme, payments_off):
    wid, owner = acme
    past, past_member = join(client, "acme", "sec@x.com", role_of("acme", "secretary").id)
    token = invite(client, wid, owner, "a@x.com", "owner")
    assert client.get(f"{P}/workspaces/{wid}/invitations", headers=past).json()["items"][0]["token"] is None
    assert remove(client, wid, owner, past_member.id).status_code == 200
    assert accept(client, token, "a@x.com").status_code == 200


def test_removing_someone_who_could_not_invite_stops_nothing_others_sent(client, acme):
    wid, owner = acme
    _, member = join(client, "acme", "core@x.com", role_of("acme", "core_member").id)
    token = invite(client, wid, owner, "sec@x.com", "secretary")
    assert remove(client, wid, owner, member.id).status_code == 200
    assert accept(client, token, "sec@x.com").status_code == 200


def edit_role(client, wid, headers, role_id, permissions):
    r = client.patch(f"{P}/workspaces/{wid}/roles/{role_id}", headers=headers, json={"permissions": permissions})
    assert r.status_code == 200, r.text


@pytest.fixture
def vice(client, acme):
    """Someone in a custom role, another role just as strong, and what that role's holders could copy."""
    wid, owner = acme
    base = list(role_of("acme", "secretary").permissions)
    role, twin = (custom_role(client, wid, owner, name, base + ["members.edit"]) for name in ("Vice", "Twin"))
    headers, _ = join(client, "acme", "vice@x.com", role)
    return base, role, twin, headers


def test_taking_permissions_from_a_role_stops_stronger_invitations_and_links(client, acme, vice):
    wid, owner = acme
    base, role, twin, headers = vice
    link = make_link(client, wid, headers, twin)
    r = client.post(f"{P}/workspaces/{wid}/invitations", headers=owner, json={"email": "a@x.com", "role_id": twin})
    own_role_link = make_link(client, wid, headers, role)
    kept_link = make_link(client, wid, headers, role_of("acme", "secretary").id)
    edit_role(client, wid, owner, role, base)
    assert accept(client, link, "b@x.com", "join").status_code == 404
    assert accept(client, r.json()["token"], "a@x.com").status_code == 404
    assert accept(client, own_role_link, "c@x.com", "join").status_code == 200  # gives the role as it is now
    assert accept(client, kept_link, "d@x.com", "join").status_code == 200


def test_taking_invites_from_a_role_stops_what_its_holders_sent(client, acme, vice, payments_off):
    wid, owner = acme
    base, role, _, headers = vice
    sent = invite(client, wid, headers, "a@x.com")
    unrelated = invite(client, wid, owner, "fresher@x.com", "owner")  # never shown to them
    link = make_link(client, wid, headers, role_of("acme", "core_member").id)
    edit_role(client, wid, owner, role, [p for p in base if p != "members.invite"])
    assert accept(client, sent, "a@x.com").status_code == 404
    assert accept(client, link, "b@x.com", "join").status_code == 404
    assert accept(client, unrelated, "fresher@x.com").status_code == 200


@pytest.mark.parametrize("change_made", ["nobody has it", "permission added", "renamed"])
def test_other_role_edits_stop_nothing(client, acme, vice, change_made):
    wid, owner = acme
    base, role, twin, _ = vice
    link = make_link(client, wid, owner, twin)
    if change_made == "nobody has it":
        store.update_many("workspace_members", {"role_id": role}, {"status": "removed"})
        edit_role(client, wid, owner, role, base)
    elif change_made == "permission added":
        edit_role(client, wid, owner, role, base + ["members.edit", "events.manage"])
    else:
        assert client.patch(f"{P}/workspaces/{wid}/roles/{role}", headers=owner, json={"name": "Deputy"}).status_code == 200
    assert accept(client, link, "b@x.com", "join").status_code == 200
