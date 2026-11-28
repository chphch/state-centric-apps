# TimescaleDB 2.13.0 on PostgreSQL 16 (pinned by digest; the image is Alpine) with libfaketime preloaded: the clock
# stands still at the moment in /faketime/now, and is the real one while that file is missing (../pg_clock.py).
# libfaketime is built on the image itself, against its musl, without its shared memory (FAKE_STATELESS).
FROM timescale/timescaledb@sha256:a5caae17877a66defb797ccf1d402847802e5c337859a1ddbb7405c0ba373f17 AS faketime
COPY libfaketime-0.9.10.tar.gz /tmp/
RUN apk add --no-cache build-base >/dev/null && tar -C /tmp -xzf /tmp/libfaketime-0.9.10.tar.gz \
 && make -s -C /tmp/libfaketime-0.9.10/src FAKETIME_COMPILE_CFLAGS=-DFAKE_STATELESS >/dev/null

FROM timescale/timescaledb@sha256:a5caae17877a66defb797ccf1d402847802e5c337859a1ddbb7405c0ba373f17
COPY --from=faketime /tmp/libfaketime-0.9.10/src/libfaketime.so.1 /usr/local/lib/faketime/libfaketime.so.1
ENV LD_PRELOAD=/usr/local/lib/faketime/libfaketime.so.1 FAKETIME_TIMESTAMP_FILE=/faketime/now \
    FAKETIME_CACHE_DURATION=1 FAKETIME_DONT_FAKE_MONOTONIC=1
