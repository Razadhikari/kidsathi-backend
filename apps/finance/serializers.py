from django.utils import timezone
from rest_framework import serializers

from apps.core.nepali_date import from_bs, to_bs
from apps.finance.models import Expense, ExpenseCategory


class ExpenseCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ExpenseCategory
        fields = ["id", "name", "name_ne", "is_active"]

    def validate_name(self, value):
        school = self.context["school"]
        clash = ExpenseCategory.objects.filter(school=school, name__iexact=value.strip())
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError("A category with this name already exists.")
        return value.strip()


class ExpenseSerializer(serializers.ModelSerializer):
    """`spent_on` is an AD date; you may send `spent_on_bs` ("2083-09-07") instead."""

    spent_on = serializers.DateField(required=False)
    spent_on_bs = serializers.CharField(required=False, write_only=True)
    spent_on_bs_display = serializers.SerializerMethodField()
    category_name = serializers.CharField(source="category.name", read_only=True)
    category_name_ne = serializers.CharField(source="category.name_ne", read_only=True)
    method_label = serializers.CharField(source="get_method_display", read_only=True)
    recorded_by_name = serializers.CharField(source="recorded_by.full_name", read_only=True, default="")

    class Meta:
        model = Expense
        fields = [
            "id",
            "category",
            "category_name",
            "category_name_ne",
            "amount",
            "spent_on",
            "spent_on_bs",
            "spent_on_bs_display",
            "method",
            "method_label",
            "paid_to",
            "description",
            "reference",
            "recorded_by_name",
            "created_at",
        ]
        read_only_fields = ["created_at"]

    def get_spent_on_bs_display(self, obj):
        return to_bs(obj.spent_on)

    def validate_category(self, category):
        if category.school_id != self.context["school"].id:
            raise serializers.ValidationError("Unknown category.")
        if not category.is_active and (self.instance is None or self.instance.category_id != category.id):
            raise serializers.ValidationError("This category is turned off.")
        return category

    def validate(self, attrs):
        bs = attrs.pop("spent_on_bs", None)
        if bs:
            try:
                attrs["spent_on"] = from_bs(bs)
            except ValueError:
                raise serializers.ValidationError({"spent_on_bs": "Not a valid Nepali date (YYYY-MM-DD)."}) from None
        if self.instance is None:
            attrs.setdefault("spent_on", timezone.localdate())
        if attrs.get("spent_on") and attrs["spent_on"] > timezone.localdate():
            raise serializers.ValidationError({"spent_on": "The date can't be in the future."})
        return attrs


class FeeReminderSerializer(serializers.Serializer):
    children = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=500)
