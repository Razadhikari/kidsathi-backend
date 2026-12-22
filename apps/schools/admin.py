from django.contrib import admin

from apps.schools.models import AccessRequest, Classroom, Membership, PilotRequest, School


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 0
    autocomplete_fields = ["user"]


@admin.register(School)
class SchoolAdmin(admin.ModelAdmin):
    list_display = ["name", "district", "plan", "is_active", "created_at"]
    list_filter = ["plan", "is_active", "district"]
    search_fields = ["name", "name_ne", "slug", "pan_number"]
    prepopulated_fields = {"slug": ("name",)}
    inlines = [MembershipInline]


@admin.register(Classroom)
class ClassroomAdmin(admin.ModelAdmin):
    list_display = ["name", "school", "age_group"]
    list_filter = ["school"]
    filter_horizontal = ["guides"]


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ["user", "school", "role", "is_active"]
    list_filter = ["role", "is_active", "school"]
    search_fields = ["user__phone_number", "user__full_name"]


@admin.register(AccessRequest)
class AccessRequestAdmin(admin.ModelAdmin):
    list_display = ["full_name", "phone_number", "child_name", "school", "status", "created_at"]
    list_filter = ["status", "school"]
    search_fields = ["phone_number", "full_name", "child_name"]


@admin.register(PilotRequest)
class PilotRequestAdmin(admin.ModelAdmin):
    list_display = [
        "school_name",
        "municipality",
        "district",
        "contact_name",
        "phone_number",
        "children_count",
        "start_month",
        "status",
        "created_at",
    ]
    list_filter = ["status", "province", "district", "language"]
    list_editable = ["status"]
    search_fields = ["school_name", "contact_name", "phone_number", "email", "municipality"]
    readonly_fields = ["created_at", "updated_at"]
    autocomplete_fields = ["school"]
