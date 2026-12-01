#!/bin/sh
# The container's command: Zotero in Firefox 12 on the profile at /profile, under a virtual display, with the bridge
# extension and (when the release has them) the Zotero source in /zotero; then the HTTP door (proxy.py) on port 8000.
# Environment: ZOTERO_VERSION (the release's version, for the 1.0.0 shim), BRIDGE_TOKEN. The Zotero extension is
# found through the profile's extensions folder (zotero_env.py writes the pointer files).
Xvfb :9 -screen 0 1280x1024x24 -nolisten tcp >/dev/null 2>&1 &
sleep 1
export DISPLAY=:9
cd /opt/firefox
./firefox -no-remote -profile /profile about:blank >/profile/firefox.out 2>&1 &
exec python3 /opt/zt/proxy.py
