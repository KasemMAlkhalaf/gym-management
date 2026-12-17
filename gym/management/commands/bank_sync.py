import sys

from django.core.management.base import BaseCommand

from gym import billing


class Command(BaseCommand):
    help = "الخصم التلقائي للاشتراكات المستحقة ومتابعة دفعات ترياق بنك (يعمل كل 5 دقائق)"

    def handle(self, *args, **opts):
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        r = billing.sync()
        self.stdout.write(f"renewed={r['renewed']} failed={r['failed']} checked={r['checked']}")
