# State-Centric App Development for AI Agents: code

This repository holds the code of the paper *State-Centric App Development for AI Agents*. It contains the framework that builds and runs state-centric apps, and the code and inputs of the paper's experiments. It is a snapshot of our research repository and is updated as that code changes. Each commit message names the research-repository commit it was taken from.

In a state-centric app, the developer writes a *state spec*: the app's tables and the state rules that every write must satisfy, in natural language. The framework builds the app from the state spec. An agent reads and writes the app's state with SQL statements through a single function, `apis.sql.execute`. The server checks every transaction against the state rules, and it commits a write to runtime state only after the user's device has applied it.

## What is where

| Part of the paper | Code |
| --- | --- |
| State-Centric Development: Model and Overview; Executing State-Centric Apps | `experiments/shared/exoapp/`, the runtime: the PostgreSQL backend that enforces access rules, automation rules and state constraints (`pg.py`), the agent interface and its HTTP server (`server.py`, `server_worker.py`), the state documentation an agent reads (`agent_description.py`), and the trace (`trace.py`). *ExoApp* is an earlier name of the framework that remains in the code. |
| State Spec as an Application Contract | `experiments/shared/state_schema/`, the state spec format. The model reads it when it writes a state spec. |
| Building New Apps; Porting Existing Apps | `experiments/shared/app_builder/`, the app builder: step 1 State spec writer (`story_writer.py` for a new app, `port.py` for porting), step 2 Translation checker (`rule_checker.py`), step 3 App generator (`deploy.py`), and step 4 Runtime tester (`story_tester.py`, `runtime_tester.py`). `apps/` holds the apps we built or ported, and `client_app/` the Android client app. |
| Debugging State-Centric Apps | `experiments/shared/debugging/` (`diagnose.py`) |
| Motivation: The Opportunity in Shared State | `experiments/story_support/`, which user stories each release's API and app state support. The figure is drawn by `scripts/figures/fig_story_support.py`. |
| State-Centric Development: the scope paragraph | `experiments/app_state_coverage/`, what the agent functions of open-source Android apps do |
| Evaluation: User Story Success at the Half-Way Release | `experiments/story_success/`, with the agent runner and graders in `experiments/shared/eval/`. The figure is drawn by `scripts/figures/fig_eval_stories.py`. |
| Evaluation: Locating Reported Bugs | `experiments/bug_locating/` |
| Developer study (in preparation) | `experiments/developer_study/` |
| Code that the experiments reuse | `experiments/extended_app_success/`, the code (not the data) of an earlier experiment |

The paper's Prototype Implementation section describes what this prototype implements and what it does not implement yet.

## Requirements

- Python 3.10 or later with `psycopg` 3. Apart from it the framework uses only the standard library. Scripts that need more packages declare them in a PEP 723 header, and run with `uv run`.
- Docker. The app builder runs PostgreSQL 16 and the original apps in containers. A PostgreSQL server that you start yourself needs `max_prepared_transactions` above 0, because a commit that waits for the device uses `PREPARE TRANSACTION`.
- tmux. Step 3 runs the app server in a tmux session.
- Claude Code (the `claude` CLI, 2.1.331 or later), signed in with access to `claude-opus-5-5`. Every model call of the app builder, the debugging process, and the experiments' writing and grading steps is a `claude -p` call that names its model and effort. The environment variable `EXOAPP_CLAUDE` may name a wrapper command to run instead of `claude`. Jobs sent to our lab server set it to our account tool (`app_builder/casablanca.py`); anywhere else it is unset, and the calls run `claude` itself.
- For the experiments' agents, Gemma 4 31B served with vLLM on a GPU server.
- The Android SDK, only to build the client app.

The code names our machines by their SSH host aliases. `casablanca` is the lab server on which the app builder and the experiments ran, `b200` is the GPU server, and `macmini` is a workstation. Paths under `/data/users/` are on the lab server.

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
py rule_checker.py $APP all --casablanca --workers 4 --rounds 3   # 2. Translation checker
py deploy.py $APP up                                              # 3. App generator
py story_tester.py $APP all --deployed                            # 4. Runtime tester
py deploy.py $APP down
```

Despite its name, `--casablanca` starts a throwaway PostgreSQL container on `APP_BUILDER_HOST`; pass `--dsn postgresql://...` to use your own server instead. `py deploy.py $APP sql alice "SELECT ..."` sends one statement to the running app, as the agent of the user `alice` would. `py runs.py $APP show` lists the runs, and the header of each file documents its subcommands. Our first run of the four steps on this app, on 2026-11-27, took about 24 minutes and cost about 10 USD at API prices.

## Experiments

Each experiment folder has a `run.py` that lists its stages, the machine each stage runs on, and whether it calls a model:

```bash
python3 run.py                 # the stages in order
python3 run.py show STAGE      # a stage's commands, inputs and outputs
python3 run.py run STAGE       # run a stage, when this machine is its host
python3 run.py repro-check     # recompute the reported numbers from the stored outputs
```

`experiments/bug_locating/run.py` has its own subcommands, which `python3 -I run.py` lists. A stage that calls a model writes different text when it runs again, so the reported numbers are recomputed from that stage's stored output rather than by running it again.

This snapshot leaves out two kinds of files. The runs' outputs (the built apps, the agents' trajectories, the debugging sessions) stay on the lab server. For `experiments/story_support`, the stored model answers and call logs (about 200 MB) exceed the hosting limit, and its `repro-check` needs them. We can share both on request.

## About the documents

The design documents in the experiment folders (`README.md`, `results.md`) and some prompts are written in Korean. They are the working documents that the code follows, and the code reads some of them. Code comments also cite design notes and task identifiers that are not part of this snapshot. In the exported documents, links to our internal web pages are replaced with "(an internal web page)".

No license has been chosen yet. The code is shared for the review of the paper.
