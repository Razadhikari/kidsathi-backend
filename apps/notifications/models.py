from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import BaseModel


class Notification(BaseModel):
    """One line in a user's notification list ("Aarav was dropped off at 09:45").

    `key` makes repeats update the same line instead of adding new ones, e.g. every
    daily-log entry for a child on one day bumps one "New in Aarav's day" notification.
    """

    class Kind(models.TextChoices):
        NOTICE = "notice", "Notice"
        CHECK_IN = "check_in", "Dropped off"
        CHECK_OUT = "check_out", "Picked up"
        DAILY = "daily", "Daily log"
        PHOTOS = "photos", "Photos"
        MESSAGE = "message", "Message"
        INVOICE = "invoice", "Bill"
        FEE_REMINDER = "fee_reminder", "Fee reminder"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    school = models.ForeignKey("schools.School", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    child = models.ForeignKey("children.Child", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    key = models.CharField(max_length=120)
    title = models.CharField(max_length=200)
    title_ne = models.CharField(max_length=200, blank=True)
    body = models.CharField(max_length=300, blank=True)
    target = models.CharField(max_length=80, blank=True, help_text='Where the app opens it, e.g. "notice:<id>", "fees"')
    bumped_at = models.DateTimeField(default=timezone.now, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-bumped_at"]
        constraints = [models.UniqueConstraint(fields=["user", "key"], name="unique_notification_key_per_user")]
        indexes = [models.Index(fields=["user", "read_at"], name="notification_user_unread")]

    def __str__(self):
        return f"{self.user} · {self.title}"
