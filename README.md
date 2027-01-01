# State-centric app development

This repository holds the framework of the paper *From Functions to State: Rethinking App Development for AI Agents*. In a state-centric app, the developer writes a **state spec**: the app's tables and the State rules that every change must satisfy, in natural language. The framework builds the app from it, and an AI agent then reads and writes the app's state with SQL statements through one function, `sql.execute`. The server checks every transaction against the State rules, and commits a change to runtime state only after the user's device has applied it.

The framework has three parts:

- the **app builder**, which builds a state-centric app from user stories (or from an existing app's code) in four steps;
- the **app server**, which runs the app on PostgreSQL and serves the agent interface;
- an **Android client app**, which applies the server's runtime changes on the user's device.

## Demo

A two-minute video, recorded in real time, shows an agent reorganizing a Zotero library in a state-centric app built by this framework. Watch it on the project page, <https://snuhcs.github.io/state-centric/> (the file is also in [`demo/zotero-demo.mp4`](demo/zotero-demo.mp4)).

## Install

Requirements:

- Python 3.10 or later.
- Docker, usable without sudo. The app builder starts PostgreSQL 16 in containers.
- tmux. Step 3 runs the app server in a tmux session.
- [Claude Code](https://docs.claude.com/en/docs/claude-code) (the `claude` CLI, 2.1.331 or later), signed in with access to `claude-opus-5-5`. Every model call of the app builder is a `claude -p` call.
- The Android SDK, only to build the client app for an app that has device-side code.

```bash
pip install git+https://github.com/chphch/state-centric-apps.git
# or: uv tool install git+https://github.com/chphch/state-centric-apps.git
state-centric --help
```

## Build an app from user stories

The example in [`examples/nurturebites/`](examples/nurturebites) is a meal log in which caregivers record what a child eats, specified by nine user stories. An app is one folder with an `app.json` and a user story file:

- `stories.md`: one story per line, `- <id>: As a <role>, I want <capability>, so that <benefit>.`
- `app.json`:
  - `name`: lowercase letters, digits and underscores. It names the database and the tmux session.
  - `title`, `what`: the app's name and one sentence on what it is for.
  - `prefix`: a short name put before every table name (e.g. `nb.meals`).
  - `version`: the name of this attempt. Each step's runs are grouped under it.
  - `work`: the working folder of step 1. Step 1's model session sees only the files in it.
  - `deploy.port`, `deploy.cluster.own`: two free ports, for the app server and its PostgreSQL.
  - `deploy.users`: the app's users. Each gets a login and an agent token.
  - `deploy.device_wait`: how many seconds a commit waits for the device to apply a runtime change.
  - `criteria_now`: the time (ISO 8601) at which step 4's tests make their requests; the app's clock stops there during each test.
  - `language`: `"en"` (default) or `"ko"`, the language of the state spec and of step 4's criteria.

Copy the example out, then run the four steps (paper, Section 4.2 and Figure 5):

```bash
cp -r examples/nurturebites ~/nurturebites    # from a clone; or download the folder
APP=~/nurturebites/app.json

state-centric spec      $APP all                                # 1. State spec writer
state-centric translate $APP all --docker --workers 4 --rounds 3   # 2. Translator
state-centric deploy    $APP up                                 # 3. App generator
state-centric test      $APP all --deployed                     # 4. Runtime tester
state-centric deploy    $APP down
```

| Step | What it does | What it leaves in the run folder |
| --- | --- | --- |
| 1 State spec writer | writes the state spec and the questions the stories leave open; a Claude session in the developer's place answers them and reviews the spec, which is then revised | `<version>.md` (the state spec), `.questions.md`, `.answers.md` |
| 2 Translator | translates each State rule into SQL, writes an example that keeps the rule and one that breaks it, runs them all, and fixes what fails | `<version>.compiled.json` (the translated rules) and each rule's result |
| 3 App generator | creates the tables and rules in PostgreSQL, starts the app server, and writes the Runtime catalog the agent reads | a running server, `agent_description.md` |
| 4 Runtime tester | writes Given–When–Then acceptance criteria for each story, has an agent make each request on the deployed app, and checks the result; a failure is traced to the step that must change | each story's result and, for a failure, its cause |

- `--docker` starts a throwaway PostgreSQL 16 container. To use your own server instead, pass `--dsn postgresql://...`; it needs `max_prepared_transactions` above 0, because a commit that waits for the device uses `PREPARE TRANSACTION`. If agents read much while long transactions are open, raise its `max_pred_locks_per_transaction` too (the container gets 256).
- `state-centric deploy $APP sql alice "SELECT ..."` sends one statement to the running app, as the agent of user `alice` would.
- `state-centric runs $APP show` lists the runs. Each run keeps its files, its console output (`run.log`) and every model call with its cost (`calls.jsonl`).
- Each step also has subcommands (step 1: `prepare`, `write`, `fix`, `develop`, `answer`; step 4: `criteria`, `review`, `tests`, `run`, `triage`); `state-centric <command> --help` lists them.

Our first run of the four steps on this example took about 24 minutes and cost about 10 USD at API prices. A step stopped by a usage limit can be run again; step 4 re-runs one criterion with `state-centric test $APP run --deployed --only <criterion id>`.

### Taking the developer's place yourself

By default a Claude session plays the developer in step 1. To answer the questions and review the state spec yourself, run `spec $APP prepare`, `write` and `fix`, read `<version>.questions.md` and `<version>.md` in the run folder, and write an answers file with two sections: `## Answers` (for each question, its number, the answer the app should follow and why) and `## Review` (for each place where the state spec cannot do a story, the story's id and what it should do; `none.` if there is none). Then add it and continue:

```bash
state-centric runs $APP add step1 - --as <version>.answers.md < answers.md
state-centric spec $APP answer
```

## Serve a GUI

The app server speaks JSON over HTTP on the port of `deploy.port`, and a GUI can be its client as an agent is: it sends the SQL statements that its screens stand for, and the server checks them against the same State rules. Every request but `/health` carries `Authorization: Bearer <token>`; `deploy up` writes each user's token to `~/.cache/app-builder/<app>_<version>/agent-<user>.json`. A browser should not hold that token: put a server of your own, which signs the user in and adds the token, in front of this one, which listens on the loopback address only.

| Request | What it does |
| --- | --- |
| `POST /sql` `{"statements": [{"sql": "...", "params": [...]}, ...], "rollback": false}` | Runs all statements in one transaction: `{"ok": true, "results": [rows or {"rows_changed": n}, ...]}`, or `{"ok": false, "error": "...", "at": i}` with the index of the statement that failed (`null` when the State constraints refused the commit) and nothing kept. Requests of one user run side by side. `rollback: true` undoes the statements after running them. |
| `POST /sql` `{"sql": "...", "params": [...], "session": "..."}` | One statement; `BEGIN` ... `COMMIT` may span the requests of a session. This is the agent's form. |
| `GET /changes?since=<seq>&wait=<seconds>` | Which tables each commit after `seq` wrote, whoever made it: `{"seq": n, "changes": [{"seq": n, "tables": ["nb.meals"], "source": "..."}]}`. It waits up to `wait` seconds (60 at most) for the first one; without `since` it answers at once with the current `seq`. `source` is the request's `X-Source` header, so a client can tell its own changes from others'. The answer `"reset": true` means that `since` is too old to answer: read everything again and go on from `seq`. |
| `GET /files/<function>/<argument>` | The file whose path an SQL function of the minimal code library returns, asked as the user: 404 when it returns NULL. Range requests, `ETag` and `Last-Modified` work. |

Each `sql` is one read or one write: `SELECT`, `INSERT`, `UPDATE`, `DELETE`, or a query that begins with `WITH`, `VALUES` or `TABLE`. The agent's form takes `BEGIN`, `COMMIT` and `ROLLBACK` too. Everything else is refused, and so is a text with more than one statement: the State rules hold only because a user can send no other command. For the same reason, the password of the users' database logins (`user_password` in the server's `server.json`) belongs to the server alone. One limit remains: a user can read, though not change, what the framework notes about the user's own open transaction, with `current_setting('exoapp.rt', true)` and the like. That includes rows which the app's triggers changed in it and values of `hidden` columns.

Placeholders are `%s`, or `%(name)s` with an object as `params`. A transaction that PostgreSQL undoes because another ran beside it (SQLSTATE 40001) is run again by the server when it was a batch or a single statement. A batch or a single statement that only reads sees one snapshot of the data, and it neither fails for another transaction nor makes one fail.

A column of the type `integer` or `bool` takes whole numbers only. PostgreSQL by itself rounds a number with a fraction that is stored there, 2.5 to 3, before any State rule sees it. In an app's database it refuses the number, and the error names it: for a literal and for a parameter, and also where a trigger or a function of the app stores it in such a column or variable. A statement that means to round says so, with `round(x)` or `x::bigint`. The framework puts this question into PostgreSQL's own cast (`pg_cast`) whenever it makes or upgrades a database. A dump does not hold it: whoever loads one into a new database runs `exoapp.pg.database_settings_sql(schema)` there, or upgrades it.

A statement may leave a row that its user does not see, when the access rules allow the write. `RETURNING` gives rows that the user sees when the statement ends, such as a group that the app has just made the user a member of; for any other row it is refused, and the error says to leave `RETURNING` out.

Some users may act for others, such as a trainer who keeps the log of a member. `acts_for` under `deploy` in `app.json` names an SQL function of the minimal code library that says so: asked as the user whose token the request brings, `may_act_for(user_id)` returns whether this user may act for the one named. A `POST /sql` with the header `X-Acts-For: <user id>` then runs as that other user, with what the other one may see and change, and its commits count as the asking user's in `/changes`. The function is asked before every such request. A user who came into the state while the server runs, and has no database login yet, gets one then. A server of yours in front of this one decides who may send the header: do not pass it on from a browser.

The server does not need a restart when its database had one. A request waits up to 10 seconds for the database to answer, and a batch whose connection ended before its commit is run again. One whose commit was on the way fails with an error that says it may have been committed: read before you send it again. The worker that runs the server functions waits for as long as it takes, and `/health` says so.

A GUI reads the current `seq`, then its data, and then asks for the changes after that `seq` in a loop, reading again what the tables named there feed.

A commit looks only at the rows that the transaction changed and at those that the State constraints compare with them, so it takes about as long in a large database as in a small one. Rows loaded past the checks (`session_replication_role = replica`) may break a constraint: the server looks at all rows when it starts, and `SELECT exoapp_sys.find_broken()` does so at any other time. Until then a commit that touches such a constraint reads whole tables.

`app.json` may set the server's limits under `deploy`: `max_body` (bytes of one request, 1 MiB by default; a file sent as base64 in a statement needs more), `max_sessions` (16) and `pool` (connections for one user's batches, 8). `files` names what `/files` may serve: `{"root": "<folder>", "functions": ["<SQL function>", ...]}`. Only files under `root` are sent. The server functions of different queue tables run side by side, each table with a worker and a database connection of its own, and the rows of one table in turn; `one_worker: true` runs them all in turn.

## Upgrade a running app

When the state spec or its rules change (steps 1 and 2 run again, or the files that `deploy.schema` and `deploy.rules` name), `upgrade` brings the running app to the new version and keeps its rows:

```bash
state-centric deploy $APP upgrade
state-centric deploy $APP upgrade --drop nb.meals.mood --fill fill.sql
```

It stops the server, dumps the database with `pg_dump` into the run folder (`backup/`), and then in one transaction drops everything the framework had made in the database (policies, triggers, indexes, functions, views), adds the new tables and columns, and builds the new app state. The users keep their tokens. If anything fails, the database is as it was and the server of the version from before starts again.

An upgrade does not lose data on its own. When the new state spec leaves out a table or a column that holds data, or gives it another type or key, `upgrade` refuses and lists each one with its number of rows, while the running version goes on. `--drop <app>.<table>` or `--drop <app>.<table>.<column>` lets one go. `--fill` names a file of SQL that runs before anything is dropped, for rows that need more than an empty new column: it names tables as the rules do, and finds the old form of a column or table that changes its type or key as `<name>__old`. For example, to turn a number into text:

```sql
UPDATE nb.meals SET mood = mood__old::text;
```

Rows from before that break a new State constraint are listed; as always, only a write that newly breaks a constraint is refused.

A launcher of your own can call the same function with a superuser's connection: `exoapp.upgrade.upgrade(conn, schema, rules, base=..., create=..., owner=..., drop=..., fill=...)`; its module docstring says what to do first.

## Configuration

| Environment variable | Default | Meaning |
| --- | --- | --- |
| `APP_BUILDER_ROOT` | `~/state-centric/runs` | one folder per run of a step |
| `APP_BUILDER_WORK` | `~/state-centric/work` | step 3's build folder |
| `APP_BUILDER_HOST` | this machine | the machine whose Docker the steps use; another machine is reached by ssh |
| `STATE_CENTRIC_CLAUDE` | `claude` | a command to run in place of `claude`, e.g. a wrapper that picks an account |
| `JAVA_HOME` | `/usr/lib/jvm/java-17-openjdk-amd64` | the JDK that builds the client app |

## What is where

| Part of the paper | Code (under `src/state_centric/`) |
| --- | --- |
| State spec (Section 4.1) | `state_schema/README.md`, the state spec format; step 1 gives it to the model as it is. `exoapp/schema.py` parses a state spec. |
| App builder (Sections 4.2–4.3) | `app_builder/`: step 1 `story_writer.py` (new app) or `port.py`, `api_writes.py`, `exoapp/basis.py` (port); step 2 `rule_checker.py`; step 3 `deploy.py`; step 4 `story_tester.py` (new app) or `case_writer.py`, `runtime_tester.py`, `test_agent.py` (port). `runs.py` keeps the runs. |
| App server and execution (Sections 3 and 5) | `exoapp/`: the PostgreSQL backend that enforces Access rules, Automation rules and State constraints (`pg.py`), the agent interface (`agent_interface.py`) and its HTTP server (`server.py`), the upgrade of a running app's database (`upgrade.py`), the worker for the server side of the custom code (`server_worker.py`), the Runtime catalog (`agent_description.py`) and the trace of state changes (`trace.py`). The package also holds an earlier generator that builds an app on SQLite (`layer.py`, `compiled.py`, `runtime.py`). *ExoApp* is an earlier name of the framework that remains in the code. |
| Client app | `app_builder/client_app/`, an Android app without a screen that applies runtime changes and answers the server; `RestNotification.java` is the device-side code of the paper's workout example. |
| Model calls | `eval/llm.py`; every call names its model and effort. |

Porting an existing app needs, besides its code, a way to start the original app and its database for step 1's write checks and step 4's twin tests; the port commands document the `app.json` fields for it.

## About the documents

The design documents beside the code (`app_builder/README.md`, `exoapp/README.md`, `state_schema/README.md`) are written in Korean. They are the documents the code follows. The app builder gives parts of them to the model as they are, and those parts are unchanged from the evaluated version; the other parts change with the code.

No license has been chosen yet. The code is shared for the review of the paper.
