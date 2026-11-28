# wger 2.0 as the release's own image builds it (extras/docker/development/Dockerfile at the tag): Python 3.8 (the
# release's image is Ubuntu 20.04's), the release's requirements_prod.txt, `setup.py develop`, and the release's
# docker settings.py, which reads the database and the cache from the environment. Differences, each for a reason:
# - dependencies resolve as of the release day (uv --exclude-newer): the requirements give ranges (Django~=3.1.8), and
#   today's newest versions in them are not what the release ran; this gives Django 3.1.8 and DRF 3.12.4;
# - the release's JavaScript and CSS (yarn) are not built: the API and the server-rendered forms that make the user and
#   the token (wger_env.py) do not need them;
# - libfaketime is added, so wger_env.py serve can stop the app's clock at a twin run's moment;
# - the ingredient fixtures that `wger load-online-fixtures` downloads from wger-project/data's master (README.md at
#   the tag, an install step) come from that repository's last commit before the release (wger_env.py DATA_COMMIT),
#   checked by sha256 when the build context is made;
# - three bugs of the release are fixed by the *.patch files beside this one, so the API agent and the port both run
#   on the fixed app (../../../../README.md §옮기기: a bug is the app's code contradicting itself; the port follows the
#   fixed app). Each was found by step 1 of the port, which reads the code:
#   until-failure.patch: Setting.save and WorkoutLog.save compare the RepetitionUnit object with 2, which is never
#     equal, so "Until Failure" never sets reps to 1 as their comments say; the same file compares repetition_unit_id
#     elsewhere (Setting's description text). Now they compare repetition_unit_id.
#   birthdate-leap-day.patch: birthdate_validator adds 10 and 100 years with date.replace, which raises ValueError
#     (a server error, not a validation error) for 29 February when the target year has none. Now that day is
#     28 February in such a year; every other birthdate is judged as before.
#   nutritional-values-owner.patch: the nutritional_values reads of a plan, a meal and a meal item load the row by id
#     with no owner filter, so a user reads another user's values, while the same viewsets' other reads
#     (get_log_overview) and the log item's nutritional_values filter by the user. Now these three do too (404).
FROM python@sha256:d411270700143fa2683cc8264d9fa5d3279fd3b6afff62ae81ea2f9d070e390c AS faketime
COPY libfaketime-0.9.10.tar.gz /tmp/
RUN tar -C /tmp -xzf /tmp/libfaketime-0.9.10.tar.gz && make -s -C /tmp/libfaketime-0.9.10/src >/dev/null

FROM python@sha256:d411270700143fa2683cc8264d9fa5d3279fd3b6afff62ae81ea2f9d070e390c
COPY --from=ghcr.io/astral-sh/uv@sha256:7bff3c3776ec467fc1437960f2c469d8beb30f536a6465a3350c647ccd260ec2 /uv /usr/local/bin/uv
COPY --from=faketime /tmp/libfaketime-0.9.10/src/libfaketime.so.1 /usr/local/lib/faketime/libfaketime.so.1
COPY app /home/wger/src
COPY fixtures-online /home/wger/fixtures-online
COPY *.patch /home/wger/patches/
WORKDIR /home/wger/src
RUN for p in /home/wger/patches/*.patch; do patch -p1 --forward --silent < "$p" || exit 1; done
RUN uv pip install --system --exclude-newer 2021-05-02T00:00:00Z -r requirements_prod.txt \
 && python setup.py -q develop --no-deps \
 && cp extras/docker/development/settings.py /home/wger/src/settings.py \
 && mkdir -p /home/wger/media /home/wger/static /home/wger/db
ENV PYTHONUNBUFFERED=1
# The release's entrypoint runs gunicorn when WGER_USE_GUNICORN is True; one worker, so the process-local parts of the
# app agree between requests
CMD ["gunicorn", "wger.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "4"]
