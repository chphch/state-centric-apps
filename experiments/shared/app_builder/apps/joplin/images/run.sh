#!/bin/sh
# The container's command: Joplin's Data REST API on the profile at /profile, behind proxy.js on port 8000 (release
# v1.4.10 and later), and with the proxy's command-line route when the container is started with CLI_COMMANDS. Release
# v0.10.65 has no server: its container is started with NO_SERVER=1 (only the proxy's command-line route, or, with no
# CLI_COMMANDS, nothing that answers) or, for the twin run's adapter, with `sleep` and each CLI command is run in it with
# `docker exec`. MAIN is the release's command-line entry point. Joplin's own output goes to /profile/server.out.
if [ "$NO_SERVER" != 1 ]; then
	node "$MAIN" --profile /profile server start > /profile/server.out 2>&1 &
fi
exec node /opt/jp/proxy.js
