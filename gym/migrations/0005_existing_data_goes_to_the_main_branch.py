"""البيانات الموجودة قبل الفروع تصير في «الفرع الرئيسي»، وحسابات الموظفين الموجودة تصير مالكين."""
from django.db import migrations


def forwards(apps, schema_editor):
    Branch = apps.get_model("gym", "Branch")
    Staff = apps.get_model("gym", "Staff")
    User = apps.get_model("auth", "User")
    models = [apps.get_model("gym", n) for n in ("Member", "Trainer", "Door", "GymClass", "Attendance")]
    if any(m.objects.exists() for m in models) or User.objects.filter(is_staff=True).exists():
        main = Branch.objects.order_by("id").first() or Branch.objects.create(name="الفرع الرئيسي")
        for m in models:
            m.objects.filter(branch__isnull=True).update(branch=main)
    for user in User.objects.filter(is_staff=True, staff__isnull=True):
        name = f"{user.first_name} {user.last_name}".strip() or user.username
        Staff.objects.create(user=user, full_name=name, role="owner")


class Migration(migrations.Migration):
    dependencies = [("gym", "0004_branches_and_staff")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
