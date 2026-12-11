import getpass
import os
from django.core.management.base import BaseCommand, CommandError
from accounts.models import AdminProfile, User


class Command(BaseCommand):
    help = 'Securely create an Administrator / Superuser account without hardcoding credentials.'

    def add_arguments(self, parser):
        parser.add_argument('--username', type=str, help='Admin username')
        parser.add_argument('--email', type=str, help='Admin email')
        parser.add_argument('--name', type=str, default='Project Administrator', help='Full name')
        parser.add_argument('--designation', type=str, default='Project Coordinator')
        parser.add_argument(
            '--password-env',
            type=str,
            default='',
            help='Optional environment variable name containing the admin password',
        )

    def handle(self, *args, **options):
        username = options['username'] or input('Admin Username: ').strip()
        email = options['email'] or input('Admin Email: ').strip()
        if not username or not email:
            raise CommandError('Username and email are required.')

        password = None
        if options['password_env']:
            password = os.getenv(options['password_env'])
        if not password:
            password = getpass.getpass('Admin Password: ')
            confirm = getpass.getpass('Confirm Password: ')
            if password != confirm:
                raise CommandError('Passwords do not match.')
        if not password or len(password) < 8:
            raise CommandError('Password must be at least 8 characters long.')

        if User.objects.filter(username=username).exists():
            raise CommandError(f'User "{username}" already exists.')

        parts = options['name'].split(' ', 1)
        user = User.objects.create_superuser(
            username=username,
            email=email,
            password=password,
            first_name=parts[0],
            last_name=parts[1] if len(parts) > 1 else '',
            role=User.ROLE_ADMIN,
            approval_status=User.APPROVAL_APPROVED,
        )
        AdminProfile.objects.get_or_create(
            user=user,
            defaults={'designation': options['designation']},
        )
        self.stdout.write(self.style.SUCCESS(f'Administrator account "{username}" created successfully.'))
