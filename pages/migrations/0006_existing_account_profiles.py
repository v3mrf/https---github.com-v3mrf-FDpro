from django.conf import settings
from django.db import migrations


def create_existing_profiles(apps, schema_editor):
    User = apps.get_model(*settings.AUTH_USER_MODEL.split('.'))
    UserProfile = apps.get_model('pages', 'UserProfile')
    database = schema_editor.connection.alias
    UserProfile.objects.using(database).bulk_create(
        [UserProfile(user_id=user_id, role='customer')
         for user_id in User.objects.using(database).values_list('pk', flat=True)],
        ignore_conflicts=True,
    )


class Migration(migrations.Migration):
    dependencies = [
        ('pages', '0005_account_roles'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(create_existing_profiles, migrations.RunPython.noop),
    ]
