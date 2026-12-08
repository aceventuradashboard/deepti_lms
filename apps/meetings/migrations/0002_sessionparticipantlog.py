import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("meetings", "0001_initial"),
        ("scheduling", "0004_classsession_livekit_room_name"),
    ]

    operations = [
        migrations.CreateModel(
            name="SessionParticipantLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("participant_identity", models.CharField(db_index=True, max_length=180)),
                ("participant_name", models.CharField(blank=True, max_length=180)),
                ("participant_role", models.CharField(choices=[("TEACHER", "Teacher"), ("STUDENT", "Student"), ("ADMIN", "Admin")], max_length=12)),
                ("joined_at", models.DateTimeField()),
                ("left_at", models.DateTimeField(blank=True, null=True)),
                ("duration_seconds", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("session", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="participant_logs", to="scheduling.classsession")),
            ],
            options={
                "db_table": "session_participant_logs",
                "ordering": ["joined_at"],
                "indexes": [
                    models.Index(fields=["session", "participant_role", "joined_at"], name="session_part_sessio_8b47c1_idx"),
                    models.Index(fields=["session", "participant_identity", "left_at"], name="session_part_sessio_90a71e_idx"),
                ],
            },
        ),
    ]
