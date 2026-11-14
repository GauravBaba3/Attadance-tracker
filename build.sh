#!/usr/bin/env bash

set -euo pipefail

echo "Installing project dependencies..."

python -m pip install -r requirements.txt

echo "Running Django static file collection..."

python manage.py collectstatic --noinput

echo "Applying pending database migrations..."

python manage.py migrate --noinput

echo "Render build completed successfully."
