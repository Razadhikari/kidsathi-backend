import pytest

from apps.accounts import sms

pytestmark = pytest.mark.django_db


def add_parent(client, child, phone="9845550000", name="Ram Father"):
    return client.post(
        f"/api/v1/children/{child.id}/guardians/",
        {"phone_number": phone, "full_name": name, "relation": "father"},
        format="json",
    )


def test_new_parent_gets_sms_invite(as_user, admin_user, school, child):
    r = add_parent(as_user(admin_user, school), child)
    assert r.status_code == 201
    assert len(sms.outbox) == 1
    invite = sms.outbox[0]
    assert invite["to"] == "+9779845550000"
    assert "KidSathi" in invite["text"]
    assert school.name in invite["text"]
    assert child.display_name in invite["text"]


def test_invite_contains_download_link_when_set(as_user, admin_user, school, child, settings):
    settings.APP_DOWNLOAD_URL = "https://example.com/kidsathi"
    add_parent(as_user(admin_user, school), child)
    assert sms.outbox[0]["text"].endswith("https://example.com/kidsathi")


def test_updating_an_existing_parent_sends_no_second_sms(as_user, admin_user, school, child):
    client = as_user(admin_user, school)
    add_parent(client, child)
    add_parent(client, child)  # same number again: only the details are updated
    assert len(sms.outbox) == 1


def test_resend_invite(as_user, admin_user, school, child, parent):
    r = as_user(admin_user, school).post(f"/api/v1/children/{child.id}/guardians/{parent.id}/invite/")
    assert r.status_code == 200
    assert sms.outbox[-1]["to"] == parent.phone_number


def test_resend_invite_only_for_this_childs_parents(as_user, admin_user, school, child, teacher):
    r = as_user(admin_user, school).post(f"/api/v1/children/{child.id}/guardians/{teacher.id}/invite/")
    assert r.status_code == 400
    assert sms.outbox == []


def test_teacher_cannot_send_invites(as_user, teacher, school, child, parent):
    r = as_user(teacher, school).post(f"/api/v1/children/{child.id}/guardians/{parent.id}/invite/")
    assert r.status_code == 403
