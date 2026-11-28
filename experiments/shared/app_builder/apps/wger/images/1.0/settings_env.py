

# --- appended by apps/wger/images/1.0/settings_env.py (wger_env.py builds settings.py as settings.sample.py + this)
# ASCII only: Python 2 reads a file without an encoding line as ASCII. The sample leaves the database empty for the operator to fill: here it comes from the environment the container is
# started with (wger_env.py). ALLOWED_HOSTS, which Django 1.4.4 added after this release, takes the host the twin run
# calls the app by. TIME_ZONE stays the sample's None: the app then runs in the system's zone, the container's TZ.
import os
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql_psycopg2',
        'NAME': os.environ['DB_NAME'],
        'USER': os.environ['DB_USER'],
        'PASSWORD': os.environ['DB_PASSWORD'],
        'HOST': os.environ['DB_HOST'],
        'PORT': os.environ.get('DB_PORT', '5432'),
    }
}
ALLOWED_HOSTS = ['*']
