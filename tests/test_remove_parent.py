import pytest

from apps.children.models import Child, ChildGuardian
from apps.messaging.models import Thread, ThreadParticipant
from apps.schools.models import Membership

pytestmark = pytest.mark.django_db


def remove(client, child, user):
    return client.delete(f"/api/v1/children/{child.id}/guardians/{user.id}/")


def test_admin_removes_parent_access(as_user, admin_user, school, child, parent):
    r = remove(as_user(admin_user, school), child, parent)
    assert r.status_code == 204
    assert not ChildGuardian.objects.filter(child=child, user=parent).exists()
    # No other child here → the parent role at this school is switched off
    assert not Membership.objects.get(user=parent, school=school, role="parent").is_active


def test_removed_parent_no_longer_sees_the_child_or_notices(as_user, admin_user, school, child, parent):
    remove(as_user(admin_user, school), child, parent)
    assert as_user(parent).get("/api/v1/my/children/").data == []
    assert as_user(parent).get("/api/v1/my/notices/").data == []


def test_parent_with_another_child_keeps_school_access(as_user, admin_user, school, classroom, child, parent):
    sibling = Child.objects.create(school=school, first_name="Siya", classroom=classroom)
    ChildGuardian.objects.create(child=sibling, user=parent, relation=ChildGuardian.Relation.MOTHER)
    remove(as_user(admin_user, school), child, parent)
    assert Membership.objects.get(user=parent, school=school, role="parent").is_active
    names = [c["first_name"] for c in as_user(parent).get("/api/v1/my/children/").data]
    assert names == ["Siya"]


def test_removed_parent_leaves_the_childs_message_threads(as_user, admin_user, school, child, parent):
    thread = Thread.objects.create(school=school, child=child, subject="Lunch")
    ThreadParticipant.objects.create(thread=thread, user=parent)
    ThreadParticipant.objects.create(thread=thread, user=admin_user)
    remove(as_user(admin_user, school), child, parent)
    assert not ThreadParticipant.objects.filter(thread=thread, user=parent).exists()
    assert ThreadParticipant.objects.filter(thread=thread, user=admin_user).exists()


def test_parent_can_be_added_again_after_removal(as_user, admin_user, school, child, parent):
    client = as_user(admin_user, school)
    remove(client, child, parent)
    r = client.post(
        f"/api/v1/children/{child.id}/guardians/",
        {"phone_number": "9800000003", "full_name": "Maya Parent", "relation": "mother"},
        format="json",
    )
    assert r.status_code == 201
    assert Membership.objects.get(user=parent, school=school, role="parent").is_active


def test_unknown_parent_gives_404(as_user, admin_user, school, child, teacher):
    assert remove(as_user(admin_user, school), child, teacher).status_code == 404


def test_teacher_cannot_remove_parents(as_user, teacher, school, child, parent):
    assert remove(as_user(teacher, school), child, parent).status_code == 403
    assert ChildGuardian.objects.filter(child=child, user=parent).exists()
