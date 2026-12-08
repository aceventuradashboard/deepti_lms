from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("scheduling", "0003_classsession_cancelled_at_classsession_cancelled_by_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="classsession",
            name="livekit_room_name",
            field=models.CharField(blank=True, db_index=True, max_length=180, null=True, unique=True),
        ),
    ]
