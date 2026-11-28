# The sandbox an agent's code runs in (../sandbox.py): Python 3.12 with shared/eval/runner.py's one dependency, no
# other package, a user without privileges. The code is mounted read-only at /code when a run starts.
FROM python:3.12-slim
RUN pip install --no-cache-dir freezegun==1.5.1 && useradd -u 10001 -M -d /nonexistent agent
USER agent
WORKDIR /tmp
