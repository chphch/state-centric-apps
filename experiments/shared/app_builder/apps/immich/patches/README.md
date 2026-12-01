# Immich v1.105.1 — bugs fixed in the app before it is ported

A bug of the original app is fixed in the app, and the port follows the fixed app (dataact `REQUIREMENTS.md` §평가 원칙 7, `../../../README.md` §옮기기). The fixes are applied to the release's compiled server code when its image is built: `../images/1.105.1/patches.js`, run from `../images/1.105.1/Dockerfile.app`. Fixes 1–3 were found in step 1, when the state spec's writer read the code and asked about it (`1.105.1.questions.md`, questions 7 and 15); fix 4 was found in experiment 1's condition 1, whose API agent got HTTP 500 for it (`../../../../../story_success/results.md` §조건 1 이 받은 HTTP 500 (결과를 본 뒤의 분석)). Each is confirmed by running its write on the original app before and after the fix, on a copy of the served database.

## 1. An album's owner cannot remove an asset that another member added

- Where: `server/src/services/album.service.ts#removeAssets` with `server/src/utils/asset.util.ts#removeAssets` and `server/src/cores/access.core.ts#checkAccessOther` (`ALBUM_REMOVE_ASSET`).
- Why it is a bug: `DELETE /api/album/:id/assets` first checks `ALBUM_REMOVE_ASSET` on the album (the owner or an editor passes). It then checks each asset against the permissions `ASSET_SHARE` and `ALBUM_REMOVE_ASSET`. The second check passes the asset ids to `album.checkOwnerAccess`, which looks them up as album ids, so it never matches. The per-asset `ALBUM_REMOVE_ASSET` is there to let the album's owner remove what others added, and the code that checks it reads the request's ids as the wrong kind.
- Fix: for the album's owner, an asset of the album passes as `ASSET_READ`, which the owner has for every asset of the owner's album. Others keep `ASSET_SHARE`: they remove assets they own or get from a partner.

## 2. Deleting a user who has tags fails

- Where: `server/src/services/user.service.ts#handleUserDelete`; the foreign keys in `server/src/migrations/1670257571385-CreateTagsTable.ts`; `server/src/entities/user.entity.ts` (`tags`, no cascade).
- Why it is a bug: `tags.userId` and `tag_asset.tagsId` are `ON DELETE NO ACTION`, and TypeORM's `remove(user)` does not delete the user's tags first. So the user-deletion job (after `DELETE /api/user/:id` with `force`, or when the delete delay runs out) fails on the foreign key, and the user stays deleted only softly. The job that should remove the user and the database disagree.
- Fix: the job deletes the user's tags, and their `tag_asset` rows, before it removes the user.

## 3. A library change that the app refuses is saved anyway

- Where: `server/src/services/library.service.ts#update`, `#validate`.
- Why it is a bug: `PUT /api/library/:id` saves the change first and only then checks the new import paths; a path with a problem answers 400 `Invalid import path: <reason>`, with no transaction around the two, so the change the app refused is kept. Found by step 1's basis check (`libraries.A3`).
- Fix: the import paths are checked before the change is saved; a path with a problem refuses the whole change, and nothing is saved.

## 4. Listing the memories fails for anyone who has a memory

- Where: `server/src/repositories/memory.repository.ts#search` with `server/src/dtos/memory.dto.ts#mapMemory` (`GET /api/memories`, `MemoryService.search`).
- Why it is a bug: `search` finds the owner's memories without the `assets` relation, while `get` loads it; `mapMemory` then reads `entity.assets.map`, which throws a TypeError, so `GET /api/memories` answers 500 `Failed to search memories` to anyone with at least one memory. The response's schema says each memory carries its assets, and `GET /api/memories/:id` returns them.
- Fix: `search` loads the `assets` relation, as `get` does.

## Confirmation

`probe_patches.py` in this folder runs the four writes on a copy of the served database. Run on 2026-11-27 on casablanca: with the release's image the owner's removal answered `no_permission` and the deleted user's row was still there after its job (1 row); with the image that fixes the first two, the removal answered `success` and the row was gone (0 rows). The third, before its fix: the change answered 400 `Invalid import path` and the library's importPaths were `{/probe/does-not-exist}`; with the image that fixes all three, the same change answered 400 and the importPaths stayed `{}`, while the first two kept their fixed results. Fix 4, run on 2026-11-30 on casablanca: with the image that fixes the first three, `GET /api/memories` for the person who has a memory answered HTTP 500 `Failed to search memories`; with the image that fixes all four, it answered 200 with the memory and its asset, while the first three kept their fixed results.
