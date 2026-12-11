"""
WSGI config for config project.

Exposes both `application` (standard WSGI / Gunicorn) and `app` (Vercel Python runtime).
"""

import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_wsgi_application()
app = application

# Auto-initialize an empty cloud PostgreSQL or serverless SQLite database on cold start
if os.getenv('DATABASE_URL') or os.getenv('VERCEL'):
    try:
        from django.db import connection
        if 'accounts_user' not in connection.introspection.table_names():
            from django.core.management import call_command
            call_command('migrate', interactive=False)
            if os.getenv('DEMO_ACCOUNT_PASSWORD'):
                call_command('seed_demo_data', with_demo_accounts=True)
            else:
                call_command('seed_demo_data')
    except Exception:
        pass
