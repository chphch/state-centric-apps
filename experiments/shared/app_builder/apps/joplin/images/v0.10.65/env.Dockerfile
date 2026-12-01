# The environment's image of Joplin v0.10.65 (apps/joplin/joplin_env.py builds it): the release's headless terminal app (the
# image joplin-cli:v0.10.65, built from ./Dockerfile) with libfaketime 0.9.10 added, so the app's clock can stand still at
# an experiment's moment (docker run -e LD_PRELOAD=/usr/local/lib/faketime/libfaketime.so.1 -e FAKETIME=...), and the
# request forwarder and start script of ../proxy.js and ../run.sh and the command-line preload ../cli-headless.js
# (used by v0.10.65 only). Nothing of the app is changed.
FROM joplin-cli:v0.10.65
COPY libfaketime-0.9.10.tar.gz /tmp/
RUN tar -C /tmp -xzf /tmp/libfaketime-0.9.10.tar.gz && make -s -C /tmp/libfaketime-0.9.10/src >/dev/null \
    && mkdir -p /usr/local/lib/faketime && cp /tmp/libfaketime-0.9.10/src/libfaketime.so.1 /usr/local/lib/faketime/ \
    && rm -rf /tmp/libfaketime-0.9.10 /tmp/libfaketime-0.9.10.tar.gz
COPY proxy.js run.sh cli-headless.js /opt/jp/
