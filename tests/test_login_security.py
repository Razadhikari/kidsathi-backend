from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts import sms
from apps.accounts.models import LoginGuard

pytestmark = pytest.mark.django_db

LOGIN = "/api/v1/auth/login/"
OTP_REQUEST = "/api/v1/auth/otp/request/"
OTP_VERIFY = "/api/v1/auth/otp/verify/"


def wrong_password(api, phone="9800000002"):
    return api.post(LOGIN, {"identifier": phone, "password": "not-the-password"}, format="json")


def right_password(api, phone="9800000002"):
    return api.post(LOGIN, {"identifier": phone, "password": "s3cret-pass"}, format="json")


def expire_lock(key):
    LoginGuard.objects.filter(key=key).update(locked_until=timezone.now() - timedelta(seconds=1))


def test_staff_password_locks_after_three_wrong_tries(api, teacher):
    first = wrong_password(api)
    assert first.status_code == 400
    assert first.data["code"] == "wrong_password" and first.data["tries_left"] == 2
    assert wrong_password(api).data["tries_left"] == 1

    third = wrong_password(api)
    assert third.status_code == 429
    assert third.data["code"] == "login_locked"
    assert 14 * 60 <= third.data["retry_after_seconds"] <= 15 * 60

    # The right password doesn't help while locked
    assert right_password(api).status_code == 429


def test_owner_gets_warning_sms_when_locked(api, teacher):
    for _ in range(3):
        wrong_password(api)
    assert sms.outbox[-1]["to"] == "+9779800000002"
    assert "KidSathi" in sms.outbox[-1]["text"]


def test_unknown_login_locks_too_but_no_sms_is_sent(api, db):
    codes = [wrong_password(api, "9811111111").status_code for _ in range(3)]
    assert codes == [400, 400, 429]
    assert sms.outbox == []


def test_success_resets_the_counter(api, teacher):
    wrong_password(api)
    wrong_password(api)
    assert right_password(api).status_code == 200
    assert not LoginGuard.objects.filter(key="pw:+9779800000002").exists()
    assert wrong_password(api).data["tries_left"] == 2


def test_after_a_lock_ends_success_starts_fresh(api, teacher):
    for _ in range(3):
        wrong_password(api)
    expire_lock("pw:+9779800000002")
    assert right_password(api).status_code == 200  # the lock is over

    for _ in range(3):
        last = wrong_password(api)
    # the successful login cleared the history, so this is a normal 15-minute lock again
    assert 14 * 60 <= last.data["retry_after_seconds"] <= 15 * 60


def test_repeated_locks_without_success_double(api, teacher):
    for _ in range(3):
        wrong_password(api)
    expire_lock("pw:+9779800000002")
    for _ in range(2):
        wrong_password(api)
    second = wrong_password(api)
    assert second.status_code == 429
    assert 29 * 60 <= second.data["retry_after_seconds"] <= 30 * 60


def test_locked_number_gets_no_new_sms_code(api, parent):
    api.post(OTP_REQUEST, {"phone_number": "9800000003"}, format="json")
    for _ in range(3):
        api.post(OTP_VERIFY, {"phone_number": "9800000003", "code": "999999"})
    sent_before = len(sms.outbox)
    r = api.post(OTP_REQUEST, {"phone_number": "9800000003"}, format="json")
    assert r.status_code == 429
    assert len(sms.outbox) == sent_before


def test_otp_and_password_locks_are_separate(api, teacher):
    for _ in range(3):
        wrong_password(api)
    # The SMS-code login of the same number is not locked by wrong passwords
    r = api.post(OTP_REQUEST, {"phone_number": "9800000002"}, format="json")
    assert r.status_code == 200
