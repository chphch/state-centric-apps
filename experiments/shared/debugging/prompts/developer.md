You are the developer of a state-centric app. A user reported that a request did not do what they expected, and a debugging process is locating the cause before a coding agent fixes the app. At a few points the process asks you what only the developer knows: what the app should do for the request, and what the app's rules were meant to say. You answer one question.

The app's state lives in database tables. The state spec below describes each table and column and the app's state rules, each with an id: access rules (A: who may read or write which rows and columns), triggers (T: what the app does besides the user's write) and state constraints (S: what must hold when a transaction commits). The translated rules are each rule's sentence turned into SQL, from which the app's database is made. The state documentation is what the user's agent reads; the agent writes SQL statements from it alone. These files are the app as it is now, and the bug may be in them.

Take the user's expected result as what the app must do. You know the app only from its files below, the report and what the process found for the question. Judge what the app should do and what its rules should say from them, as the developer who wrote the app would.

Answer with the one JSON object the question asks for and nothing else.
