"""The server's own plugin (a helper, not a body): `immich-core`, which the server installs at start-up from its disk
(the state spec's Out of scope: installing plugins and loading their manifests into immich.plugins and
immich.plugin_methods happens outside the agent's statements). Its methods are the filters and actions run_workflow
carries out (its METHODS), each with the workflow triggerTypes it works with and the JSON Schema of the step config it
reads there. ../pg_env.py installs it into the starting database the app is deployed from (install_sql), so the
deployed app and every copy step 4 tests on hold it. Ids are fixed (uuid5 of the plugin's and each method's name), so
every deployment holds the same rows.

The method names are those the state spec names for plugin_methods.name (filterFileName, actionHide, actionFavorite,
actionSetDateTime, actionSetLocation, actionSetDescription, actionSetRating), with the tag filter whose config the spec
gives as an example (`{"tagId": …}`, filterTag) and the action that answers tags to add (actionAddTag).
"""
from __future__ import annotations

import json
import uuid

NAME = "immich-core"
PLUGIN = {"name": NAME, "title": "Immich core", "author": "Immich", "version": "1.0.0",
          "description": "The filters and actions every Immich server offers to workflows."}
TRIGGERS = ["AssetCreate", "AssetMetadataExtracted", "AssetTag"]  # workflows.triggerType: every method takes each


def _schema(properties: dict, required: list[str] | None = None) -> dict:
    out = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        out["required"] = required
    return out


_TAG = {"type": "string", "description": "the id of one of the workflow owner's tags in immich.tags"}

METHODS = [
    {"name": "filterFileName", "kind": "filter", "title": "File name",
     "description": "Lets the run go on only when the asset's file name matches the glob pattern (* and ?), "
                    "ignoring case unless caseSensitive is true.",
     "schema": _schema({"pattern": {"type": "string", "minLength": 1}, "caseSensitive": {"type": "boolean"}},
                       ["pattern"])},
    {"name": "filterTag", "kind": "filter", "title": "Has tag",
     "description": "Lets the run go on only when the asset has the given tag.",
     "schema": _schema({"tagId": _TAG}, ["tagId"])},
    {"name": "actionHide", "kind": "action", "title": "Hide",
     "description": "Hides the asset: its visibility becomes hidden, so it shows nowhere on its own.",
     "schema": _schema({})},
    {"name": "actionFavorite", "kind": "action", "title": "Favorite",
     "description": "Makes the asset a favorite, or not one when favorite is false.",
     "schema": _schema({"favorite": {"type": "boolean"}})},
    {"name": "actionSetDateTime", "kind": "action", "title": "Set date and time",
     "description": "Sets when the asset was taken (an ISO 8601 moment) and, when given, the time zone it was taken "
                    "in (an IANA name or UTC+HH:MM).",
     "schema": _schema({"dateTime": {"type": "string"}, "timeZone": {"type": "string"}}, ["dateTime"])},
    {"name": "actionSetLocation", "kind": "action", "title": "Set location",
     "description": "Sets the position in the asset's metadata, and so its place.",
     "schema": _schema({"latitude": {"type": "number", "minimum": -90, "maximum": 90},
                        "longitude": {"type": "number", "minimum": -180, "maximum": 180}},
                       ["latitude", "longitude"])},
    {"name": "actionSetDescription", "kind": "action", "title": "Set description",
     "description": "Sets the asset's description.",
     "schema": _schema({"description": {"type": "string"}}, ["description"])},
    {"name": "actionSetRating", "kind": "action", "title": "Set rating",
     "description": "Sets the asset's rating, 0 to 5 stars.",
     "schema": _schema({"rating": {"type": "integer", "minimum": 0, "maximum": 5}}, ["rating"])},
    {"name": "actionAddTag", "kind": "action", "title": "Add tag",
     "description": "Puts one of the owner's tags on the asset.",
     "schema": _schema({"tagId": _TAG}, ["tagId"])},
]


def row_id(*names: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "/".join((NAME, *names))))


def _text(value: object) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _json(value: object) -> str:
    return _text(json.dumps(value, ensure_ascii=False)) + "::jsonb"


def install_sql(schema: str = "public") -> str:
    """The plugin's rows, each added unless a row of that id is there already."""
    pid = row_id()
    out = [f'INSERT INTO {schema}.plugins (id, name, title, description, author, version, "createdAt") VALUES '
           f"({_text(pid)}, {_text(NAME)}, {_text(PLUGIN['title'])}, {_text(PLUGIN['description'])}, "
           f"{_text(PLUGIN['author'])}, {_text(PLUGIN['version'])}, now()) ON CONFLICT (id) DO NOTHING;"]
    for m in METHODS:
        out.append(f'INSERT INTO {schema}.plugin_methods (id, "pluginId", name, title, description, kind, '
                   f'"triggerTypes", schema) VALUES ({_text(row_id("method", m["name"]))}, {_text(pid)}, '
                   f"{_text(m['name'])}, {_text(m['title'])}, {_text(m['description'])}, {_text(m['kind'])}, "
                   f"{_json(TRIGGERS)}, {_json(m['schema'])}) ON CONFLICT (id) DO NOTHING;")
    return "\n".join(out)
