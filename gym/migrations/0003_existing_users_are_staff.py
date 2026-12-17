from django.conf import settings
from django.db import migrations


def forwards(apps, schema_editor):
    """حسابات الأعضاء تبدأ مع هذه النسخة، فكل حساب موجود قبلها هو لموظف."""
    app, model = settings.AUTH_USER_MODEL.split(".")
    apps.get_model(app, model).objects.filter(member=None).update(is_staff=True)


class Migration(migrations.Migration):
    dependencies = [
        ("gym", "0002_member_app"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
