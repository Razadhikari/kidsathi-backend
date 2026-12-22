from rest_framework import serializers

from apps.accounts.serializers import PhoneField
from apps.schools.models import AccessRequest, Classroom, Membership, PilotRequest, School


class SchoolSerializer(serializers.ModelSerializer):
    class Meta:
        model = School
        fields = [
            "id",
            "name",
            "name_ne",
            "slug",
            "pan_number",
            "address",
            "district",
            "phone",
            "email",
            "established",
            "bank_name",
            "bank_branch",
            "bank_account_name",
            "bank_account_number",
            "wallet_info",
            "invoice_note",
            "plan",
            "is_active",
        ]
        read_only_fields = ["id", "plan", "is_active"]


class ClassroomSerializer(serializers.ModelSerializer):
    class Meta:
        model = Classroom
        fields = ["id", "name", "age_group", "guides"]
        read_only_fields = ["id"]

    def validate_guides(self, guides):
        school = self.context["school"]
        staff_ids = set(
            Membership.objects.filter(
                school=school, is_active=True, role__in=[Membership.Role.TEACHER, Membership.Role.SCHOOL_ADMIN]
            ).values_list("user_id", flat=True)
        )
        for g in guides:
            if g.id not in staff_ids:
                raise serializers.ValidationError("Guides must be teachers or admins at this school.")
        return guides


class MemberSerializer(serializers.ModelSerializer):
    user_id = serializers.UUIDField(source="user.id", read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    phone_number = serializers.CharField(source="user.phone_number", read_only=True)

    class Meta:
        model = Membership
        fields = ["id", "user_id", "full_name", "phone_number", "role", "is_active"]
        read_only_fields = fields


class InviteMemberSerializer(serializers.Serializer):
    phone_number = PhoneField()
    full_name = serializers.CharField(max_length=150)
    email = serializers.EmailField(required=False, allow_blank=True)
    role = serializers.ChoiceField(choices=Membership.Role.choices)


class PublicSchoolSerializer(serializers.ModelSerializer):
    """The little a stranger may see about a school: enough to pick the right one."""

    class Meta:
        model = School
        fields = ["id", "name", "name_ne", "district"]
        read_only_fields = fields


class AccessRequestCreateSerializer(serializers.Serializer):
    school = serializers.UUIDField()
    phone_number = PhoneField()
    full_name = serializers.CharField(max_length=150)
    child_name = serializers.CharField(max_length=150)
    relation = serializers.ChoiceField(
        choices=["mother", "father", "grandparent", "guardian", "other"], required=False, default="other"
    )
    message = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class AccessRequestSerializer(serializers.ModelSerializer):
    handled_by_name = serializers.CharField(source="handled_by.full_name", read_only=True, default=None)

    class Meta:
        model = AccessRequest
        fields = [
            "id",
            "phone_number",
            "full_name",
            "child_name",
            "relation",
            "message",
            "status",
            "handled_by_name",
            "handled_at",
            "approved_child_id",
            "created_at",
        ]
        read_only_fields = fields


class ApproveAccessSerializer(serializers.Serializer):
    child = serializers.UUIDField()
    relation = serializers.ChoiceField(choices=["mother", "father", "grandparent", "guardian", "other"])
    is_primary = serializers.BooleanField(default=False)


class PilotRequestCreateSerializer(serializers.ModelSerializer):
    """What the SyntaxEdge website sends when a school books a free pilot."""

    phone_number = PhoneField()
    children_count = serializers.IntegerField(min_value=1, max_value=5000, required=False, allow_null=True)

    class Meta:
        model = PilotRequest
        fields = [
            "school_name",
            "contact_name",
            "role",
            "phone_number",
            "email",
            "province",
            "district",
            "municipality",
            "ward",
            "children_count",
            "start_month",
            "message",
            "language",
        ]
        extra_kwargs = {"language": {"required": False}}

    def validate_language(self, value):
        return value if value in ("en", "ne") else "en"
