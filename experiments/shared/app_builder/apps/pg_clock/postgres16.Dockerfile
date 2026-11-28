# PostgreSQL 16 (postgres:16, 16.16, pinned by digest) with libfaketime preloaded: the clock stands still at the
# moment in /faketime/now, and is the real one while that file is missing (../pg_clock.py). libfaketime is built on
# the same Debian (bookworm) as the server, without its shared memory (FAKE_STATELESS).
FROM buildpack-deps@sha256:c82cc01646f8d244ddc4f095488f261cef7634d445dc5829fc67215bbec98ab8 AS faketime
COPY libfaketime-0.9.10.tar.gz /tmp/
RUN tar -C /tmp -xzf /tmp/libfaketime-0.9.10.tar.gz \
 && make -s -C /tmp/libfaketime-0.9.10/src FAKETIME_COMPILE_CFLAGS=-DFAKE_STATELESS >/dev/null

FROM postgres@sha256:07abc3f43c9395b0bdbbab36bc25ddb0e8d83cd4fcafb5fb7d6abe14ff156dd8
COPY --from=faketime /tmp/libfaketime-0.9.10/src/libfaketime.so.1 /usr/local/lib/faketime/libfaketime.so.1
ENV LD_PRELOAD=/usr/local/lib/faketime/libfaketime.so.1 FAKETIME_TIMESTAMP_FILE=/faketime/now \
    FAKETIME_CACHE_DURATION=1 FAKETIME_DONT_FAKE_MONOTONIC=1
