// Fixes to four bugs of Immich v1.105.1's server, applied to the release's compiled code when the image is built
// (Dockerfile.app). What each fixes and why it is a bug: ../../patches/README.md. Each replacement must find its text
// exactly once, or the build fails, so a changed base image cannot be patched silently in the wrong place.
const fs = require('fs');

const PATCHES = [
  {
    file: '/usr/src/app/dist/services/album.service.js',
    // 1. An album's owner removes any asset of the album: the per-asset ALBUM_REMOVE_ASSET check took asset ids
    //    for album ids and never passed (the album itself was already checked just above).
    from: 'permissions: [access_core_1.Permission.ASSET_SHARE, access_core_1.Permission.ALBUM_REMOVE_ASSET] }',
    to: 'permissions: [access_core_1.Permission.ASSET_SHARE, ...(album.ownerId === auth.user.id ? ' +
        '[access_core_1.Permission.ASSET_READ] : [])] }',
  },
  {
    file: '/usr/src/app/dist/services/user.service.js',
    // 2. Deleting a user who has tags: tags.userId and tag_asset.tagsId are ON DELETE NO ACTION and the entity has no
    //    cascade, so the job failed on the foreign key and the user stayed; the user's tags go first now.
    from: '        await this.albumRepository.deleteAll(user.id);\n' +
          '        await this.userRepository.delete(user, true);',
    to: '        await this.albumRepository.deleteAll(user.id);\n' +
        '        await this.userRepository.userRepository.manager.query(\'DELETE FROM "tag_asset" WHERE "tagsId" IN ' +
        '(SELECT "id" FROM "tags" WHERE "userId" = $1)\', [user.id]);\n' +
        '        await this.userRepository.userRepository.manager.query(\'DELETE FROM "tags" WHERE "userId" = $1\', ' +
        '[user.id]);\n' +
        '        await this.userRepository.delete(user, true);',
  },
  {
    file: '/usr/src/app/dist/services/library.service.js',
    // 3. A library change is checked before it is saved: update saved the new import paths and only then answered
    //    400 for a path with a problem, so a refused change was kept. The save moves after the check (next entry).
    from: '        const library = await this.repository.update({ id, ...dto });\n' +
          '        if (dto.importPaths) {',
    to: '        if (dto.importPaths) {',
  },
  {
    file: '/usr/src/app/dist/services/library.service.js',
    from: '        return (0, library_dto_1.mapLibrary)(library);\n    }\n    async delete(id) {',
    to: '        const library = await this.repository.update({ id, ...dto });\n' +
        '        return (0, library_dto_1.mapLibrary)(library);\n    }\n    async delete(id) {',
  },
  {
    file: '/usr/src/app/dist/repositories/memory.repository.js',
    // 4. Listing the memories: search found them without their assets, and mapMemory reads entity.assets, so
    //    GET /api/memories answered 500 to anyone with a memory. search loads the assets as get does.
    from: '    search(ownerId) {\n        return this.repository.find({\n            where: {\n                ownerId,\n' +
          '            },\n            order: {\n                memoryAt: \'DESC\',\n            },\n        });',
    to: '    search(ownerId) {\n        return this.repository.find({\n            where: {\n                ownerId,\n' +
        '            },\n            order: {\n                memoryAt: \'DESC\',\n            },\n' +
        '            relations: {\n                assets: true,\n            },\n        });',
  },
];

for (const p of PATCHES) {
  const text = fs.readFileSync(p.file, 'utf8');
  const found = text.split(p.from).length - 1;
  if (found !== 1) {
    console.error(`patches.js: ${p.file}: the text to replace occurs ${found} times, not once`);
    process.exit(1);
  }
  fs.writeFileSync(p.file, text.replace(p.from, p.to));
  console.log(`patched ${p.file}`);
}
