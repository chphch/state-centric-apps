"""`write_sidecar` · server: follows immich.background_tasks. A waiting `write-sidecar` task writes the asset's
user-set immich.exif values (the columns of its lockedProperties: dateTimeOriginal, timeZone, latitude, longitude,
description) and the values of its tags into its XMP sidecar file: the file of its `sidecar` row in immich.asset_files
when it has one, else <originalPath>.xmp with a new `sidecar` row. The original is not written. The file holds what
the library set, in the XMP properties other photo tools read: exif:DateTimeOriginal (with the time zone's offset when
it is a fixed one), exif:GPSLatitude and exif:GPSLongitude, dc:description, and the tags as digiKam:TagsList and
lr:hierarchicalSubject.
"""
from __future__ import annotations

import datetime as dt
from typing import Any
from xml.sax.saxutils import escape

import _ext
import _release

PENDING = "t.status = 'waiting' AND t.name = 'write-sidecar'"


def dms(value: float, positive: str, negative: str) -> str:
    v = abs(float(value))
    degrees = int(v)
    return f"{degrees},{(v - degrees) * 60:.6f}{positive if value >= 0 else negative}"


def when(value: Any, zone: str | None) -> str:
    if isinstance(value, str):
        value = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    if zone and zone.startswith("UTC") and len(zone) == 9:
        sign = 1 if zone[3] == "+" else -1
        value = value.astimezone(dt.timezone(sign * dt.timedelta(hours=int(zone[4:6]), minutes=int(zone[7:9]))))
    return value.isoformat()


def xmp(exif: dict[str, Any], tags: list[str]) -> bytes:
    locked = exif.get("lockedProperties") or []
    props = []
    if "dateTimeOriginal" in locked and exif.get("dateTimeOriginal") is not None:
        props.append(f"<exif:DateTimeOriginal>{escape(when(exif['dateTimeOriginal'], exif.get('timeZone')))}"
                     "</exif:DateTimeOriginal>")
    if "timeZone" in locked and exif.get("timeZone"):
        props.append(f"<photoshop:DateCreatedTimeZone>{escape(exif['timeZone'])}</photoshop:DateCreatedTimeZone>")
    if "latitude" in locked and exif.get("latitude") is not None:
        props.append(f"<exif:GPSLatitude>{dms(exif['latitude'], 'N', 'S')}</exif:GPSLatitude>")
    if "longitude" in locked and exif.get("longitude") is not None:
        props.append(f"<exif:GPSLongitude>{dms(exif['longitude'], 'E', 'W')}</exif:GPSLongitude>")
    if "description" in locked and exif.get("description"):
        props.append(f'<dc:description><rdf:Alt><rdf:li xml:lang="x-default">{escape(exif["description"])}'
                     "</rdf:li></rdf:Alt></dc:description>")
    if tags:
        items = "".join(f"<rdf:li>{escape(t)}</rdf:li>" for t in tags)
        props.append(f"<digiKam:TagsList><rdf:Seq>{items}</rdf:Seq></digiKam:TagsList>")
        items = "".join(f"<rdf:li>{escape(t.replace('/', '|'))}</rdf:li>" for t in tags)
        props.append(f"<lr:hierarchicalSubject><rdf:Bag>{items}</rdf:Bag></lr:hierarchicalSubject>")
    body = "\n   ".join(props)
    return f"""<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about="" xmlns:exif="http://ns.adobe.com/exif/1.0/"
    xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/"
    xmlns:digiKam="http://www.digikam.org/ns/1.0/" xmlns:lr="http://ns.adobe.com/lightroom/1.0/">
   {body}
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>
""".encode()


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    a = _ext.asset(db, row["assetId"])
    rows = db.query(f'SELECT * FROM {db.rel("exif")} WHERE "assetId"::text = %s', [str(a["id"])])
    tags = [r["value"] for r in db.query(
        f'SELECT t.value FROM {db.rel("tag_assets")} ta JOIN {db.rel("tags")} t ON t.id = ta."tagId" '
        'WHERE ta."assetId" = %s ORDER BY t.value', [str(a["id"])])]
    data = xmp(rows[0] if rows else {}, tags)
    own = _ext.file_row(db, a["id"], "sidecar")
    if own is not None:
        _release.write_file(own["path"], data)
        return []
    path = f"{a['originalPath']}.xmp"
    _release.write_file(path, data)
    return [(f'INSERT INTO {db.rel("asset_files")} (id, "assetId", type, path, "isEdited", "createdAt") '
             "VALUES (%s, %s, 'sidecar', %s, false, %s)", [_ext.new_id(), str(a["id"]), path, _ext.now(db)])]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
