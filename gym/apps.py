from django.apps import AppConfig
from django.db.models.signals import post_delete


def delete_login(sender, instance, **kwargs):
    if instance.user_id:
        instance.user.delete()


class GymConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gym"
    verbose_name = "الصالة الرياضية"

    def ready(self):
        post_delete.connect(delete_login, sender=self.get_model("Member"), dispatch_uid="gym.delete_login")
