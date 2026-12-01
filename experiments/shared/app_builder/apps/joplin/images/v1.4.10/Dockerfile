# Joplin v1.4.10 headless terminal app. Build context: casablanca app-builder/joplin/ with the tag cloned (git clone --depth 1 --branch v1.4.10 https://github.com/laurent22/joplin.git src/v1.4.10): docker build -f images/v1.4.10/Dockerfile -t joplin-cli:v1.4.10 .
FROM node:12-buster
RUN printf "deb http://archive.debian.org/debian buster main\n" > /etc/apt/sources.list && apt-get -o Acquire::Check-Valid-Until=false update && apt-get install -y --no-install-recommends python3 build-essential libsecret-1-dev git rsync && rm -rf /var/lib/apt/lists/*
COPY src/v1.4.10 /joplin
WORKDIR /joplin
RUN npm install --unsafe-perm 2>&1 | tail -30
WORKDIR /joplin/packages/app-cli
RUN npx gulp build 2>&1 | tail -10; ls build | head
