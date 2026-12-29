import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        "Create an admin from DJANGO_SUPERUSER_USERNAME and DJANGO_SUPERUSER_PASSWORD. "
        "Does nothing if they are not set or the user already exists."
    )

    def handle(self, *args, **options):
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME")
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD")
        if not username or not password:
            self.stdout.write("No admin details set, skipping.")
            return

        User = get_user_model()
        if User.objects.filter(username=username).exists():
            self.stdout.write("Admin already exists, skipping.")
            return

        User.objects.create_superuser(username=username, password=password)
        self.stdout.write("Admin created.")
