# wger 1.0 (2012-10-16, then called Workout Manager). The tag has no requirements file and no image; it is a Django
# project of the 1.4 series on Python 2 (django.conf.urls.patterns, user.get_profile(), TEMPLATE_* settings), run here
# with Django's own server. Versions, each for a reason:
# - Django 1.4.22, the last release of the 1.4 series (its security fixes; the tag predates it by three years);
# - psycopg2-binary 2.8.6, the last with Python 2.7 wheels, whose libpq speaks PostgreSQL 16's SCRAM passwords;
# - reportlab 3.4.0, the newest that still exports `cm` from reportlab.lib.pagesizes, which the app imports for its
#   PDFs (manager/pdf.py; with 3.5 every page fails to import its views: "cannot import name cm");
# - libfaketime is added, so wger_env.py serve can stop the app's clock at a twin run's moment.
# settings.py is the tag's settings.sample.py with settings_env.py appended (the database from the environment).
FROM python@sha256:cfa62318c459b1fde9e0841c619906d15ada5910d625176e24bf692cf8a2601d AS faketime
COPY libfaketime-0.9.10.tar.gz /tmp/
RUN tar -C /tmp -xzf /tmp/libfaketime-0.9.10.tar.gz && make -s -C /tmp/libfaketime-0.9.10/src >/dev/null

FROM python@sha256:cfa62318c459b1fde9e0841c619906d15ada5910d625176e24bf692cf8a2601d
RUN pip install -q --disable-pip-version-check Django==1.4.22 psycopg2-binary==2.8.6 reportlab==3.4.0 \
    2>&1 | grep -v "does not support wheel" || true
COPY --from=faketime /tmp/libfaketime-0.9.10/src/libfaketime.so.1 /usr/local/lib/faketime/libfaketime.so.1
COPY app /app
COPY settings.py /app/workout_manager/settings.py
WORKDIR /app
ENV PYTHONUNBUFFERED=1
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000", "--noreload"]
