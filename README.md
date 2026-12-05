# State-centric app development: the framework

This repository holds the code of the framework in the paper *From Functions to State: Rethinking App Development for AI Agents*. The framework comprises the app builder, which builds a state-centric app from user stories or from an existing app's code, the app server that runs the app, and an Android client app. The repository is a snapshot of our research repository and is updated as that code changes. Each commit message names the research-repository commit it was taken from.

In a state-centric app, the developer writes a *state spec*: the app's tables and the state rules that every write must satisfy, in natural language. The framework builds the app from the state spec. An agent reads and writes the app's state with SQL statements through a single function, `apis.sql.execute`. The server checks every transaction against the state rules, and it commits a write to runtime state only after the user's device has applied it.

## Demo video

Watch it on the project page, <https://snuhcs.github.io/state-centric/>: GitHub does not play the file here in the browser. The video, [`demo/zotero-demo.mp4`](demo/zotero-demo.mp4) (two minutes, recorded in real time), shows a runtime agent reorganizing a Zotero library in a state-centric app. The app is the Zotero app from the paper's evaluation, built by the app builder and run by the app server in this repository. A user asks the agent to split a dissertation chapter's literature into subcollections by topic, to file the papers in To Read that fit those topics, and to tag the papers published before 2021. The agent reads the app's Runtime catalog and writes SQL statements over the app state through `apis.sql.execute`. The server checks every transaction against the app's State rules: in the recording, an Access rule refuses the agent's first transaction because it sets collection IDs, which the app assigns itself, and the agent reads the reason, corrects its statements and sends them again. The window reads the app state with SQL and shows the new subcollections, the moved papers and the new tags once the transaction commits.

## What is where

| Part of the paper | Code |
| --- | --- |
| State-Centric Development: Model and Overview; Executing State-Centric Apps | `experiments/shared/exoapp/`, the app server: the PostgreSQL backend that enforces Access rules, Automation rules and State constraints (`pg.py`), the agent interface (`agent_interface.py`) and its HTTP server (`server.py`), the worker that runs the server side of an app's minimal code library (`server_worker.py`), the Runtime catalog that an agent reads (`agent_description.py`), the state spec parser (`schema.py`), and the trace of state changes (`trace.py`). The package also holds an earlier generator that builds an app on SQLite (`layer.py`, `compiled.py`, `runtime.py` and the modules they use), which `__init__.py` imports. *ExoApp* is an earlier name of the framework that remains in the code. |
| State Spec as an Application Contract | `experiments/shared/state_schema/README.md`, the state spec format. Step 1 gives it to the model as it is. |
| Building New Apps; Porting Existing Apps | `experiments/shared/app_builder/`, the app builder: step 1 State spec writer (`story_writer.py` for a new app; `port.py`, `api_writes.py` and `exoapp/basis.py` for a port), step 2 Translator (`rule_checker.py`), step 3 App generator (`deploy.py`), and step 4 Runtime tester (`story_tester.py` for a new app; `case_writer.py`, `runtime_tester.py` and `test_agent.py` for a port). `runs.py` keeps a folder for each run of a step, and `casablanca.py` sends a step to our lab server. `client_app/` is the Android client app, and `apps/nurturebites/` is an example app. |

Appendix B of the paper, Prototype Implementation Details, describes how this code implements the design.

## Requirements

- Python 3.10 or later with `psycopg` 3. Apart from it the framework uses only the standard library.
- Docker. The app builder runs PostgreSQL 16 in a container, and for a port also the original app. A PostgreSQL server that you start yourself needs `max_prepared_transactions` above 0, because a commit that waits for the device uses `PREPARE TRANSACTION`.
- tmux. Step 3 runs the app server in a tmux session.
- Claude Code (the `claude` CLI, 2.1.331 or later), signed in with access to `claude-opus-5-5`. Every model call of the app builder, including the agent that step 4 runs, is a `claude -p` call that names its model and effort, made through `exoapp/llmcalls.py` and `eval/llm.py`. The environment variable `EXOAPP_CLAUDE` may name a wrapper command to run instead of `claude`. Jobs sent to our lab server set it to our account tool (`app_builder/casablanca.py`); anywhere else it is unset, and the calls run `claude` itself.
- The Android SDK, only to build the client app.

The code names our machines by their SSH host aliases. `casablanca` is the lab server on which we ran the app builder, and `macmini` is a workstation. Paths under `/data/users/` are on the lab server.

## Trying the app builder

The four steps can run on your own machine with the example app `apps/nurturebites/`, an app in which caregivers log a child's meals, specified by nine user stories. Copy that folder out of the repository and set `work` and the two ports (`deploy.port`, `deploy.cluster.own`) in its `app.json`. Then:

```bash
cd experiments/shared/app_builder
export APP_BUILDER_HOST=$(hostname)          # start the containers on this machine
export APP_BUILDER_ROOT=~/app-builder/runs   # one folder per run of a step
export APP_BUILDER_WORK=~/app-builder/work   # the working folder of step 3
py() { uv run --no-project --with 'psycopg[binary]' python3 -I "$@"; }
APP=~/app-builder/nurturebites/app.json

py story_writer.py $APP all                                       # 1. State spec writer
py rule_checker.py $APP all --casablanca --workers 4 --rounds 3   # 2. Translator
py deploy.py $APP up                                              # 3. App generator
py story_tester.py $APP all --deployed                            # 4. Runtime tester
py deploy.py $APP down
```

Despite its name, `--casablanca` starts a throwaway PostgreSQL container on `APP_BUILDER_HOST`; pass `--dsn postgresql://...` to use your own server instead. `py deploy.py $APP sql alice "SELECT ..."` sends one statement to the running app, as the agent of the user `alice` would. `py runs.py $APP show` lists the runs, and the header of each file documents its subcommands. Our first run of the four steps on this app, on 2026-11-27, took about 24 minutes and cost about 10 USD at API prices.

## About the documents

The design documents beside the code (`app_builder/README.md`, `app_builder/RUNNING.md`, `exoapp/README.md`, `state_schema/README.md`) and some prompts are written in Korean. They are the working documents that the code follows, and the code gives some of them to the model as they are. Code comments also cite our internal design notes and task identifiers.

No license has been chosen yet. The code is shared for the review of the paper.
