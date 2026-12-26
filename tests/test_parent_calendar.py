"""Absence calendar (categories, illness, totals, cancel), month calendar, word of the day, weekly photos."""

from datetime import date, timedelta

import pytest
from django.utils import timezone

from apps.attendance.models import Absence
from apps.core.nepali_date import bs_month_start
from apps.daily.models import DailyWord
from apps.photos.models import Album, Photo

pytestmark = pytest.mark.django_db


def absences_url(child, suffix=""):
    return f"/api/v1/my/children/{child.id}/absences/{suffix}"


# --- Month calendar ---------------------------------------------------------------------


def test_calendar_month_lists_every_day_with_weekday(as_user, parent):
    r = as_user(parent).get("/api/v1/calendar/month/", {"bs_year": 2083, "bs_month": 8})
    assert r.status_code == 200, r.content
    days = r.data["days"]
    assert 29 <= len(days) <= 32
    first = date.fromisoformat(days[0]["date"])
    assert first == bs_month_start(2083, 8)
    assert days[0]["bs_day"] == 1
    assert days[0]["weekday"] == (first.weekday() + 1) % 7  # 0 = Sunday
    assert r.data["period"] == "Mangsir 2083"


def test_calendar_month_rejects_bad_month(as_user, parent):
    assert as_user(parent).get("/api/v1/calendar/month/", {"bs_year": 2083, "bs_month": 13}).status_code == 400


# --- Absences ---------------------------------------------------------------------------------


def test_sick_absence_keeps_illness_other_kinds_drop_it(as_user, parent, child):
    api = as_user(parent)
    today = timezone.localdate().isoformat()
    r = api.post(
        absences_url(child),
        {"kind": "sick", "illness": "fever", "start_date": today, "end_date": today, "note": "38.5°C at night"},
        format="json",
    )
    assert r.status_code == 201, r.content
    assert r.data["illness"] == "fever"
    r = api.post(
        absences_url(child),
        {"kind": "holiday", "illness": "fever", "start_date": today, "end_date": today},
        format="json",
    )
    assert r.data["illness"] == ""


def test_absence_detail_and_cancel_rules(as_user, parent, school, child):
    today = timezone.localdate()
    future = Absence.objects.create(
        school=school, child=child, kind="sick", illness="cough", start_date=today, end_date=today + timedelta(days=1)
    )
    past = Absence.objects.create(
        school=school,
        child=child,
        kind="leave",
        start_date=today - timedelta(days=10),
        end_date=today - timedelta(days=9),
    )
    api = as_user(parent)
    r = api.get(absences_url(child, f"{future.id}/"))
    assert (r.data["illness_label"], r.data["days"], r.data["can_cancel"]) == ("Cough", 2, True)
    assert api.get(absences_url(child, f"{past.id}/")).data["can_cancel"] is False

    assert api.delete(absences_url(child, f"{past.id}/")).status_code == 400
    assert api.delete(absences_url(child, f"{future.id}/")).status_code == 204
    assert not Absence.objects.filter(pk=future.pk).exists()


def test_absence_summary_counts_school_days_per_kind(as_user, parent, school, child):
    start = bs_month_start(2083, 8)
    # 7 days in a row always contain exactly one Saturday → 6 school days
    Absence.objects.create(
        school=school, child=child, kind="sick", start_date=start, end_date=start + timedelta(days=6)
    )
    Absence.objects.create(
        school=school,
        child=child,
        kind="holiday",
        start_date=start + timedelta(days=14),
        end_date=start + timedelta(days=14),
    )
    r = as_user(parent).get(absences_url(child, "summary/"), {"bs_year": 2083})
    assert r.status_code == 200, r.content
    totals = r.data["totals"]
    assert totals["sick"] == 6
    assert totals["holiday"] == (0 if (start + timedelta(days=14)).weekday() == 5 else 1)
    assert totals["leave"] == 0
    assert r.data["from_bs"] == "2083-01-01"


def test_month_view_shows_absence_reason(as_user, parent, school, child):
    start = bs_month_start(2083, 8)
    Absence.objects.create(
        school=school, child=child, kind="sick", illness="flu", start_date=start, end_date=start, note="Stayed home"
    )
    r = as_user(parent).get(f"/api/v1/my/children/{child.id}/attendance/", {"bs_year": 2083, "bs_month": 8})
    row = r.data["absences"][0]
    assert (row["illness_label"], row["note"], row["start_date"]) == ("Flu", "Stayed home", start.isoformat())


# --- Word of the day -----------------------------------------------------------------------------


def test_word_of_the_day_class_word_wins(as_user, teacher, parent, school, child, classroom):
    today = timezone.localdate().isoformat()
    staff = as_user(teacher, school)
    r = staff.post("/api/v1/daily-words/", {"date": today, "word": "Sun", "word_ne": "सूर्य"}, format="json")
    assert r.status_code == 201, r.content
    day = as_user(parent).get(f"/api/v1/my/children/{child.id}/day/").data
    assert day["word"]["word"] == "Sun"

    staff = as_user(teacher, school)
    r = staff.post(
        "/api/v1/daily-words/",
        {"date": today, "classroom": str(classroom.id), "word": "Butterfly", "word_ne": "पुतली"},
        format="json",
    )
    assert r.status_code == 201, r.content
    day = as_user(parent).get(f"/api/v1/my/children/{child.id}/day/").data
    assert day["word"] == {"word": "Butterfly", "word_ne": "पुतली", "note": ""}

    again = as_user(teacher, school).post(
        "/api/v1/daily-words/", {"date": today, "classroom": str(classroom.id), "word": "Moon"}, format="json"
    )
    assert again.status_code == 400
    assert DailyWord.objects.count() == 2


def test_parents_cannot_write_words(as_user, parent, school):
    r = as_user(parent, school).post("/api/v1/daily-words/", {"date": "2026-12-26", "word": "x"}, format="json")
    assert r.status_code == 403


# --- Weekly photos ---------------------------------------------------------------------------------


def test_photos_since_filter(as_user, parent, school, child, classroom):
    today = timezone.localdate()
    old = Album.objects.create(school=school, title="Old", date=today - timedelta(days=30), classroom=classroom)
    new = Album.objects.create(school=school, title="New", date=today, classroom=classroom)
    Photo.objects.create(school=school, album=old, image="a.jpg", thumbnail="a_t.jpg")
    Photo.objects.create(school=school, album=new, image="b.jpg", thumbnail="b_t.jpg")
    api = as_user(parent)
    assert len(api.get("/api/v1/my/photos/").data["results"]) == 2
    week = api.get("/api/v1/my/photos/", {"since": (today - timedelta(days=6)).isoformat()}).data["results"]
    assert [p["album_title"] for p in week] == ["New"]
