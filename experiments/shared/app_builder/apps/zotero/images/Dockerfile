# Zotero (a Firefox extension) in Firefox 12 under a virtual display, for both measured releases (1.0.0 and 3.0.8):
# docker build -f images/Dockerfile -t zotero-ff12 images/    (zotero_env.py builds it when it is not there)
# Firefox 12 is the newest Firefox 3.0.8's install.rdf allows (maxVersion 15.0a1) and the oldest this container runs:
# Firefox 2 (1.0.0's own host) and 3.6 exit at start here (see README.md §Firefox).
FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl bzip2 xvfb xauth libgtk2.0-0 libdbus-glib-1-2 libxt6 libasound2 libxrender1 libstdc++6 python3 sqlite3 procps libfaketime && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL https://archive.mozilla.org/pub/firefox/releases/12.0/linux-x86_64/en-US/firefox-12.0.tar.bz2 | tar -xj -C /opt
RUN mkdir -p /tmp/.X11-unix && chmod 1777 /tmp/.X11-unix
