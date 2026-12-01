# Immich v1.105.1's server as the release publishes it (ghcr.io/immich-app/immich-server:v1.105.1, pinned by digest),
# with libfaketime added so immich_env.py serve can stop the app's clock at a twin run's moment, and four bugs of the
# release fixed in its compiled code (patches.js; what and why: ../../patches/README.md). Nothing else changes: the
# container runs the release's own start.sh. libfaketime is built for the image's Debian 12 (glibc)
# without its shared memory (FAKE_STATELESS): a moment that stands still needs none.
FROM buildpack-deps@sha256:c82cc01646f8d244ddc4f095488f261cef7634d445dc5829fc67215bbec98ab8 AS faketime
COPY libfaketime-0.9.10.tar.gz /tmp/
RUN tar -C /tmp -xzf /tmp/libfaketime-0.9.10.tar.gz \
 && make -s -C /tmp/libfaketime-0.9.10/src FAKETIME_COMPILE_CFLAGS=-DFAKE_STATELESS >/dev/null

FROM ghcr.io/immich-app/immich-server@sha256:658b40420d7a39d6eb34c797cec8d36ff315f5adb168301aaf27dc4eafc8e228
COPY --from=faketime /tmp/libfaketime-0.9.10/src/libfaketime.so.1 /usr/local/lib/faketime/libfaketime.so.1
COPY patches.js /tmp/patches.js
RUN node /tmp/patches.js && rm /tmp/patches.js
# The moment is read from the clock volume's file; no file is the real clock (immich_env.py, "Time")
ENV LD_PRELOAD=/usr/local/lib/faketime/libfaketime.so.1 FAKETIME_TIMESTAMP_FILE=/faketime/now \
    FAKETIME_CACHE_DURATION=1 FAKETIME_DONT_FAKE_MONOTONIC=1
