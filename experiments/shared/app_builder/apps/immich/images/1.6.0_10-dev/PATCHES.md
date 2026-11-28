# Immich v1.6.0_10-dev: the bugs the experiment's app has fixed

The port follows the original app's API path, and a bug of the original app is fixed in the app rather than copied
into the port (`../../../../README.md` §옮기기; dataact `REQUIREMENTS.md` §평가, principle 7). A bug is the app's code
disagreeing with itself: the code that checks a write and the code that stores it reading the request differently, or
the store silently skipping and the answer saying success. Step 1's writing session found these three in the code
(its questions 2, 3–4, 5 and 19, step 1 run `20261127-171705-write` of `immich/1.6.0_10-dev`); `Dockerfile.app`
applies the patches before it compiles the server.

| Patch | Where | The bug | The fix |
|---|---|---|---|
| `1-device-create-backup.patch` | `DeviceInfoService.create` | `POST /device-info` accepts `isAutoBackup` (`CreateDeviceInfoDto`) but never copies it, so a new device always gets false and the answer is success | a given `isAutoBackup` is stored; without it the column's default (false) stays |
| `2-device-update-fields.patch` | `DeviceInfoService.update` | `PATCH /device-info` passes the whole body to the update, so fields the DTO does not declare (`userId`, `id`, `notificationToken`, `createdAt`) are written too and an unknown field makes the update fail; without a `deviceId` it looks up an undefined device | only the DTO's own fields (`deviceType`, `isAutoBackup`) are written, a body with neither changes nothing, and a missing `deviceId` is refused like an unknown one (`Device Not Found`) |
| `3-upload-save-error.patch` | `AssetService.createUserAsset`, `AssetController.uploadFile` | when saving the asset fails (a second upload of the same `deviceAssetId` and `deviceId`, an `isFavorite` the database cannot read), the error is only logged, an EXIF job is queued for no asset and the answer is `ok` | the upload answers 400 with the save's error |

Each fix is confirmed by running the write that shows the bug on the patched app, `../../confirm_patches.py`: on
2026-11-27 at 17:36 all 4 of its checks passed (casablanca job `im16-patch`, code ba8cbf51). A new device kept
`isAutoBackup: true`; an update that also sent `userId` and `notificationToken` changed only `deviceType`; an update
without a `deviceId` got 400 `Device Not Found`; and a second upload of the same asset got 400 (the unique key on
deviceAssetId, userId and deviceId), leaving one asset row.
