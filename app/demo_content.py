"""What the shared demo shows, and the daily pass that keeps it looking current.

Everything here is matched by a natural key (email, address, title), so running it again never
duplicates anything. Only the demo's own records are touched: whatever visitors add is left alone.
"""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from pymongo import ReturnDocument

from .database import MongoStore
from .utils.urls import app_base_url, event_path

logger = logging.getLogger(__name__)

# Bump when the content below changes, so an existing demo picks it up on its next visit.
CONTENT_VERSION = 2

# (name, level, dues: paid / pending / unpaid)
PEOPLE = [
    ("Chidinma Eze", "200 Level", "paid"), ("Ibrahim Musa", "300 Level", "paid"), ("Zainab Lawal", "400 Level", "paid"),
    ("Emeka Nwosu", "500 Level", "paid"), ("Bukola Ajayi", "100 Level", "unpaid"), ("Samuel Etim", "300 Level", "paid"),
    ("Halima Sani", "200 Level", "pending"), ("Tobi Akinwale", "400 Level", "paid"), ("Ngozi Obi", "500 Level", "paid"),
    ("Yusuf Abdullahi", "100 Level", "paid"), ("Kemi Fashola", "200 Level", "paid"), ("Uche Okafor", "300 Level", "unpaid"),
    ("Blessing Edet", "400 Level", "paid"), ("Segun Balogun", "100 Level", "pending"), ("Mariam Suleiman", "500 Level", "paid"),
    ("Ifeanyi Umeh", "200 Level", "paid"), ("Esther Oladipo", "300 Level", "unpaid"),
]

# address: (title, kind, days from today, time, venue, description, capacity, RSVPs, days ago it was created)
EVENTS = {
    "efc-freshers-welcome": ("Freshers' Welcome Evening", "social", -24, "17:00", "Faculty Quadrangle",
        "Music, food and a proper introduction to the council for everyone in 100 Level.", 200, 22, 46),
    "efc-engineering-week-town-hall": ("Engineering Week Town Hall", "town_hall", -4, "16:00", "ETF Lecture Theatre",
        "Leadership briefing for Engineering Week with open questions from class reps.", 250, 7, 20),
    "efc-open-help-desk": ("Engineering Week Open Help Desk", "general", 0, "", "Faculty Foyer",  # no time: on all day
        "Drop in to register, pick up your tag, or ask anything about the week. No appointment needed.", 120, 14, 6),
    "efc-treasury-welfare-review": ("Treasury and Welfare Review", "review", 5, "18:00", "Council Chamber",
        "Mid-session review of dues, welfare disbursements, and sponsor commitments.", 80, 5, 9),
    "efc-build-night-hackathon": ("Build Night: 12-Hour Hackathon", "academic", 9, "18:00", "Innovation Lab, Block C",
        "Form a team of up to four and build something useful for campus before sunrise. Mentors, dinner and prizes included.", 60, 19, 4),
    "efc-career-fair": ("Engineering Career Fair", "professional", 16, "10:00", "Main Auditorium",
        "Meet recruiters from energy, software and manufacturing companies. Bring printed copies of your CV.", 400, 23, 3),
    "efc-dinner-awards": ("Dinner and Awards Night", "social", 30, "19:00", "University Conference Centre",
        "An evening to celebrate the session's best projects, volunteers and class reps.", 150, 11, 2),
}

# title: (body, status, pinned, days ago, audience, channels)
ANNOUNCEMENTS = {
    "Engineering Week starts soon: here's the plan": (
        "The full timetable is ready. Highlights are Build Night, the Career Fair and the Dinner and Awards Night.\n\n"
        "RSVP on each event's page so we can plan seats and food. Volunteers, please choose a shift before the readiness review.",
        "published", True, 0, "all_members", ["in_app", "email"]),
    "Leadership levy: three weeks left": (
        "The 2026 Leadership Levy is ₦3,500 and closes in three weeks. It pays for Engineering Week, welfare support and the student lab fund.\n\n"
        "Already paid by transfer? Send your receipt to the Treasurer and it will be confirmed within a day.",
        "published", False, 1, "dues_defaulters", ["in_app", "email"]),
    "Treasury review moved to Chamber B": (
        "Please note the venue change for the treasury and welfare review. The date and time stay the same.",
        "published", False, 2, "all_members", ["in_app"]),
    "Volunteers needed for registration and ushering": (
        "We have 23 sign-ups but only 12 chosen shifts. If you can spare two hours, talk to Amina Bello or stop by the help desk.",
        "published", False, 4, "general_members", ["in_app"]),
    "Engineering Week sponsor deck is live": (
        "The new sponsor deck is ready to share. If you know a company that might support us, send them the Engineering Week Fund link.",
        "published", False, 7, "all_members", ["in_app", "email"]),
    "Reminder: bring your ID to the Career Fair": (
        "Security will check student IDs at the Main Auditorium entrance. Doors open at 9:30 am.",
        "scheduled", False, -12, "all_members", ["in_app", "email"]),
    "Call for awards night nominations": (
        "Who made this session better? Nominate a classmate for Best Project, Volunteer of the Year or Class Rep of the Year.",
        "draft", False, 0, "all_members", ["in_app"]),
}

# title: (kind, days from today, time, venue, agenda)
MEETINGS = {
    "Engineering Week Readiness Review": ("executive", 3, "18:00", "Dean's Board Room",
        ["Sponsor pipeline", "Volunteer rota", "Hall inspection report", "Final timetable"]),
    "Mid-Session General Meeting": ("general", 12, "16:00", "ETF Lecture Theatre",
        ["President's update", "Financial report", "Open questions", "Any other business"]),
    # Held already, with no minutes yet: a place to try the AI draft.
    "Volunteer Leads Check-in": ("committee", -2, "13:00", "Faculty Foyer",
        ["Sign-ups so far", "Shift gaps", "Briefing on Sunday"]),
}

# Tasks the planning meeting produced (created by the seed): days until due, status.
MEETING_TASKS = {
    "Send revised sponsor pack and escalation tracker": (2, "in_progress"),
    "Publish volunteer rota draft and confirm final assignments": (3, "todo"),
    "Negotiate final refreshment vendor pricing and service window": (4, "in_progress"),
    "Issue facilities request letter for hall inspection": (-2, "done"),
    "Publish master timetable and second volunteer call": (1, "todo"),
}
# title: (description, assignee's place in the member list, days until due, priority, status)
TASKS = {
    "Confirm two judges for Build Night": ("One from industry, one from the faculty.", 4, 6, "high", "todo"),
    "Print name tags for the Career Fair": ("Use the RSVP list. Print 30 spares.", 6, 14, "low", "todo"),
    "Reconcile bank transfers with the levy list": ("Match each receipt to a member and confirm it.", 2, 5, "high", "in_progress"),
    "Collect quotes for the awards plaques": ("Three quotes are in; the cheapest reliable one won.", 3, -3, "medium", "done"),
}

PAST_CYCLE = "2025 Faculty Dues"
LAB_FUND = "efc-student-lab-fund"
LAB_GIFTS = [("Halogen Energy", 150_000, 18), ("Class of 2009", 85_000, 12), ("Dr. Funmi Adewale", 50_000, 8), ("Parents' Forum", 25_000, 5)]


def _insert_many(db: MongoStore, collection: str, docs: list[dict]) -> list[dict]:
    """Insert together: one at a time costs two trips to the database each, which adds up to many seconds."""
    if not docs:
        return []
    ids = [db.next_id(collection)]
    if len(docs) > 1:
        extra = len(docs) - 1
        last = db.collection("counters").find_one_and_update(
            {"_id": collection}, {"$inc": {"seq": extra}}, return_document=ReturnDocument.AFTER
        )["seq"]
        ids += range(int(last) - extra + 1, int(last) + 1)
    now = datetime.utcnow()
    docs = [{"created_at": now, **doc, "id": item_id} for doc, item_id in zip(docs, ids)]
    db.collection(collection).insert_many([dict(doc) for doc in docs])
    return docs


def _missing(db: MongoStore, collection: str, scope: dict, field: str, wanted) -> set:
    return set(wanted) - set(db.collection(collection).distinct(field, {**scope, field: {"$in": list(wanted)}}))


def _email(name: str) -> str:
    return f"{name.lower().replace(' ', '.')}@efc-demo.local"


def _add_people(db: MongoStore, wid: int, core_role_id: int, now: datetime) -> None:
    emails = {_email(name): (index, name, level, dues) for index, (name, level, dues) in enumerate(PEOPLE)}
    new_users = _missing(db, "users", {}, "email", emails)
    _insert_many(db, "users", [
        {"full_name": emails[email][1], "email": email, "phone": f"+2348020000{emails[email][0]:03}", "password_hash": None, "email_verified": True}
        for email in sorted(new_users)
    ])
    users = {user.id: user for user in db.find_many("users", {"email": {"$in": list(emails)}})}
    joined = {user_id: emails[user.email] for user_id, user in users.items()}
    new_members = _missing(db, "workspace_members", {"workspace_id": wid}, "user_id", users)
    _insert_many(db, "workspace_members", [
        {
            "workspace_id": wid, "user_id": user_id, "role_id": core_role_id, "level": joined[user_id][2],
            "dues_status": "paid" if joined[user_id][3] == "paid" else "defaulter", "is_general_member": True,
            "status": "active", "is_demo": True, "joined_at": now - timedelta(days=26 - joined[user_id][0]),
        }
        for user_id in sorted(new_members)
    ])
    new_records = _missing(db, "members", {"workspace_id": wid}, "email", emails)
    _insert_many(db, "members", [
        {
            "workspace_id": wid, "full_name": emails[email][1], "email": email, "role": "Core Member", "level": emails[email][2],
            "dues_status": "paid" if emails[email][3] == "paid" else "defaulter",
        }
        for email in sorted(new_records)
    ])


def _people(db: MongoStore, wid: int) -> list[dict]:
    """The demo's own members in a fixed order: the seven officers, then everyone else."""
    memberships = db.find_many("workspace_members", {"workspace_id": wid, "is_demo": True, "status": "active"}, sort=[("id", 1)])
    users = db.find_by_ids("users", [member.user_id for member in memberships])
    people = [
        {"member_id": member.id, "user_id": member.user_id, "name": users[member.user_id].full_name, "email": users[member.user_id].email}
        for member in memberships
        if member.user_id in users and str(users[member.user_id].email).endswith(".local")
    ]
    place = {_email(name): index for index, (name, _level, _dues) in enumerate(PEOPLE)}
    return sorted(people, key=lambda person: place.get(person["email"], -1))


def _add_dues(db: MongoStore, wid: int, cycle_id: int, people: list[dict], now: datetime) -> None:
    dues = {_email(name): status for name, _level, status in PEOPLE}
    wanted = {}
    for person in people:
        status = dues.get(person["email"])
        if status in {"paid", "pending"}:
            wanted[f"EFC-DUES-{person['member_id']}"] = (cycle_id, 3500, person, status)
    past = db.find_one("dues_cycles", {"workspace_id": wid, "name": PAST_CYCLE})
    if past is None:
        # Dated well back: the newest cycle is the one members are measured against.
        past = db.insert("dues_cycles", {
            "workspace_id": wid, "name": PAST_CYCLE, "amount": 2500, "created_at": now - timedelta(days=300),
            "deadline": (now - timedelta(days=240)).strftime("%Y-%m-%d"),
        })
    for person in people[:20]:
        wanted[f"EFC-PAST-{person['member_id']}"] = (past["id"], 2500, person, "paid")
    _insert_many(db, "dues_payments", [
        {
            "workspace_id": wid, "cycle_id": cycle, "member_id": person["member_id"], "amount": amount, "method": "manual",
            "gateway_ref": ref, "status": status, "confirmed_by_user_id": people[0]["user_id"] if status == "paid" else None,
            "confirmed_at": now if status == "paid" else None,
            **({"created_at": now - timedelta(days=245)} if ref.startswith("EFC-PAST") else {}),
        }
        for ref in sorted(_missing(db, "dues_payments", {}, "gateway_ref", wanted))
        for cycle, amount, person, status in [wanted[ref]]
    ])


def _add_events(db: MongoStore, wid: int, people: list[dict], now: datetime) -> None:
    new = _missing(db, "events", {"workspace_id": wid}, "slug", EVENTS)
    _insert_many(db, "events", [
        {
            "workspace_id": wid, "slug": slug, "title": title, "event_type": kind, "starts_at": "", "venue": venue, "description": text,
            "rsvp_enabled": True, "capacity": capacity, "thumbnail_url": None, "rsvp_count": 0, "created_by_user_id": people[0]["user_id"],
        }
        for slug, (title, kind, _day, _time, venue, text, capacity, _rsvps, _made) in EVENTS.items()
        if slug in new
    ])
    guests = []
    for event in db.find_many("events", {"workspace_id": wid, "slug": {"$in": sorted(new)}}):
        day, rsvps = EVENTS[event.slug][2], EVENTS[event.slug][7]
        for index, person in enumerate(people[:rsvps]):
            came = day < 0 and index % 6 != 5
            guests.append({
                "event_id": event.id, "workspace_id": wid, "member_id": person["member_id"], "full_name": person["name"], "email": person["email"],
                "status": "checked_in" if came else "registered", "rsvp_at": now - timedelta(days=max(1, 2 - day), hours=index),
                "checked_in_at": now + timedelta(days=day, minutes=index) if came else None,
            })
    _insert_many(db, "event_attendees", guests)
    totals = {row["_id"]: row["n"] for row in db.collection("event_attendees").aggregate(
        [{"$match": {"workspace_id": wid}}, {"$group": {"_id": "$event_id", "n": {"$sum": 1}}}])}
    _write(db, "events", [({"id": event.id}, {"rsvp_count": totals.get(event.id, 0)}) for event in db.find_many("events", {"workspace_id": wid})])


def _add_the_rest(db: MongoStore, wid: int, slug: str, people: list[dict], now: datetime) -> None:
    owner, secretary = people[0]["user_id"], people[1]["user_id"]
    new = _missing(db, "announcements", {"workspace_id": wid}, "title", ANNOUNCEMENTS)
    _insert_many(db, "announcements", [
        {"workspace_id": wid, "title": title, "target_role_ids": [], "target_levels": [], "archived_at": None}
        for title in ANNOUNCEMENTS if title in new
    ])

    new = _missing(db, "meetings", {"workspace_id": wid}, "title", MEETINGS)
    _insert_many(db, "meetings", [
        {
            "workspace_id": wid, "title": title, "meeting_type": kind, "scheduled_for": "", "venue": venue, "virtual_link": None, "agenda": agenda,
            "quorum_threshold": 5, "status": "scheduled", "transcript": None, "attendee_count": 0, "created_by_user_id": secretary,
        }
        for title, (kind, _day, _time, venue, agenda) in MEETINGS.items() if title in new
    ])

    new = _missing(db, "tasks", {"workspace_id": wid}, "title", TASKS)
    _insert_many(db, "tasks", [
        {
            "workspace_id": wid, "title": title, "description": text, "assigned_to_member_id": people[place]["member_id"], "due_date": None,
            "priority": priority, "status": status, "linked_module": None, "linked_id": None, "created_by_user_id": owner, "generated_by": "manual",
        }
        for title, (text, place, _due, priority, status) in TASKS.items() if title in new
    ])

    if not db.find_one("campaigns", {"workspace_id": wid, "slug": LAB_FUND}):
        campaign = db.insert("campaigns", {
            "workspace_id": wid, "name": "Student Lab Fund", "slug": LAB_FUND, "target_amount": 800_000,
            "raised_amount": sum(amount for _name, amount, _days in LAB_GIFTS), "status": "active", "created_at": now - timedelta(days=60),
        })
        stream = db.insert("funding_streams", {
            "workspace_id": wid, "campaign_id": campaign.id, "name": "Friends of the faculty", "stream_type": "donation", "target_amount": 800_000,
        })
        _insert_many(db, "contributions", [
            {
                "workspace_id": wid, "campaign_id": campaign.id, "stream_id": stream.id, "contributor_name": name, "contributor_email": None,
                "amount": amount, "method": "bank_transfer", "gateway_ref": f"EFC-LAB-{index}", "receipt_url": None, "is_anonymous": False,
                "status": "confirmed", "confirmed_by_user_id": owner, "confirmed_at": now - timedelta(days=days),
            }
            for index, (name, amount, days) in enumerate(LAB_GIFTS, start=1)
        ])

    new = _missing(db, "short_links", {}, "slug", ["efc-hackathon", "efc-careers"])
    base = app_base_url()
    _insert_many(db, "short_links", [
        {"workspace_id": wid, "slug": link, "destination_url": f"{base}{event_path(slug, event)}", "title": title, "click_count": clicks, "is_active": True}
        for link, event, title, clicks in (
            ("efc-hackathon", "efc-build-night-hackathon", "Join Build Night", 73),
            ("efc-careers", "efc-career-fair", "Career Fair sign-up", 121),
        ) if link in new
    ])


def _write(db: MongoStore, collection: str, changes: list[tuple[dict, dict]]) -> None:
    """Side by side, so many small updates take about as long as a few."""
    if changes:
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda change: db.collection(collection).update_one(change[0], {"$set": change[1]}), changes))


def _move_dates(db: MongoStore, wid: int, now: datetime) -> None:
    """Put the demo's own records back around today."""
    today = now + timedelta(hours=1)  # the demo lives in Lagos

    def on(days: int, time: str = "") -> str:
        return f"{(today + timedelta(days=days)).strftime('%Y-%m-%d')} {time}".strip()

    def ago(days: float) -> datetime:
        return now - timedelta(days=days)

    _write(db, "events", [
        ({"workspace_id": wid, "slug": slug}, {"starts_at": on(day, time), "created_at": ago(made)})
        for slug, (_title, _kind, day, time, _venue, _text, _cap, _rsvps, made) in EVENTS.items()
    ])
    posts = []
    for index, (title, (body, status, pinned, days, audience, channels)) in enumerate(ANNOUNCEMENTS.items()):
        when = ago(max(days, 0)) - timedelta(hours=2, minutes=index * 7)
        sent = status == "published"
        posts.append(({"workspace_id": wid, "title": title}, {
            "body": body, "status": status, "is_pinned": pinned, "audience": audience, "channels": channels, "archived_at": None,
            "published_at": when if sent else None, "delivered_at": when if sent else None, "created_at": when, "updated_at": when,
            "scheduled_for": ago(days).replace(hour=8, minute=0, second=0, microsecond=0) if status == "scheduled" else None,
            "delivery_count": {"all_members": 24, "dues_defaulters": 7, "general_members": 22}[audience] if sent else 0,
        }))
    _write(db, "announcements", posts)
    members = db.find_many("workspace_members", {"workspace_id": wid, "is_demo": True, "status": "active"}, sort=[("id", 1)], limit=7)
    exco = [member.id for member in members]
    _write(db, "meetings", [
        ({"workspace_id": wid, "title": "Engineering Week Planning Council"},
         {"scheduled_for": on(-5, "17:00"), "created_at": ago(8), "duration_minutes": 90, "status": "completed", "invitee_member_ids": exco}),
        *(({"workspace_id": wid, "title": title}, {
            "scheduled_for": on(day, time), "status": "scheduled", "created_at": ago(3), "duration_minutes": 60,
            "invite_members": _kind == "general", "invitee_member_ids": [] if _kind == "general" else exco,
            "virtual_link": "https://meet.google.com/efc-demo-week" if _kind == "executive" else None,
        })
          for title, (_kind, day, time, _venue, _agenda) in MEETINGS.items()),
    ])
    planning = db.find_one("meetings", {"workspace_id": wid, "title": "Engineering Week Planning Council"})
    if planning:
        _write(db, "meeting_minutes", [({"meeting_id": planning.id}, {key: ago(4) for key in ("generated_at", "published_at", "updated_at")})])
        _write(db, "action_items", [
            ({"meeting_id": planning.id, "description": title}, {"due_date": on(due), "status": status})
            for title, (due, status) in MEETING_TASKS.items()
        ])
    due_dates = {**MEETING_TASKS, **{title: (due, status) for title, (_text, _place, due, _priority, status) in TASKS.items()}}
    _write(db, "tasks", [({"workspace_id": wid, "title": title}, {"due_date": on(due), "status": status}) for title, (due, status) in due_dates.items()])
    _write(db, "dues_cycles", [
        ({"workspace_id": wid, "name": "2026 Leadership Levy"}, {"deadline": on(21), "created_at": ago(25)}),
        ({"workspace_id": wid, "name": PAST_CYCLE}, {"deadline": on(-240), "closed_at": ago(230), "created_at": ago(300)}),
    ])
    payments = db.find_many("dues_payments", {"workspace_id": wid, "gateway_ref": {"$regex": "^EFC-DUES-"}}, sort=[("member_id", -1)])
    _write(db, "dues_payments", [
        ({"id": payment.id}, {"created_at": ago(0.2 + index * 1.1), "confirmed_at": ago(0.1 + index * 1.1) if payment.status == "paid" else None})
        for index, payment in enumerate(payments)
    ])
    gifts = db.find_many("contributions", {"workspace_id": wid, "gateway_ref": {"$regex": "^EFC-CONTRIB-"}}, sort=[("id", 1)])
    _write(db, "contributions", [({"id": gift.id}, {"confirmed_at": ago(2 + i * 3), "created_at": ago(2 + i * 3)}) for i, gift in enumerate(gifts)])
    budget = db.find_one("budgets", {"workspace_id": wid, "name": "Engineering Week 2026"})
    if budget:
        spends = db.find_many("expenditures", {"budget_id": budget.id, "notes": "Demo seeded expenditure"}, sort=[("id", 1)])
        _write(db, "expenditures", [({"id": spend.id}, {"spent_at": on(-3 - i * 4)}) for i, spend in enumerate(spends)])


def keep_current(db: MongoStore, workspace, core_role_id: int) -> None:
    """Add anything missing and bring the dates up to today. Runs for the first visitor each day."""
    now = datetime.utcnow()
    today = (now + timedelta(hours=1)).strftime("%Y-%m-%d")
    stamp = f"{today} v{CONTENT_VERSION}"
    if workspace.get("demo_current_on") == stamp:
        return
    # Whoever changes the stamp does the work, so two visitors arriving together don't both do it.
    claimed = db.collection("workspaces").update_one({"id": workspace.id, "demo_current_on": {"$ne": stamp}}, {"$set": {"demo_current_on": stamp}})
    if not claimed.modified_count:
        return
    try:
        _add_people(db, workspace.id, core_role_id, now)
        people = _people(db, workspace.id)
        cycle = db.find_one("dues_cycles", {"workspace_id": workspace.id, "name": "2026 Leadership Levy"})
        if cycle:
            _add_dues(db, workspace.id, cycle.id, people, now)
        _add_events(db, workspace.id, people, now)
        _add_the_rest(db, workspace.id, workspace.slug, people, now)
        _move_dates(db, workspace.id, now)
    except Exception:
        # An out-of-date demo is better than one that won't open; the next visitor tries again.
        logger.exception("Could not bring the demo up to date")
        db.collection("workspaces").update_one({"id": workspace.id}, {"$unset": {"demo_current_on": ""}})
