
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("scheduling", "0001_initial"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="classsession",
            name="meeting_link",
        ),
        migrations.RemoveField(
            model_name="timetable",
            name="meeting_link",
        ),
    ]
