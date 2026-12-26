"""Child profile: photo (parents and school admins), dates and usual sleep time."""

from datetime import date, time, timedelta
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image

from apps.accounts.models import User
from apps.daily.models import CareLog
from apps.schools.models import Membership

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path  # test files go to a temporary folder


def picture(w=900, h=600):
    buf = BytesIO()
    Image.new("RGB", (w, h), (200, 120, 40)).save(buf, "PNG")
    return SimpleUploadedFile("kid.png", buf.getvalue(), content_type="image/png")


def test_profile_has_dates_and_usual_sleep(as_user, parent, school, child):
    child.enrolled_on = date(2026, 8, 1)
    child.expected_end_date = date(2030, 7, 31)
    child.save()
    today = timezone.localdate()
    for i, (start, end) in enumerate([(time(12, 0), time(13, 0)), (time(12, 0), time(12, 30))]):
        CareLog.objects.create(
            school=school, child=child, date=today - timedelta(days=i), time=start, end_time=end, kind="nap"
        )
    p = as_user(parent).get(f"/api/v1/my/children/{child.id}/profile/").data
    assert p["enrolled_on_bs"].startswith("2083-04-")  # Shrawan 2083
    assert p["expected_end_bs"] is not None
    assert p["sleep_minutes"] == 45
    assert p["child"]["photo_url"] is None


def test_parent_uploads_sees_and_removes_photo(as_user, parent, child):
    api = as_user(parent)
    r = api.post(f"/api/v1/my/children/{child.id}/photo/", {"image": picture()}, format="multipart")
    assert r.status_code == 200, r.content
    assert r.data["photo_url"].startswith(f"/api/v1/my/children/{child.id}/photo/?v=")

    r = api.get(f"/api/v1/my/children/{child.id}/photo/")
    assert r.status_code == 200
    assert r["Content-Type"] == "image/jpeg"
    img = Image.open(BytesIO(b"".join(r.streaming_content)))
    assert img.size == (512, 512)  # cropped square

    assert api.delete(f"/api/v1/my/children/{child.id}/photo/").status_code == 204
    assert api.get(f"/api/v1/my/children/{child.id}/photo/").status_code == 404


def test_bad_file_is_refused(as_user, parent, child):
    bad = SimpleUploadedFile("notes.txt", b"hello", content_type="text/plain")
    r = as_user(parent).post(f"/api/v1/my/children/{child.id}/photo/", {"image": bad}, format="multipart")
    assert r.status_code == 400


def test_other_parents_cannot_see_the_photo(as_user, parent, school, child):
    as_user(parent).post(f"/api/v1/my/children/{child.id}/photo/", {"image": picture()}, format="multipart")
    stranger = User.objects.create_user("9800000066", full_name="Stranger")
    Membership.objects.create(user=stranger, school=school, role=Membership.Role.PARENT)
    assert as_user(stranger).get(f"/api/v1/my/children/{child.id}/photo/").status_code == 404


def test_admin_uploads_teacher_only_views(as_user, admin_user, teacher, school, child):
    r = as_user(admin_user, school).post(
        f"/api/v1/children/{child.id}/photo/", {"image": picture()}, format="multipart"
    )
    assert r.status_code == 200, r.content
    assert r.data["has_photo"] is True
    assert as_user(teacher, school).get(f"/api/v1/children/{child.id}/photo/").status_code == 200
    r = as_user(teacher, school).post(f"/api/v1/children/{child.id}/photo/", {"image": picture()}, format="multipart")
    assert r.status_code == 403
