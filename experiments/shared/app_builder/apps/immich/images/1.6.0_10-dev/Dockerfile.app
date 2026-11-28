# Immich v1.6.0_10-dev's server as its author published it on Docker Hub (altran1502/immich-server:v1.6.0_10-dev,
# pinned by digest; the release's compose file builds the same source, and ghcr.io has no image of this tag).
# Differences, each for a reason:
# - the TypeScript is compiled once here (`npm run build`, the first half of the release's entrypoint.sh) and the
#   container runs the second half (`node dist/main`, npm's start:prod): the entrypoint compiles at every start, and
#   a twin run restarts the app for each copy of the database;
# - libfaketime is added so immich_env.py serve can stop the app's clock, built for the image's Alpine 3.14 (musl)
#   without its shared memory (FAKE_STATELESS);
# - the *.patch files beside this one fix three bugs of the release before it is compiled (PATCHES.md says what and
#   why): the port follows the fixed app (../../../../README.md §옮기기).
FROM alpine@sha256:0f2d5c38dd7a4f4f733e688e3a6733cb5ab1ac6e3cb4603a5dd564e5bfb80eed AS faketime
RUN apk add --no-cache build-base >/dev/null
COPY libfaketime-0.9.10.tar.gz /tmp/
RUN tar -C /tmp -xzf /tmp/libfaketime-0.9.10.tar.gz \
 && make -s -C /tmp/libfaketime-0.9.10/src FAKETIME_COMPILE_CFLAGS=-DFAKE_STATELESS >/dev/null

FROM altran1502/immich-server@sha256:24b6fef1cc78ff086285ee3ef7c9f1f78e4bfd9de19d469afbc0e5022d34dcfb
COPY --from=faketime /tmp/libfaketime-0.9.10/src/libfaketime.so.1 /usr/local/lib/faketime/libfaketime.so.1
WORKDIR /usr/src/app
COPY *.patch /tmp/patches/
RUN for p in /tmp/patches/*.patch; do patch -p1 -i "$p" || exit 1; done
RUN npm run build >/dev/null
ENV LD_PRELOAD=/usr/local/lib/faketime/libfaketime.so.1 FAKETIME_TIMESTAMP_FILE=/faketime/now \
    FAKETIME_CACHE_DURATION=1 FAKETIME_DONT_FAKE_MONOTONIC=1
CMD ["node", "dist/main"]
