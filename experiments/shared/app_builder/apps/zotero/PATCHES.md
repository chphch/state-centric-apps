# Zotero: fixes to the original app

Step 1's developer answers (3.0.8.answers.md, question 6) found one place where the app's own code corrupts state; the app is fixed
and the port follows the fixed app (experiment principle 7). The fix is `PATCHES` in `prepare_src.py`, applied to the tree
Firefox loads (`src/<release>`), so condition 1's original app and the twin run's original app both run it. The `src/repo-<release>`
clone that step 1 reads is the unpatched source.

## 3.0.8: `Zotero.Item.prototype.removeCreator` (`chrome/content/zotero/xpcom/data/item.js`)

`Zotero.Creator.prototype.erase` passes the position as the string `"0"`, `"1"` that `for (var pos in this._creators)` gives. The
shifting loop in `removeCreator` starts at `i = orderIndex` and reads `this._creators[i+1]`, which for the string `"0"` is the
index `"01"`: the loop drops every second creator after the removed one (removing `"0"` from `[A,B,C,D]` leaves `[B,D]`; removing
`"1"` leaves `[A,C]`). The fix makes `orderIndex` a number first. One line, no other change.

## 1.0.0 (`src/1.0.0-ff12`, `xpcom/data_access.js`; step 1's developer answers 1 and (a))

1. `Zotero.Item.prototype.setSource` never refused a parent that does not exist: its foreign-key check was written for the case
   that the item exists and its `else` branch was dead. A note given a missing parent could then not be deleted, because
   `Item.erase` throws with its transaction open. The check is added with the `throw` the dead branch already used.
2. `Zotero.Item.prototype.save` (update branch) called `value.match(...)` on a value that is a JavaScript number when a caller passed
   one (`setField('pages', 745)` on a saved item) or when the loaded row is an SQLite integer; the save aborted and rolled back.
   The value is made a string first.

The mirror keeps 1.0.0's `itemDataValues.value` as text on push (`--text-values`): 1.0.0 always looks a value up as text.

## The twin run's copy of the original app: ids (`src/3.0.8-twin`, `src/1.0.0-ff12-twin`; `prepare_src.py` TWIN_PATCHES)
This is not a fix to the app and no condition uses it: condition 1's app and pool run `src/3.0.8`, which assigns ids as Zotero does (1.0.0 at random, 3.0.8 the lowest unused number). The twin run (`twin_smoke.py`, `ZoteroAPI(..., twin=True)`) starts the original from the `-twin` tree, in which `Zotero.ID.get` (3.0.8, `xpcom/id.js`) and `Zotero.getRandomID` (1.0.0, `xpcom/zotero.js`) return the highest existing key plus one. The port numbers a new row the same way, and every child table refers to the key, so the two copies' rows line up only if the original draws the same keys; no rule or request depends on which key a row gets. An id swap in the replayed statements (`runtime_tester.run_statements`) renames the hex ids the agent writes into later statements and does not line up integer keys that child tables refer to, and Zotero's items have no natural key to match rows by.
