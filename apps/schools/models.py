from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.models import BaseModel, SchoolScopedModel


class School(BaseModel):
    """A subscribing Montessori school (one tenant)."""

    class Plan(models.TextChoices):
        TRIAL = "trial", "Trial"
        STARTER = "starter", "Starter"
        STANDARD = "standard", "Standard"
        PREMIUM = "premium", "Premium"

    name = models.CharField(max_length=200)
    name_ne = models.CharField("Name in Nepali", max_length=200, blank=True)
    slug = models.SlugField(max_length=80, unique=True)
    pan_number = models.CharField("PAN/VAT number", max_length=20, blank=True)
    address = models.CharField(max_length=255, blank=True)
    district = models.CharField(max_length=80, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    established = models.CharField("Established (BS year)", max_length=10, blank=True)
    plan = models.CharField(max_length=16, choices=Plan.choices, default=Plan.TRIAL)
    is_active = models.BooleanField(default=True)

    # --- Shown on invoices: where parents can pay ---
    bank_name = models.CharField(max_length=120, blank=True)
    bank_branch = models.CharField(max_length=120, blank=True)
    bank_account_name = models.CharField(max_length=150, blank=True)
    bank_account_number = models.CharField(max_length=40, blank=True)
    wallet_info = models.CharField("eSewa / Khalti / Fonepay ID", max_length=120, blank=True)
    invoice_note = models.TextField(blank=True, help_text="Printed at the bottom of every invoice.")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Membership(BaseModel):
    """A person's role in a school. One person may hold several roles."""

    class Role(models.TextChoices):
        SCHOOL_ADMIN = "school_admin", "School admin"
        TEACHER = "teacher", "Teacher / guide"
        ACCOUNTANT = "accountant", "Accountant"
        PARENT = "parent", "Parent / guardian"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=16, choices=Role.choices)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "school", "role"], name="unique_membership_role")]

    def __str__(self):
        return f"{self.user} · {self.get_role_display()} @ {self.school}"


class Classroom(SchoolScopedModel):
    """A Montessori class/environment, e.g. "Sunflower (3–6 yrs)"."""

    name = models.CharField(max_length=100)
    age_group = models.CharField(max_length=50, blank=True, help_text="e.g. 3–6 years")
    guides = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="classrooms")

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="unique_classroom_name_per_school")]

    def __str__(self):
        return self.name


class AccessRequest(SchoolScopedModel):
    """A parent whose number the school hasn't registered asks to join from the app.

    Anyone can send one, so nothing happens until a school admin checks it (e.g. calls the parent)
    and approves it by choosing the child. Approving creates the parent's login and sends the SMS invite.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    phone_number = models.CharField(max_length=16, db_index=True)
    full_name = models.CharField(max_length=150)
    child_name = models.CharField(max_length=150, help_text="As the parent typed it")
    relation = models.CharField(max_length=20, blank=True)
    message = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    handled_at = models.DateTimeField(null=True, blank=True)
    approved_child_id = models.UUIDField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.full_name} ({self.phone_number}) → {self.child_name} [{self.status}]"


class PilotRequest(BaseModel):
    """A school asks for a free KidSathi pilot from the SyntaxEdge website.

    Not tied to a School yet: we create the school account ourselves after calling them.
    Handled by the SyntaxEdge team in Django admin.
    """

    class Status(models.TextChoices):
        NEW = "new", "New"
        CONTACTED = "contacted", "Contacted"
        SCHEDULED = "scheduled", "Training scheduled"
        STARTED = "started", "Pilot started"
        DECLINED = "declined", "Not going ahead"

    class Role(models.TextChoices):
        PRINCIPAL = "principal", "Principal"
        OWNER = "owner", "Owner"
        TEACHER = "teacher", "Teacher"
        OTHER = "other", "Other"

    school_name = models.CharField(max_length=200)
    contact_name = models.CharField(max_length=150)
    role = models.CharField(max_length=12, choices=Role.choices, default=Role.PRINCIPAL)
    phone_number = models.CharField(max_length=16, db_index=True)
    email = models.EmailField(blank=True)
    province = models.CharField(max_length=40, blank=True)
    district = models.CharField(max_length=80)
    municipality = models.CharField(max_length=120, blank=True, help_text="Municipality or rural municipality")
    ward = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(33)]
    )
    children_count = models.PositiveIntegerField(null=True, blank=True)
    start_month = models.CharField(max_length=40, blank=True, help_text="When they want to start, as they wrote it")
    message = models.TextField(max_length=1000, blank=True)
    language = models.CharField(max_length=2, default="en", help_text="Website language they used (en/ne)")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW)
    notes = models.TextField(blank=True, help_text="Internal notes (calls, training date …)")
    school = models.ForeignKey(
        School,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pilot_requests",
        help_text="Set this once the school account is created",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.school_name} ({self.municipality or self.district}) – {self.contact_name} [{self.status}]"
