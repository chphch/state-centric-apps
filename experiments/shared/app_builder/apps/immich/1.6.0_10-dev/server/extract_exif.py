"""`extract_exif` · server: follows immich.background_tasks (Immich v1.6.0_10-dev). A waiting `extract-exif` task reads
the asset's original file and adds its immich.exif row, as the app's job does
(server/src/modules/background-task/background-task.processor.ts#extractExif).

The script below is that function's lines, run with the release's exifr in the release's app container (_release.py):
it reads the file at the task's originalPath, parses it with exifr's defaults, and builds the row with every value
through `|| null`. Two of its inputs the app's job takes from the upload, which the port has no record of: the file's
name, which is the upload part's name (exif.imageName), and its size. The port rebuilds the name as the app's own
client, the mobile app, gives it, the stored file's name up to its first dot (step 1's answers 8 and 27), and reads the
size from the stored file, which is the size multer received. The deployment runs with Mapbox off (answer 13), so there
is no reverse geocoding and city, state and country stay NULL.

A run fails, and adds no row, where the app's job fails: the file cannot be read, exifr finds no EXIF (exifData is
undefined and its first read throws), a date is not a valid time, or the app's INSERT fails, because the asset is gone
(the foreign key), the asset has an exif row already (the unique key) or the size does not fit fileSizeInByte's 32
bits (answer 15). Those three the body checks before it returns the row, so that the INSERT, which runs in the
outcome's transaction, does not fail there.
"""
from __future__ import annotations

from typing import Any

import _release

PENDING = "t.status = 'waiting' AND t.name = 'extract-exif'"

SCRIPT = r"""
const fs = require('fs');
const path = require('path');
const exifr = require('exifr');
(async () => {
  const originalPath = JSON.parse(process.argv[1]);
  const fileBuffer = await fs.promises.readFile(originalPath);
  const fileName = path.basename(originalPath).split('.')[0];
  const fileSize = fileBuffer.length;

  const exifData = await exifr.parse(fileBuffer);

  const newExif = {};
  newExif.make = exifData['Make'] || null;
  newExif.model = exifData['Model'] || null;
  newExif.imageName = fileName || null;
  newExif.exifImageHeight = exifData['ExifImageHeight'] || null;
  newExif.exifImageWidth = exifData['ExifImageWidth'] || null;
  newExif.fileSizeInByte = fileSize || null;
  newExif.orientation = exifData['Orientation'] || null;
  newExif.dateTimeOriginal = exifData['DateTimeOriginal'] || null;
  newExif.modifyDate = exifData['ModifyDate'] || null;
  newExif.lensModel = exifData['LensModel'] || null;
  newExif.fNumber = exifData['FNumber'] || null;
  newExif.focalLength = exifData['FocalLength'] || null;
  newExif.iso = exifData['ISO'] || null;
  newExif.exposureTime = exifData['ExposureTime'] || null;
  newExif.latitude = exifData['latitude'] || null;
  newExif.longitude = exifData['longitude'] || null;

  for (const k of ['dateTimeOriginal', 'modifyDate']) {
    if (newExif[k] instanceof Date) {
      if (isNaN(newExif[k].getTime())) {
        throw new Error(`invalid input syntax for type timestamp with time zone: "${newExif[k]}"`);
      }
      newExif[k] = newExif[k].toISOString();
    }
  }
  process.stdout.write(JSON.stringify(newExif));
})().catch((e) => { process.stderr.write(String((e && e.message) || e)); process.exit(3); });
"""

COLUMNS = ("make", "model", "imageName", "exifImageHeight", "exifImageWidth", "fileSizeInByte", "orientation",
           "dateTimeOriginal", "modifyDate", "lensModel", "fNumber", "focalLength", "iso", "exposureTime",
           "latitude", "longitude")
INTEGERS = ("exifImageHeight", "exifImageWidth", "fileSizeInByte", "iso")  # integer columns of the app's exif table
INT_MAX = 2 ** 31 - 1


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    values = _release.node(SCRIPT, row["originalPath"] or "")
    for column in INTEGERS:
        v = values.get(column)
        if v is not None and (not isinstance(v, int) or not -INT_MAX - 1 <= v <= INT_MAX):
            raise _release.AttemptFailed(f'value "{v}" is out of range for type integer')
    if not _release.asset_exists(db, row["assetId"]):
        raise _release.AttemptFailed(_release.EXIF_FOREIGN_KEY)
    if db.query(f'SELECT 1 FROM {db.rel("exif")} WHERE "assetId"::text = %s', [str(row["assetId"])]):
        raise _release.AttemptFailed('duplicate key value violates unique constraint "REL_c0117fdbc50b917ef9067740c4"')
    names = ", ".join(f'"{c}"' for c in ("assetId", *COLUMNS))
    marks = ", ".join(["%s"] * (1 + len(COLUMNS)))
    return [(f"INSERT INTO {db.rel('exif')} ({names}) VALUES ({marks})",
             [str(row["assetId"]), *(values.get(c) for c in COLUMNS)])]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
