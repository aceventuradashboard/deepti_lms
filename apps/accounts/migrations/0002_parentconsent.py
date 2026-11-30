from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0001_initial'),
        ('students', '0005_alter_studentsubjectteacher_enrollment_advance_amount'),
    ]
    operations = [
        migrations.CreateModel(
            name='ParentConsent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('privacy_notice_version', models.CharField(max_length=30)),
                ('consent_granted', models.BooleanField(default=False)),
                ('guardian_relationship', models.CharField(blank=True, max_length=80)),
                ('verification_method', models.CharField(blank=True, max_length=120)),
                ('class_recording_consent', models.BooleanField(default=False)),
                ('promotional_media_consent', models.BooleanField(default=False)),
                ('third_party_optional_consent', models.BooleanField(default=False)),
                ('granted_at', models.DateTimeField(blank=True, null=True)),
                ('withdrawn_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('parent', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='student_consents', to=settings.AUTH_USER_MODEL)),
                ('student', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='parent_consents', to='students.student')),
            ],
            options={'db_table': 'parent_consents', 'ordering': ['-created_at']},
        ),
        migrations.AddIndex(model_name='parentconsent', index=models.Index(fields=['parent', 'student', 'privacy_notice_version'], name='parent_cons_parent__idx')),
    ]
