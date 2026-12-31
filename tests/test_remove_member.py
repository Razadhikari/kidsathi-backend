"""Removing someone from the members list must take away everything they could see."""

import pytest

from apps.children.models import Child, ChildGuardian
from apps.messaging.models import ThreadParticipant
from apps.schools.models import Membership

pytestmark = pytest.mark.django_db

THREADS = "/api/v1/threads/"


def remove(as_user, admin_user, school, user, role):
    m = Membership.objects.get(user=user, school=school, role=role)
    assert as_user(admin_user, school).delete(f"/api/v1/members/{m.id}/").status_code == 204


def write(api, child, body="Hello"):
    r = api.post(THREADS, {"child": str(child.id), "body": body}, format="json")
    assert r.status_code == 201, r.content
    return r.data["id"]


def test_removed_teacher_loses_old_threads_and_is_not_added_to_new_ones(
    as_user, admin_user, teacher, parent, school, classroom, child
):
    classroom.guides.add(teacher)
    old = write(as_user(parent), child)
    assert as_user(teacher).get(f"{THREADS}{old}/messages/").status_code == 200

    remove(as_user, admin_user, school, teacher, "teacher")
    new = write(as_user(parent), child)

    for thread in (old, new):
        assert as_user(teacher).get(f"{THREADS}{thread}/messages/").status_code == 404
    assert not classroom.guides.filter(pk=teacher.pk).exists()
    # With no guide left, the school admin gets the parent's message instead.
    assert as_user(admin_user).get(f"{THREADS}{new}/messages/").status_code == 200


def test_teacher_switched_off_elsewhere_is_blocked_too(as_user, admin_user, teacher, parent, school, classroom, child):
    """E.g. deactivated in Django admin, or removed before the clean-up existed."""
    classroom.guides.add(teacher)
    old = write(as_user(parent), child)
    Membership.objects.filter(user=teacher).update(is_active=False)
    new = write(as_user(parent), child)
    assert as_user(teacher).get(f"{THREADS}{old}/messages/").status_code == 404
    assert not ThreadParticipant.objects.filter(thread=new, user=teacher).exists()


def test_removed_teacher_keeps_access_as_a_parent(as_user, admin_user, teacher, parent, school, classroom, child):
    own = Child.objects.create(school=school, first_name="Mina", classroom=classroom)
    ChildGuardian.objects.create(child=own, user=teacher, relation="mother")
    Membership.objects.create(user=teacher, school=school, role="parent")
    classroom.guides.add(teacher)
    others, mine = write(as_user(parent), child), write(as_user(admin_user), own)

    remove(as_user, admin_user, school, teacher, "teacher")

    assert as_user(teacher).get(f"{THREADS}{mine}/messages/").status_code == 200
    assert as_user(teacher).get(f"{THREADS}{others}/messages/").status_code == 404
    assert as_user(teacher).get(f"/api/v1/my/children/{own.id}/profile/").status_code == 200


def test_losing_another_role_keeps_a_teachers_classes(as_user, admin_user, teacher, parent, school, classroom, child):
    Membership.objects.create(user=teacher, school=school, role="accountant")
    classroom.guides.add(teacher)
    thread = write(as_user(parent), child)
    remove(as_user, admin_user, school, teacher, "accountant")
    assert classroom.guides.filter(pk=teacher.pk).exists()
    assert as_user(teacher).get(f"{THREADS}{thread}/messages/").status_code == 200


def test_removed_parent_loses_child_but_not_at_another_school(as_user, admin_user, parent, school, other_school, child):
    elsewhere = Child.objects.create(school=other_school, first_name="Bina")
    ChildGuardian.objects.create(child=elsewhere, user=parent, relation="mother")
    Membership.objects.create(user=parent, school=other_school, role="parent")
    thread = write(as_user(parent), child)

    remove(as_user, admin_user, school, parent, "parent")

    api = as_user(parent)
    for path in ("profile", "day", "absences", "consents"):
        assert api.get(f"/api/v1/my/children/{child.id}/{path}/").status_code == 404, path
    assert api.get(f"{THREADS}{thread}/messages/").status_code == 404
    assert [c["id"] for c in api.get("/api/v1/my/children/").data] == [str(elsewhere.id)]
