# Re-split of 160 agent functions under an "app state" boundary

Context: a paper (ExoApp, MobiSys 2027) argues that an app's STATE is the interface between an LLM agent and the app. App state = what the app stores (its database rows) plus what the APP ITSELF holds in memory while it runs (runtime state). An earlier study classified 590 Android AppFunctions (functions that app developers expose to agents) by reading their code; its rules and results are in
/Users/chphch/Projects/research-radar/main_ideas/dataact/experiments/app_state_coverage/README.md (read the "판정" table and rules first; it is in Korean).
That study labelled 95 functions E (something must happen outside the stored records during the call) and 65 functions X (fetches data the app does not hold). These 160 rows are in targets.tsv (columns: row_idx, repo, function, label, app_kind, evidence, reason). Your job: split each of the 160 into exactly one of three new labels, by READING THE FUNCTION'S IMPLEMENTATION in the cloned repo.

## Labels
- AR (app runtime state): during the call, the function only reads or changes state that the app itself holds while it runs, in its own process or its own (foreground/background) service, possibly together with its stored records. Typical: playback state of the app's own player (play, pause, seek, speed, queue, sleep timer), a timer or countdown the app runs, a session the app runs (workout, focus, GPS tracking, route guidance the app drives), a connection or tunnel the app itself runs and owns (its VPN service, its embedded daemon, its radio link), and reading the app's own live status of any of these.
- OS (OS or device state): reads or changes state owned by the operating system, another app, or the device hardware, not by this app: system settings (ringer mode, always-on display, battery saver, wallpaper), flashlight/torch, screen lock, other apps' packages or permissions (PackageManager), freezing other apps, sensor readings, GPS fixes, battery/thermal/memory readings, OS permission grants, screenshots of the screen.
- OUT (outside the device's state): reaches other people, other services or the network, or emits a one-shot output: sending messages/posts/payments, reading or writing a third-party service's data (relays, Google/Microsoft/CalDAV accounts, TMDB, Open Food Facts, other servers that are not the app developer's own backend), network probes and live fetches from outside, downloading/uploading files, speaking a one-shot audio callout.

Rules:
1. Decide by what must happen during the call, read from the implementation (follow calls into the service/manager/repository); never from the name or description alone.
2. When a call does several things, the farthest wins: OUT > OS > AR. Example: a function that starts the app's own playback after fetching the item from a third-party server is OUT; one that starts playback of an item already in the app's own storage or the app developer's own backend is AR.
3. The app developer's own backend counts as the app's state (as in the original study, rule 5); a third party's server does not.
4. The app's own process or service holding a value only to show the user (a notification, a widget) does not change the label.
5. If the function's effect cannot be determined from the code, choose the most likely label, mark confidence low, and say why.

## Inputs
- targets.tsv and corpus_targets.tsv (repo -> clone_dir, commit) in /private/tmp/claude-501/-Users-chphch-Projects-research-radar-main-ideas-dataact/cf9c6f2f-7214-4000-9994-4de46ce6361c/scratchpad/sp106/
- cloned repos (already checked out at the recorded commits) in .../sp106/repos/<clone_dir>/ (tasks__tasks is a link to a local clone at the same commit).

## Output
Write a TSV to the path given in your task, with header:
row_idx	repo	function	old_label	new_label	confidence	evidence	reason
- evidence: file:line (relative to the repo root) of the code that decides the label.
- reason: one short English sentence.
All 160 rows, in targets.tsv order.

Constraints: read-only everywhere except your output file; do not run, build or install any cloned code; do not call any LLM API or SDK; do not read the other pass's output file.

Final message (at most 15 lines): counts per new label overall and per app_kind, and the row_idx/function of every low-confidence row.
