# ListenBrainz v-2022-03-16.0 as the release's own Dockerfile builds its development image (the `listenbrainz-base`
# and `listenbrainz-dev` stages at the tag): metabrainz/python 3.7-20210115, the release's requirements.txt and
# requirements_development.txt, the code at /code/listenbrainz. Differences, each for a reason:
# - the PostgreSQL client's apt line points at apt-archive.postgresql.org: the tag's line (xenial-pgdg on
#   apt.postgresql.org) no longer resolves, as xenial left that archive;
# - dockerize and sentry-cli are not downloaded: nothing this environment runs uses them (the release's compose file
#   starts each service with its own command);
# - the docs' requirements and the front-end (npm) are not installed: the API and the writers do not use them;
# - config.py is the tag's config.py.sample with config_env.py appended (lb_env.py makes it when it builds), so the
#   services and the database are read from the environment;
# - libfaketime is added, so lb_env.py serve can stop the app's clock at a twin run's moment;
# - app.patch fixes four bugs of the release (../../patches/README.md): the writer dropped a listen whose
#   release_name is null, with its whole batch; recordings added beyond a playlist's end left a gap in its positions;
#   a playlist's creator listed in another letter case became its collaborator; and a playing-now's duration that is
#   not a whole number of seconds above zero left the playing-now without expiry.
FROM metabrainz/python@sha256:e203334b201cfb7df0f2d58965cebe50e9fcc106e6f061d7d48494b8948bea5c AS faketime
RUN apt-get update && apt-get install -y --no-install-recommends build-essential && rm -rf /var/lib/apt/lists/*
COPY libfaketime-0.9.10.tar.gz /tmp/
RUN tar -C /tmp -xzf /tmp/libfaketime-0.9.10.tar.gz && make -s -C /tmp/libfaketime-0.9.10/src >/dev/null

FROM metabrainz/python@sha256:e203334b201cfb7df0f2d58965cebe50e9fcc106e6f061d7d48494b8948bea5c
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /usr/share/ca-certificates/mozilla/DST_Root_CA_X3.crt \
    && update-ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential git libffi-dev libpq-dev libssl-dev pxz \
                       redis-tools rsync uuid \
    && rm -rf /var/lib/apt/lists/*
RUN curl https://www.postgresql.org/media/keys/ACCC4CF8.asc | apt-key add -
ENV PG_MAJOR 12
RUN echo 'deb http://apt-archive.postgresql.org/pub/repos/apt/ xenial-pgdg main' $PG_MAJOR > /etc/apt/sources.list.d/pgdg.list
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client-$PG_MAJOR \
    && rm -rf /var/lib/apt/lists/*
RUN mkdir -p /code/listenbrainz /static
WORKDIR /code/listenbrainz
RUN pip3 install pip==21.0.1
COPY app/requirements.txt app/requirements_development.txt /code/listenbrainz/
RUN pip3 install --no-cache-dir -r requirements.txt && pip3 install --no-cache-dir -r requirements_development.txt
COPY --from=faketime /tmp/libfaketime-0.9.10/src/libfaketime.so.1 /usr/local/lib/faketime/libfaketime.so.1
COPY app /code/listenbrainz
COPY app.patch /tmp/app.patch
RUN git apply /tmp/app.patch && rm /tmp/app.patch
COPY config.py /code/listenbrainz/listenbrainz/config.py
ENV PYTHONUNBUFFERED=1
