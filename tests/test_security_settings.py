import os
import subprocess
import sys

import pytest

from apps.accounts import sms

PILOT = {"school_name": "A", "contact_name": "B", "phone_number": "9801234567", "district": "Jhapa"}


def load_settings(**env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("DJANGO_")}
    return subprocess.run(
        [sys.executable, "-c", "import config.settings"], env={**clean, **env}, capture_output=True, text=True
    )


@pytest.mark.parametrize("key", [None, "", "change-me", "dev-only-insecure-key-change-me-in-production-please"])
def test_production_refuses_a_missing_or_public_secret_key(key):
    result = load_settings(**({} if key is None else {"DJANGO_SECRET_KEY": key}))
    assert result.returncode != 0
    assert "DJANGO_SECRET_KEY" in result.stderr


def test_starts_with_a_real_key_or_in_development():
    assert load_settings(DJANGO_SECRET_KEY="a-long-random-value").returncode == 0
    assert load_settings(DJANGO_DEBUG="true").returncode == 0


@pytest.mark.django_db
def test_fake_forwarded_header_does_not_reset_the_rate_limit(api):
    codes = [
        api.post(
            "/api/v1/auth/otp/request/", {"phone_number": "9811111111"}, HTTP_X_FORWARDED_FOR=f"1.2.3.{i}"
        ).status_code
        for i in range(11)
    ]
    assert codes == [200] * 10 + [429]


@pytest.mark.django_db
def test_repeated_pilot_requests_send_one_sms_per_number_a_day(api):
    for _ in range(3):
        assert api.post("/api/v1/public/pilot-requests/", PILOT, format="json").status_code == 201
    assert len(sms.outbox) == 1
