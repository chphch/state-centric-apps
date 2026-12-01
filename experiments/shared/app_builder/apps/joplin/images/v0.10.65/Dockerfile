# Joplin v0.10.65 headless terminal app. Build context: casablanca app-builder/joplin/ with the tag cloned (git clone --depth 1 --branch v0.10.65 https://github.com/laurent22/joplin.git src/v0.10.65): docker build -f images/v0.10.65/Dockerfile -t joplin-cli:v0.10.65 .
FROM node:8-stretch
RUN printf "deb http://archive.debian.org/debian stretch main\n" > /etc/apt/sources.list && apt-get -o Acquire::Check-Valid-Until=false update && apt-get install -y --no-install-recommends python build-essential libsecret-1-dev git rsync gettext && rm -rf /var/lib/apt/lists/*
COPY src/v0.10.65 /joplin
WORKDIR /joplin/CliClient
RUN npm install --unsafe-perm 2>&1 | tail -15
RUN npm rebuild sqlite3 --build-from-source 2>&1 | tail -3
ENV LANG=en_US.UTF-8
RUN bash build.sh 2>&1 | tail -15; ls build | head
RUN cd /joplin/CliClient && bash build-translation.sh 2>&1 | tail -3; ls /joplin/CliClient/build/lib/locales 2>&1 | head -3
