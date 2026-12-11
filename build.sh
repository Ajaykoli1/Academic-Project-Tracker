#!/usr/bin/env bash
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate --noinput
python manage.py seed_demo_data

# Create the first admin from environment variables (Render free tier has no shell).
# Safe to re-run: if the admin already exists the command fails and we continue.
if [ -n "$ADMIN_USERNAME" ] && [ -n "$ADMIN_EMAIL" ] && [ -n "$ADMIN_PASSWORD" ]; then
  python manage.py create_admin_account \
    --username "$ADMIN_USERNAME" --email "$ADMIN_EMAIL" \
    --password-env ADMIN_PASSWORD || echo "Admin already exists, skipping."
fi
