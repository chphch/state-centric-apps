"""Minimal library for Grocy v2.5.0 (66571f662fbd).

Python functions, standard library only, that do what the app's code does where
the state schema (../state_schema/v2.5.0.md) cannot say it: computed reads
(SQL views), multi-row booking logic, time arithmetic, password hashing and the
few effects outside the state.

Values are taken and returned in their stored form: rows are dicts keyed by
column name, times are the text SQLite stores ('YYYY-MM-DD' or
'YYYY-MM-DD HH:MM:SS', server local time), booleans are 0/1.

Each function's docstring names its basis in the app repository.
"""
