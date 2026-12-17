import re

import pytest

from apps.accounts import sms
from apps.children.models import Child, ChildGuardian
from apps.schools.models import AccessRequest, Membership, School

pytestmark = pytest.mark.django_db

SEARCH = "/api/v1/public/schools/"
REQUEST = "/api/v1/public/access-requests/"


def ask(api, school, phone="9812345678", **extra):
    body = {
        "school": str(school.id),
        "phone_number": phone,
        "full_name": "Sita Sharma",
        "child_name": "Aarav",
        "relation": "mother",
        **extra,
    }
    return api.post(REQUEST, body, format="json")


# --- public: find a school ----------------------------------------------------------------------


def test_search_needs_three_letters(api, school):
    assert api.get(SEARCH, {"q": "su"}).data == []
    found = api.get(SEARCH, {"q": "sunf"}).data
    assert [s["name"] for s in found] == ["Sunflower Montessori"]


def test_search_shows_only_public_fields_and_active_schools(api, school, other_school):
    other_school.is_active = False
    other_school.save()
    found = api.get(SEARCH, {"q": "montessori"}).data
    assert [s["name"] for s in found] == ["Sunflower Montessori"]
    assert set(found[0]) == {"id", "name", "name_ne", "district"}  # no phone, PAN or bank details


# --- public: ask for access ---------------------------------------------------------------------


def test_parent_can_ask_for_access(api, school):
    r = ask(api, school)
    assert r.status_code == 201
    req = AccessRequest.objects.get()
    assert req.school == school and req.phone_number == "+9779812345678" and req.status == "pending"
    assert sms.outbox == []  # nothing is sent until the school approves


def test_unknown_school(api, db):
    r = api.post(
        REQUEST,
        {
            "school": "00000000-0000-0000-0000-000000000000",
            "phone_number": "9812345678",
            "full_name": "X",
            "child_name": "Y",
        },
        format="json",
    )
    assert r.status_code == 400


def test_existing_parent_gets_same_answer_but_no_request(api, school, parent):
    r = ask(api, school, phone="9800000003")
    assert r.status_code == 201
    assert not AccessRequest.objects.exists()


def test_asking_twice_updates_the_same_request(api, school):
    ask(api, school)
    ask(api, school, child_name="Aarav Sharma")
    req = AccessRequest.objects.get()
    assert req.child_name == "Aarav Sharma"


def test_one_number_can_have_at_most_three_waiting_requests(api, db):
    schools = [School.objects.create(name=f"School {i}", slug=f"school-{i}") for i in range(4)]
    for s in schools:
        assert ask(api, s).status_code == 201
    assert AccessRequest.objects.count() == 3


def test_requests_are_rate_limited(api, school):
    codes = [ask(api, school, phone=f"981234567{i}").status_code for i in range(6)]
    assert codes[:5] == [201] * 5
    assert codes[5] == 429


# --- school: review requests --------------------------------------------------------------------


@pytest.fixture
def pending(api, school):
    ask(api, school)
    return AccessRequest.objects.get()


def test_admin_sees_requests_of_own_school_only(as_user, admin_user, school, other_school, pending):
    rows = as_user(admin_user, school).get("/api/v1/access-requests/?status=pending").data["results"]
    assert [r["full_name"] for r in rows] == ["Sita Sharma"]

    lotus_admin = Membership.objects.create(
        user=admin_user, school=other_school, role=Membership.Role.SCHOOL_ADMIN
    ).user
    assert as_user(lotus_admin, other_school).get("/api/v1/access-requests/").data["results"] == []


def test_teacher_cannot_see_requests(as_user, teacher, school, pending):
    assert as_user(teacher, school).get("/api/v1/access-requests/").status_code == 403


def test_approve_creates_login_link_and_invite(api, as_user, admin_user, school, child, pending):
    r = as_user(admin_user, school).post(
        f"/api/v1/access-requests/{pending.id}/approve/",
        {"child": str(child.id), "relation": "mother"},
        format="json",
    )
    assert r.status_code == 200, r.content
    assert r.data["status"] == "approved"
    assert r.data["handled_by_name"] == "Asha Admin"

    link = ChildGuardian.objects.get(child=child, user__phone_number="+9779812345678")
    assert link.relation == "mother"
    assert Membership.objects.filter(user=link.user, school=school, role="parent").exists()
    assert sms.outbox[-1]["to"] == "+9779812345678"  # invite

    # The new parent can now log in with an SMS code
    api.post("/api/v1/auth/otp/request/", {"phone_number": "9812345678"}, format="json")
    code = re.search(r"\d{6}", sms.outbox[-1]["text"]).group()
    login = api.post("/api/v1/auth/otp/verify/", {"phone_number": "9812345678", "code": code}, format="json")
    assert login.status_code == 200


def test_approve_twice_is_refused(as_user, admin_user, school, child, pending):
    client = as_user(admin_user, school)
    body = {"child": str(child.id), "relation": "mother"}
    assert client.post(f"/api/v1/access-requests/{pending.id}/approve/", body, format="json").status_code == 200
    assert client.post(f"/api/v1/access-requests/{pending.id}/approve/", body, format="json").status_code == 409


def test_cannot_approve_with_another_schools_child(as_user, admin_user, school, other_school, pending):
    stranger = Child.objects.create(school=other_school, first_name="Other")
    r = as_user(admin_user, school).post(
        f"/api/v1/access-requests/{pending.id}/approve/",
        {"child": str(stranger.id), "relation": "mother"},
        format="json",
    )
    assert r.status_code == 400


def test_reject(as_user, admin_user, school, child, pending):
    client = as_user(admin_user, school)
    r = client.post(f"/api/v1/access-requests/{pending.id}/reject/")
    assert r.status_code == 200 and r.data["status"] == "rejected"
    again = client.post(
        f"/api/v1/access-requests/{pending.id}/approve/", {"child": str(child.id), "relation": "mother"}, format="json"
    )
    assert again.status_code == 409
    assert sms.outbox == []


def test_staff_cannot_create_requests_directly(as_user, admin_user, school):
    assert as_user(admin_user, school).post("/api/v1/access-requests/", {}, format="json").status_code == 405
