"""ExoApp's generator: a state schema (../state_schema/README.md) made into the tables an agent reads and writes
with SQL. README.md says what each part does; this package is the part that needs no model:

    schema.py     the state schema file read into a model, every format violation reported with its line
    compiled.py   the compiled artifact (the SQL the LLM step writes per item): its items, checks and per-table form
    layer.py      the layer built from both, over an app's database (port) or new
    describe.py   the description the agent reads, from the schema's sentences and ids only
    runtime.py    the built layer at run time: apis.sql, connections, trying writes
    legacy.py     the shapes exoapp_tasksorg's callers read (SCHEMA, ANNOTATIONS) for a built layer

The PostgreSQL app state of a server app (the new format; the modules above are the old SQLite layer):

    pg.py                 the SQL that builds it from a state schema and its translated rules
    agent_interface.py    apis.sql.execute on it for one user: transactions, refusals, the device at COMMIT
    agent_description.py  the description registered with the user's agent
"""
from .compiled import skeleton
from .layer import BuildError, build, build_files
from .runtime import ExoApp, open_tables, trial
from .schema import SchemaError, StateSchema, load, parse

__all__ = ["BuildError", "ExoApp", "SchemaError", "StateSchema", "build", "build_files", "load", "open_tables", "parse",
           "skeleton", "trial"]
