# The environment's image of Joplin v1.4.10 (apps/joplin/joplin_env.py builds it): the release's headless terminal app (the
# image joplin-cli:v1.4.10, built from ./Dockerfile) with libfaketime 0.9.10 added, so the app's clock can stand still at
# an experiment's moment (docker run -e LD_PRELOAD=/usr/local/lib/faketime/libfaketime.so.1 -e FAKETIME=...), and the
# request forwarder and start script of ../proxy.js and ../run.sh and the command-line preload ../cli-headless.js
# (used by v0.10.65 only). One bug of the release is fixed (the port follows the fixed app, ../../../../README.md §옮기기;
# the API agent's instances run this image too):
#   Note.save and Note.batchDelete call ItemChange.add without await, so the record of the change (the item_changes row
#   that sync and the search index read) is written in the background. A command-line command ends the process when
#   its work is done, and a record still waiting is lost, in a timing-dependent way (a twin run of 2026-11-30 lost the
#   row of mknote and kept that of mv). The release's own helper for this, ItemChange.waitForAllSaved, is never called
#   by the commands. Now both call sites await the record; the Data API's server, which never exits, behaves as before.
FROM joplin-cli:v1.4.10
COPY libfaketime-0.9.10.tar.gz /tmp/
RUN tar -C /tmp -xzf /tmp/libfaketime-0.9.10.tar.gz && make -s -C /tmp/libfaketime-0.9.10/src >/dev/null \
    && mkdir -p /usr/local/lib/faketime && cp /tmp/libfaketime-0.9.10/src/libfaketime.so.1 /usr/local/lib/faketime/ \
    && rm -rf /tmp/libfaketime-0.9.10 /tmp/libfaketime-0.9.10.tar.gz
COPY proxy.js run.sh cli-headless.js /opt/jp/
RUN sed -i 's/^\(\t*\)ItemChange\.add(BaseModel\.TYPE_NOTE/\1await ItemChange.add(BaseModel.TYPE_NOTE/' /joplin/packages/lib/models/Note.js \
    && test "$(grep -c 'await ItemChange.add(BaseModel.TYPE_NOTE' /joplin/packages/lib/models/Note.js)" = 2
