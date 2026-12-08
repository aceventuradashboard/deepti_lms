from django.contrib import admin

from apps.meetings.models import TeacherRoom, SessionParticipantLog, LiveKitWebhookReceipt


@admin.register(TeacherRoom)
class TeacherRoomAdmin(admin.ModelAdmin):
    list_display = ("teacher", "room_name", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("teacher__user__first_name", "teacher__user__last_name", "room_name")


@admin.register(SessionParticipantLog)
class SessionParticipantLogAdmin(admin.ModelAdmin):
    list_display = (
        "session", "participant_name", "participant_role", "joined_at",
        "left_at", "duration_seconds",
    )
    list_filter = ("participant_role",)
    search_fields = ("participant_name", "participant_identity")
    readonly_fields = ("session", "participant_identity", "participant_name", "participant_role", "joined_at", "left_at", "duration_seconds", "created_at")


@admin.register(LiveKitWebhookReceipt)
class LiveKitWebhookReceiptAdmin(admin.ModelAdmin):
    list_display = ("event_id", "event_type", "received_at", "processed_at")
    list_filter = ("event_type",)
    search_fields = ("event_id",)
    readonly_fields = ("event_id", "event_type", "received_at", "processed_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
