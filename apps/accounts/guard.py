"""Protection against password/code guessing: 3 wrong tries lock the login.

Keys are per login method and person: "otp:+9779800000003" for SMS codes, "pw:+977..." for staff passwords.
Unknown numbers are counted the same way as real ones, so a lock never reveals whether a number is registered.
"""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

from apps.accounts.models import LoginGuard, User
from apps.accounts.sms import send_sms

MAX_LOCK = timedelta(hours=24)

LOCK_ALERTS = {
    "ne": "KidSathi: तपाईंको खातामा {n} पटक गलत लगइन प्रयास भयो। लगइन {minutes} मिनेटका लागि बन्द गरिएको छ। "
    "यदि यो तपाईं हुनुहुन्न भने विद्यालयलाई जानकारी दिनुहोस्।",
    "en": "KidSathi: {n} wrong login attempts on your account. Login is locked for {minutes} minutes. "
    "If this wasn't you, please tell your school.",
}


class LoginLocked(APIException):
    """HTTP 429 with how long to wait. The app shows it in the user's language using `code`."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_code = "login_locked"

    def __init__(self, seconds: int):
        minutes = max(1, -(-seconds // 60))  # round up
        super().__init__()
        # Set directly, so numbers stay numbers in the JSON (DRF would turn them into text)
        self.detail = {
            "detail": f"Too many wrong tries. Login is locked for {minutes} minutes.",
            "code": "login_locked",
            "retry_after_seconds": seconds,
        }


class WrongLogin(APIException):
    """HTTP 400 for a wrong code or password, saying how many tries are left before the lock."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "wrong_login"

    def __init__(self, message: str, code: str, tries_left: int):
        super().__init__()
        self.detail = {"detail": f"{message} {tries_left} tries left.", "code": code, "tries_left": tries_left}


def lock_seconds_left(key: str) -> int:
    guard = LoginGuard.objects.filter(key=key).first()
    if guard is None or guard.locked_until is None:
        return 0
    left = (guard.locked_until - timezone.now()).total_seconds()
    return max(0, int(left))


def ensure_not_locked(key: str) -> None:
    seconds = lock_seconds_left(key)
    if seconds > 0:
        raise LoginLocked(seconds)


def record_failure(key: str, user: User | None = None) -> int:
    """Count one wrong try. Returns the tries left; raises LoginLocked when this try locks the login."""
    now = timezone.now()
    with transaction.atomic():
        guard, _ = LoginGuard.objects.select_for_update().get_or_create(key=key)
        if guard.locked_until and guard.locked_until <= now:
            guard.locked_until = None  # old lock is over: start counting again
            guard.failures = 0
        guard.failures += 1
        if guard.failures < settings.LOGIN_MAX_ATTEMPTS:
            guard.save(update_fields=["failures", "locked_until", "updated_at"])
            return settings.LOGIN_MAX_ATTEMPTS - guard.failures

        # Locked: 15 min, then 30, 60 … at most 24 hours
        guard.lock_count += 1
        duration = min(timedelta(minutes=settings.LOGIN_LOCK_MINUTES) * 2 ** (guard.lock_count - 1), MAX_LOCK)
        guard.locked_until = now + duration
        guard.failures = 0
        guard.save()

    seconds = int(duration.total_seconds())
    if user is not None and user.is_active:
        template = LOCK_ALERTS.get(user.preferred_language, LOCK_ALERTS["en"])
        send_sms(user.phone_number, template.format(n=settings.LOGIN_MAX_ATTEMPTS, minutes=seconds // 60))
    raise LoginLocked(seconds)


def record_success(key: str) -> None:
    LoginGuard.objects.filter(key=key).delete()
