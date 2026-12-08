from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("meetings", "0002_sessionparticipantlog"),
    ]

    operations = [
        migrations.CreateModel(
            name="LiveKitWebhookReceipt",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("event_id", models.CharField(max_length=128, unique=True)),
                ("event_type", models.CharField(max_length=80)),
                ("received_at", models.DateTimeField(auto_now_add=True)),
                ("processed_at", models.DateTimeField(blank=True, null=True)),
            ],
            options={
                "db_table": "livekit_webhook_receipts",
                "ordering": ["-received_at"],
                "indexes": [
                    models.Index(fields=["event_type", "received_at"], name="livekit_webhook_event_idx"),
                ],
            },
        ),
    ]
