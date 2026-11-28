# Purpose-level re-judgment of 103 agent functions (screen U and app computation C)

Context: a paper (ExoApp, MobiSys 2027) argues that an app's STATE is the interface between an LLM agent and the app. App state = what the app stores (its database rows, including on the app developer's own backend) plus what the app itself holds in memory while it runs (runtime state, such as what its player is playing). An earlier study classified the AppFunctions (functions that Android app developers expose to agents) of 68 open-source apps by reading their code; its rules and results are in
/Users/chphch/Projects/research-radar/main_ideas/dataact/experiments/app_state_coverage/README.md (read the "판정" table and rules first; it is in Korean).

That study asked what must happen DURING THE CALL. It labelled 90 functions U (the call opens or drives the app's screen, hands the work to the user to finish on screen, or needs a person throughout) and 13 functions C (the result or the value written comes from the app's own computation). These 103 rows are in input.tsv (columns: row_idx, repo, commit, function, old_label, category, evidence, reason).

This pass asks a different question: can an LLM agent that reads and writes the app's state through SQL (stored tables and the runtime state the app runs on) and writes its own code achieve WHAT THE FUNCTION IS FOR, without calling this function? Give each row exactly one new label.

## Labels
- S (through the app's state): the purpose is reached by reading or writing the app's own state, with the app's code carrying out what follows from that state (as an app plays a song once the row for its player names the song). Includes: a draft or confirmation screen whose confirmed result is a write to the app's own state (the agent writes it directly; the user's request to the agent stands in for the on-screen confirmation); opening a screen whose purpose is to show the app's own state, which the agent can read and report to the user; starting or stopping something the app itself runs (a session, a guidance, a timer) when that is the app's runtime state.
- A (the agent computes it): the purpose needs a computation that the agent can do in its own code or reasoning from the app's state and the request: parsing a free-text sentence into fields, translating a word, summarizing records, arithmetic or unit conversion, a simple heuristic or greedy schedule. The agent then reads or writes the state with the result.
- K (the app's special computation): needs the app's own model, engine, trained classifier, secret, file format or proprietary generator, which the agent cannot reproduce from the app's state and the request.
- X (external): needs another service's data or action (a third-party server, a website, another app's data), the operating system or the device (system UI, a system permission or superuser prompt, the launcher, hardware), or another person (sending them a message, money or an invitation).
- H (the screen itself): the purpose is the user acting in a user interface with no state result that the agent could produce instead (operating a desktop or launcher session, a screen whose content is not the app's state and not external data).

## Rules
1. Judge the function's purpose: what the user has once the function, and any screen it opens, is done. Start from the reason and evidence columns; open the code when the purpose or the state behind it is unclear (fetch the file from https://raw.githubusercontent.com/<repo>/<commit>/<path> into a new directory of your own; do not clone).
2. The state must be the app's own: rows it stores (on the device or on its developer's own backend) or runtime state it runs on. Content that the app fetches live from a third party (an imageboard's threads, a bookstore's product page, a transit operator's live departures) is X.
3. Confirmation screens: if the confirmed action is a write to the app's own state (saving an event, logging a completion, moving money between the user's own accounts or vaults inside the app), S. If it is an action outside the app (a payment or message to another party, a system permission, a contact in the system address book), X.
4. When two labels fit, take the one farther from the app's state: X > H > K > A > S.
5. If the purpose cannot be determined, choose the most likely label, mark confidence low, and say why.

## Output
Write a TSV to the path given in your task, with header:
row_idx	repo	function	old_label	new_label	confidence	evidence	reason
- evidence: file:line (relative to the repo root) of the code that decides the label, or the input's evidence if you did not open the code.
- reason: one short English sentence that names the purpose and why it falls under the label.
All 103 rows, in input.tsv order.

Constraints: read-only everywhere except your output file and your own download directory; do not run, build or install any code; do not call any LLM API or SDK; do not read the other pass's output file.

Final message (at most 15 lines): counts per new label overall and per category, and the row_idx/function of every low-confidence row.
