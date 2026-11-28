"""The server's own plugin (a helper, not a body): `immich-plugin-core`, which the state spec says every server has
installed, as it has its accounts, outside the users' statements (immich.plugins, immich.plugin_methods and
immich.plugin_templates; the developer's review note 17). Its methods are the ones run_workflow carries out (its
METHODS), each with the JSON Schema of the config it reads there; its templates are the two the state spec names.
../pg_env.py installs it into the starting database the app is deployed from (install_sql), so the deployed app and
every copy step 4 tests on hold it. Ids are fixed (uuid5 of the plugin's and each row's name), so every deployment
holds the same rows.
"""
from __future__ import annotations

import json
import uuid

NAME = "immich-plugin-core"
PLUGIN = {"name": NAME, "title": "Immich core", "author": "Immich", "version": "1.0.0",
          "description": "The filters and actions the server carries out itself, on every server."}

_ASSET = ["asset"]
_TYPES = {"type": "array", "items": {"enum": ["IMAGE", "VIDEO"]}, "minItems": 1}
_DATE = {"type": "string", "description": "when the asset was taken, ISO 8601 in UTC"}
_ZONE = {"type": "string", "description": "an IANA time zone name or a fixed offset UTC+HH:MM"}
_LAT = {"type": "number", "minimum": -90, "maximum": 90}
_LNG = {"type": "number", "minimum": -180, "maximum": 180}


def _schema(properties: dict, required: list[str] | None = None) -> dict:
    out = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        out["required"] = required
    return out


METHODS = [
    {"name": "filter-type", "kind": "filter", "title": "Photo or video",
     "description": "Lets the run go on only for an asset whose type is one of the given types.",
     "schema": _schema({"types": _TYPES}, ["types"])},
    {"name": "filter-favorite", "kind": "filter", "title": "Favorite or not",
     "description": "Lets the run go on only for an asset whose favorite state is the given one (a favorite when "
                    "isFavorite is not given).",
     "schema": _schema({"isFavorite": {"type": "boolean"}})},
    {"name": "add-to-album", "kind": "action", "title": "Add to album",
     "description": "Adds the asset to the owner's album of the given name (or id), making the album when the owner "
                    "has none of that name.",
     "schema": _schema({"albumName": {"type": "string", "minLength": 1}, "albumId": {"type": "string"}})},
    {"name": "create-album", "kind": "action", "title": "Create album",
     "description": "Makes a new album of the given name and description that holds the asset.",
     "schema": _schema({"albumName": {"type": "string", "minLength": 1}, "description": {"type": "string"}},
                       ["albumName"])},
    {"name": "add-tags", "kind": "action", "title": "Add tags",
     "description": "Tags the asset with each given tag value (a full path such as Places/Busan), making the tags the "
                    "owner does not have.",
     "schema": _schema({"tags": {"type": "array", "items": {"type": "string", "minLength": 1}, "minItems": 1}},
                       ["tags"])},
    {"name": "set-location", "kind": "action", "title": "Set location",
     "description": "Sets the asset's position, and so its place.",
     "schema": _schema({"latitude": _LAT, "longitude": _LNG}, ["latitude", "longitude"])},
    {"name": "set-date", "kind": "action", "title": "Set date",
     "description": "Sets when the asset was taken, and the time zone it was taken in.",
     "schema": _schema({"dateTimeOriginal": _DATE, "timeZone": _ZONE}, ["dateTimeOriginal"])},
    {"name": "set-metadata", "kind": "action", "title": "Set metadata",
     "description": "Sets any of the asset's date, time zone, position and description.",
     "schema": _schema({"dateTimeOriginal": _DATE, "timeZone": _ZONE, "latitude": _LAT, "longitude": _LNG,
                        "description": {"type": "string"}})},
    {"name": "web-request", "kind": "action", "title": "Send web request",
     "description": "Sends a web request to an outside service, with the method, URL, headers and body given.",
     "schema": _schema({"method": {"enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
                        "url": {"type": "string", "pattern": "^https?://"}, "headers": {"type": "object"},
                        "body": {}}, ["url"])},
]

TEMPLATES = [
    {"name": "uploads-to-album", "title": "New uploads to an album", "triggerType": "asset_created",
     "description": "Adds every new photo and video to the album New uploads, making it when there is none.",
     "steps": [{"plugin": NAME, "method": "add-to-album", "config": {"albumName": "New uploads"}}]},
    {"name": "uploads-to-web", "title": "Tell a web service about new uploads", "triggerType": "asset_created",
     "description": "POSTs to a URL you give in its step's config each time a photo or video is uploaded.",
     "steps": [{"plugin": NAME, "method": "web-request", "config": {"method": "POST", "url": ""}}]},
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
    out = [f'INSERT INTO {schema}.plugins (id, name, title, description, author, version, "installedAt") VALUES '
           f"({_text(pid)}, {_text(NAME)}, {_text(PLUGIN['title'])}, {_text(PLUGIN['description'])}, "
           f"{_text(PLUGIN['author'])}, {_text(PLUGIN['version'])}, now()) ON CONFLICT (id) DO NOTHING;"]
    for m in METHODS:
        out.append(f'INSERT INTO {schema}.plugin_methods (id, "pluginId", name, kind, title, description, contexts, '
                   f"schema) VALUES ({_text(row_id('method', m['name']))}, {_text(pid)}, {_text(m['name'])}, "
                   f"{_text(m['kind'])}, {_text(m['title'])}, {_text(m['description'])}, {_json(_ASSET)}, "
                   f"{_json(m['schema'])}) ON CONFLICT (id) DO NOTHING;")
    for t in TEMPLATES:
        out.append(f'INSERT INTO {schema}.plugin_templates (id, "pluginId", name, title, description, "triggerType", '
                   f"steps) VALUES ({_text(row_id('template', t['name']))}, {_text(pid)}, {_text(t['name'])}, "
                   f"{_text(t['title'])}, {_text(t['description'])}, {_text(t['triggerType'])}, "
                   f"{_json(t['steps'])}) ON CONFLICT (id) DO NOTHING;")
    return "\n".join(out)
