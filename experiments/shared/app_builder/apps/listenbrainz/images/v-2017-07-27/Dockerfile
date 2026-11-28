# ListenBrainz v-2017-07-27 as the release's own Dockerfile builds it: metabrainz/python 3.6, MessyBrainz installed
# from its repository, the release's requirements.txt, the code at /code/listenbrainz. Differences, each for a reason:
# - MessyBrainz is pinned to 6ea18d4851e9 (2017-06-07), its master's last commit before the release (2017-07-28):
#   the tag clones master, so a build today would install a later MessyBrainz;
# - the PostgreSQL key is fetched over HTTPS (the tag's keyserver, ha.pool.sks-keyservers.net, is gone) and its apt
#   line points at apt-archive.postgresql.org's xenial-pgdg, which still serves 9.5 (the tag's jessie line does not);
# - dockerize is not downloaded: nothing this environment runs uses it (each service starts with its own command);
# - config.py is the tag's config.py.sample with config_env.py appended (lb_env.py makes it when it builds), so the
#   services and the database are read from the environment;
# - libfaketime is added, so lb_env.py serve can stop the app's clock at a twin run's moment;
# - app.patch fixes three bugs of the release in the Last.fm-compatible /2.0/ path (../../patches/README.md): it
#   passed the session's User object where insert_payload expects the user's row, so every scrobble failed with a 500;
#   it passed its listen types as strings where the code compares the native API's integers, so a now playing was
#   stored as a listen and a scrobble skipped validation; and with format=json it answered 500 after storing the
#   write (a dict changed while iterated over) and made a scrobble's `format` a listen of its own.
FROM metabrainz/python@sha256:29ca1b5b560edc23731a9b0c29283da104084698ec8eee86cdca353e88a9c07f AS faketime
RUN apt-get update && apt-get install -y --no-install-recommends build-essential && rm -rf /var/lib/apt/lists/*
COPY libfaketime-0.9.10.tar.gz /tmp/
RUN tar -C /tmp -xzf /tmp/libfaketime-0.9.10.tar.gz && make -s -C /tmp/libfaketime-0.9.10/src >/dev/null

FROM metabrainz/python@sha256:29ca1b5b560edc23731a9b0c29283da104084698ec8eee86cdca353e88a9c07f
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential redis-tools git libpq-dev libffi-dev \
    && rm -rf /var/lib/apt/lists/*
RUN curl -sk https://www.postgresql.org/media/keys/ACCC4CF8.asc | apt-key add -
ENV PG_MAJOR 9.5
RUN echo 'deb http://apt-archive.postgresql.org/pub/repos/apt/ xenial-pgdg main' $PG_MAJOR > /etc/apt/sources.list.d/pgdg.list
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client-$PG_MAJOR \
    && rm -rf /var/lib/apt/lists/*
RUN mkdir /code
WORKDIR /code
RUN pip3 install setuptools==36.0.1
RUN git clone https://github.com/metabrainz/messybrainz-server.git messybrainz \
    && git -C messybrainz checkout -q 6ea18d4851e905eaa32df3cff4cf81037b8c5793
WORKDIR /code/messybrainz
RUN pip3 install -r requirements.txt && python3 setup.py install
RUN mkdir /code/listenbrainz
WORKDIR /code/listenbrainz
COPY app/requirements.txt /code/listenbrainz/
RUN pip3 install -r requirements.txt
COPY --from=faketime /tmp/libfaketime-0.9.10/src/libfaketime.so.1 /usr/local/lib/faketime/libfaketime.so.1
COPY app /code/listenbrainz
COPY app.patch /tmp/app.patch
RUN git apply /tmp/app.patch && rm /tmp/app.patch
COPY config.py /code/listenbrainz/listenbrainz/config.py
RUN mkdir -p /logs
ENV PYTHONUNBUFFERED=1
