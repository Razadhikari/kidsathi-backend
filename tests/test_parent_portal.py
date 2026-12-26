"""Parent app round 1: notifications, child profile, attendance history, consents, class list."""

from datetime import UTC, date, datetime, timedelta

import pytest

from apps.accounts.models import User
from apps.attendance.models import Absence
from apps.children.models import Child, ChildGuardian, ConsentItem
from apps.core.nepali_date import bs_month_start
from apps.daily.models import CareLog
from apps.messaging.models import Notice
from apps.notifications.models import Notification
from apps.photos.models import Album
from apps.schools.models import Membership

pytestmark = pytest.mark.django_db


def my_notes(user):
    return list(Notification.objects.filter(user=user).values_list("kind", flat=True))


# --- Notifications ------------------------------------------------------------------------


def test_check_in_and_out_notify_parent_once(as_user, teacher, parent, school, child):
    api = as_user(teacher, school)
    assert api.post("/api/v1/attendance/check-in/", {"child": str(child.id)}, format="json").status_code in (200, 201)
    assert api.post("/api/v1/attendance/check-out/", {"child": str(child.id)}, format="json").status_code in (200, 201)
    kinds = my_notes(parent)
    assert kinds.count("check_in") == 1
    assert kinds.count("check_out") == 1
    note = Notification.objects.get(user=parent, kind="check_in")
    assert note.title.startswith("Aarav was dropped off at ")
    assert note.target == "today"


def test_daily_log_entries_bump_one_notification_per_day(parent, school, child):
    today = date.today()
    CareLog.objects.create(school=school, child=child, date=today, time="11:00", kind="meal", details="Dal bhat")
    Notification.objects.filter(user=parent).update(read_at="2026-01-01T00:00:00Z")
    CareLog.objects.create(school=school, child=child, date=today, time="12:00", kind="nap")
    notes = Notification.objects.filter(user=parent, kind="daily")
    assert notes.count() == 1
    assert notes.first().read_at is None  # bumped back to unread
    assert notes.first().body == "Nap"


def test_class_notice_reaches_only_that_class(parent, school, child, classroom):
    other_parent = User.objects.create_user("9800000077", full_name="Other Parent")
    Membership.objects.create(user=other_parent, school=school, role=Membership.Role.PARENT)
    other_child = Child.objects.create(school=school, first_name="Sita")  # no class
    ChildGuardian.objects.create(child=other_child, user=other_parent, relation="father")

    Notice.objects.create(school=school, classroom=classroom, title="Picnic Friday", body="Bring a hat")
    assert my_notes(parent) == ["notice"]
    assert my_notes(other_parent) == []

    Notice.objects.create(school=school, title="Holiday", body="School closed")
    assert my_notes(other_parent) == ["notice"]


def test_new_photos_and_messages_notify(as_user, teacher, parent, school, child, classroom):
    album = Album.objects.create(school=school, title="Painting day", date=date.today(), classroom=classroom)
    from apps.photos.models import Photo

    Photo.objects.create(school=school, album=album, image="x.jpg", thumbnail="x_t.jpg")
    Photo.objects.create(school=school, album=album, image="y.jpg", thumbnail="y_t.jpg")
    assert my_notes(parent).count("photos") == 1

    classroom.guides.add(teacher)
    r = as_user(parent).post("/api/v1/threads/", {"child": str(child.id), "body": "Is Aarav ok?"}, format="json")
    assert r.status_code == 201, r.content
    assert Notification.objects.filter(user=teacher, kind="message").count() == 1
    assert not Notification.objects.filter(user=parent, kind="message").exists()  # not for my own message


def test_notification_list_count_and_mark_read(as_user, parent, school, child):
    Notice.objects.create(school=school, title="One", body=".")
    Notice.objects.create(school=school, title="Two", body=".")
    api = as_user(parent)
    assert api.get("/api/v1/my/notifications/unread-count/").data == {"count": 2}
    items = api.get("/api/v1/my/notifications/").data
    assert [i["title"] for i in items] == ["New notice: Two", "New notice: One"]
    assert items[0]["title_ne"] == "नयाँ सूचना: Two"

    r = api.post("/api/v1/my/notifications/read/", {"ids": [items[0]["id"]]}, format="json")
    assert r.data == {"marked": 1, "count": 1}
    r = api.post("/api/v1/my/notifications/read/", {}, format="json")
    assert r.data["count"] == 0


def test_notifications_are_private(as_user, teacher, parent, school, child):
    Notice.objects.create(school=school, title="Only parents", body=".")
    assert as_user(teacher).get("/api/v1/my/notifications/").data == []


# --- Child profile ----------------------------------------------------------------------------


def test_child_profile(as_user, teacher, parent, school, child, classroom):
    classroom.guides.add(teacher)
    school.phone = "023-540000"
    school.save()
    r = as_user(parent).get(f"/api/v1/my/children/{child.id}/profile/")
    assert r.status_code == 200, r.content
    assert r.data["child"]["first_name"] == "Aarav"
    assert r.data["classroom"]["name"] == "Sunflower (3–6)"
    assert r.data["teachers"] == [{"name": "Sunita Guide"}]
    assert r.data["guardians"][0]["is_me"] is True
    assert r.data["guardians"][0]["can_pickup"] is True
    assert r.data["school"]["phone"] == "023-540000"


def test_other_families_child_is_hidden(as_user, school, child):
    stranger = User.objects.create_user("9800000088", full_name="Stranger")
    Membership.objects.create(user=stranger, school=school, role=Membership.Role.PARENT)
    api = as_user(stranger)
    for url in ("profile", "consents", "class-list", "attendance"):
        assert api.get(f"/api/v1/my/children/{child.id}/{url}/").status_code == 404, url


# --- Attendance history ------------------------------------------------------------------------


def test_attendance_history_for_a_month(as_user, parent, school, child):
    from apps.attendance.models import Attendance

    start = bs_month_start(2083, 8)  # Mangsir 2083
    Attendance.objects.create(
        school=school,
        child=child,
        date=start,
        check_in_at=datetime(start.year, start.month, start.day, 3, 45, tzinfo=UTC),
        check_out_at=datetime(start.year, start.month, start.day, 10, tzinfo=UTC),
    )
    Absence.objects.create(
        school=school,
        child=child,
        kind="sick",
        start_date=start + timedelta(days=2),
        end_date=start + timedelta(days=3),
    )
    r = as_user(parent).get(f"/api/v1/my/children/{child.id}/attendance/", {"bs_year": 2083, "bs_month": 8})
    assert r.status_code == 200, r.content
    assert (r.data["days_present"], r.data["days_absent"]) == (1, 2)
    assert r.data["days"][0]["check_in"] == "09:30"  # Nepal time (UTC+5:45)
    assert r.data["days"][0]["date_bs"] == "2083-08-01"
    assert r.data["absences"][0]["kind"] == "sick"


# --- Consents -------------------------------------------------------------------------------------


def test_consents_start_unanswered_and_can_be_given(as_user, parent, school, child):
    api = as_user(parent)
    rows = api.get(f"/api/v1/my/children/{child.id}/consents/").data
    assert [r["code"] for r in rows] == ["photos_app", "social_media", "trips", "first_aid"]
    assert all(r["given"] is None for r in rows)
    trips = next(r for r in rows if r["code"] == "trips")
    rows = api.put(f"/api/v1/my/children/{child.id}/consents/{trips['id']}/", {"given": True}, format="json").data
    trips = next(r for r in rows if r["code"] == "trips")
    assert trips["given"] is True
    assert trips["answered_by"] == "Maya Parent"


def test_photo_consent_answer_updates_photo_sharing(as_user, parent, school, child):
    api = as_user(parent)
    api.get(f"/api/v1/my/children/{child.id}/consents/")
    item = ConsentItem.objects.get(school=school, code="photos_app")
    api.put(f"/api/v1/my/children/{child.id}/consents/{item.id}/", {"given": False}, format="json")
    child.refresh_from_db()
    assert child.photo_consent is False
    api.put(f"/api/v1/my/children/{child.id}/consents/{item.id}/", {"given": True}, format="json")
    child.refresh_from_db()
    assert child.photo_consent is True


def test_staff_consent_overview(as_user, teacher, parent, school, child):
    as_user(parent).get(f"/api/v1/my/children/{child.id}/consents/")
    trips = ConsentItem.objects.get(school=school, code="trips")
    as_user(parent).put(f"/api/v1/my/children/{child.id}/consents/{trips.id}/", {"given": True}, format="json")
    r = as_user(teacher, school).get("/api/v1/consents/overview/")
    assert r.status_code == 200, r.content
    assert r.data["children"][0]["answers"][str(trips.id)] is True
    assert as_user(parent, school).get("/api/v1/consents/overview/").status_code == 403


# --- Class parent list --------------------------------------------------------------------------------


def test_class_list_shows_only_parents_who_opted_in(as_user, parent, school, child, classroom):
    friend = User.objects.create_user("9800000055", full_name="Ram Friend")
    Membership.objects.create(user=friend, school=school, role=Membership.Role.PARENT)
    friend_child = Child.objects.create(school=school, first_name="Nima", last_name="Sherpa", classroom=classroom)
    ChildGuardian.objects.create(child=friend_child, user=friend, relation="father")

    api = as_user(parent)
    r = api.get(f"/api/v1/my/children/{child.id}/class-list/")
    assert r.data["families"] == []
    assert r.data["me_sharing"] is False

    as_user(friend).patch(f"/api/v1/my/children/{friend_child.id}/class-list/", {"share": True}, format="json")
    r = as_user(parent).get(f"/api/v1/my/children/{child.id}/class-list/")
    assert r.data["families"] == [
        {
            "child": "Nima S",
            "is_mine": False,
            "guardians": [{"name": "Ram Friend", "phone": friend.phone_number, "relation_label": "Father"}],
        }
    ]
