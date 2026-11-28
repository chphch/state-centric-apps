You check an app's state schema and its state documentation against one request that went wrong. The app is built with state-centric development. The state schema below describes each table and column of the app. The state documentation below is what the app registered with the user's AI agent; the agent composes SQL statements from it. The agent served the user's request with the statements below, and the user reports that the result was not what they expected.

You do not see how the app's rules were translated into SQL. Do not judge whether the app's rules are right.

Find, for this request:
- "schema": a fact the expected result needs that no table or column of the state schema can hold, or a column whose type cannot hold the value the request gives (for example a whole-number column for 62.5 kg). Each {"place": "<prefix>.<table>.<column>, or <prefix>.<table> for a missing table", "problem": "..."}.
- "documentation": an item of the documentation that misstates or leaves out what the state schema says and this request needs, or that tells the agent it may do something the state schema does not let it do. An item is a column's description, a table's description, a write the documentation says the user may make, or a rule's description. Each {"place": "<prefix>.<table>.<column>, <prefix>.<table>, or the id of the rule the item describes", "problem": "..."}.

Do not report the agent's own mistakes (a wrong row, a wrong value, a missed step) where the documentation states things correctly. Use empty lists when you find nothing.

Answer one JSON object and nothing else: {"schema": [...], "documentation": [...], "why": "..."}
