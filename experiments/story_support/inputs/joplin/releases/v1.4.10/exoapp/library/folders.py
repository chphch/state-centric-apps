"""Notebook (folder) logic of Joplin v1.4.10 that the state schema cannot express.

Values are in stored form (epoch ms ints, 32-hex ids). Standard library only.
"""

from typing import Dict, Iterable, List, Optional, Sequence

CONFLICT_FOLDER_ID = "c04f1c7c04f1c7c04f1c7c04f1c7c04f"

SUPPORTED_LOCALES = [
    "en_GB", "ar", "bg_BG", "bs_BA", "ca", "cs_CZ", "da_DK", "de_DE", "el_GR", "en_US",
    "eo", "es_ES", "et_EE", "eu", "fa", "fr_FR", "gl_ES", "hr_HR", "id_ID", "it_IT",
    "ja_JP", "ko", "nb_NO", "nl_BE", "nl_NL", "pl_PL", "pt_BR", "pt_PT", "ro", "ru_RU",
    "sl_SI", "sr_RS", "sv", "th_TH", "tr_TR", "vi", "zh_CN", "zh_TW",
]

# Translations of "Conflicts" and "Restored Notes" in packages/lib/locales/*.json.
_CONFLICTS = {
    "ar": "التعارضات", "bg_BG": "Конфликти", "bs_BA": "Sukobi", "ca": "Conflictes",
    "cs_CZ": "Konflikty", "da_DK": "Konflikter", "de_DE": "Konflikte", "el_GR": "Διενέξεις",
    "eo": "Konfliktoj", "es_ES": "Conflictos", "et_EE": "Konfliktid", "eu": "Gatazkak",
    "fa": "تداخل ها", "fr_FR": "Conflits", "gl_ES": "Conflitos", "hr_HR": "Sukobi",
    "id_ID": "Konflik", "it_IT": "Conflitti", "ja_JP": "衝突", "ko": "충돌",
    "nb_NO": "Konflikter", "nl_BE": "Conflicten", "nl_NL": "Conflicten", "pl_PL": "Konflikty",
    "pt_BR": "Conflitos", "pt_PT": "Conflitos", "ro": "Conflicte", "ru_RU": "Конфликты",
    "sl_SI": "Konfikti", "sr_RS": "Неслагања", "sv": "Konflikter", "th_TH": "ขัดแย้ง",
    "tr_TR": "Çakışmalar", "vi": "Xung đột", "zh_CN": "冲突", "zh_TW": "衝突",
}
_RESTORED = {
    "ar": "الملاحظات المستعادة", "bg_BG": "Възстановени бележки", "bs_BA": "Rekonstruisane bilješke",
    "ca": "Notes restaurades", "cs_CZ": "Obnovené Poznámky", "da_DK": "Gendannede noter",
    "de_DE": "Wiederhergestellte Notizen", "el_GR": "Ανακτημένες σημειώσεις", "eo": "Restaŭritaj Notoj",
    "es_ES": "Notas restauradas", "et_EE": "Taastatud märkmed", "fa": "یادداشت های بازیابی شده",
    "fr_FR": "Notes restaurées", "id_ID": "Catatan yang Dipulihkan", "it_IT": "Ripristina note",
    "ja_JP": "復元されたノート", "ko": "복구된 노트들", "nb_NO": "Gjenopprettede notater",
    "nl_NL": "Herstelde notities", "pl_PL": "Przywrócone notatki", "pt_BR": "Notas restauradas",
    "pt_PT": "Notas Recuperadas", "ru_RU": "Восстановленные заметки", "sr_RS": "Повраћене белешке",
    "sv": "Återställda anteckningar", "tr_TR": "Geri Yüklenen Notlar", "vi": "Hồi phục Notes",
    "zh_CN": "已恢复的笔记", "zh_TW": "恢復的記事",
}


def closest_supported_locale(name: str) -> str:
    """Return the locale the app uses for a locale name.

    Basis: packages/lib/locale.ts#closestSupportedLocale - exact match, else the
    first supported locale with the same language code, else en_GB.
    """
    if name in SUPPORTED_LOCALES:
        return name
    language = name.split("_")[0].split("-")[0].lower()
    for loc in SUPPORTED_LOCALES:
        if loc.split("_")[0] == language:
            return loc
    return "en_GB"


def conflict_folder_title(locale: str) -> str:
    """Return the reserved title of the conflict folder in the app language.

    Basis: packages/lib/models/Folder.js#conflictFolderTitle = _('Conflicts'),
    translated with the setting `locale` (packages/lib/locale.ts#_ falls back to
    the English text when the catalogue has no translation).
    """
    return _CONFLICTS.get(closest_supported_locale(locale), "Conflicts")


def restored_notes_folder_title(locale: str) -> str:
    """Return the title of the notebook revisions are restored into.

    Basis: packages/lib/services/RevisionService.js#restoreFolderTitle =
    _('Restored Notes') in the setting `locale`.
    """
    return _RESTORED.get(closest_supported_locale(locale), "Restored Notes")


def strip_left_slashes(title: str) -> str:
    """Return a notebook title without leading '/' or '\\'.

    Basis: packages/lib/models/Folder.js#save with userSideValidation
    (stripLeftSlashes defaults to true).
    """
    while title and title[0] in "/\\":
        title = title[1:]
    return title


def descendant_ids(folder_id: str, folders: Sequence[dict]) -> List[str]:
    """Return the ids of all sub-notebooks of a notebook, depth first.

    Basis: packages/lib/models/Folder.js#childrenIds (and the recursion of
    Folder.delete over subFolderIds).
    """
    out: List[str] = []
    for f in folders:
        if f.get("parent_id") == folder_id and f["id"] != folder_id:
            out.append(f["id"])
            out.extend(descendant_ids(f["id"], folders))
    return out


def can_nest_under(folder_id: str, target_folder_id: Optional[str], folders: Sequence[dict]) -> bool:
    """Tell whether the side bar may move a notebook under another one.

    Basis: packages/lib/models/Folder.js#canNestUnder (used by
    Folder.moveToFolder, the side-bar drag and drop): not itself, neither is the
    conflict folder, any target at root ('' or None) is fine, otherwise walking
    up from the target must not meet the moved notebook. A target, or a notebook
    named by a parent_id up the target's chain, that does not exist makes the app
    throw (TypeError on a missing row) and write nothing; this returns False.
    """
    if folder_id == target_folder_id:
        return False
    if CONFLICT_FOLDER_ID in (folder_id, target_folder_id):
        return False
    if not target_folder_id:
        return True
    by_id: Dict[str, dict] = {f["id"]: f for f in folders}
    current = target_folder_id
    seen = set()
    while True:
        folder = by_id.get(current)
        if folder is None:
            return False
        if not folder.get("parent_id"):
            return True
        if folder["parent_id"] == folder_id:
            return False
        if current in seen:
            return True
        seen.add(current)
        current = folder["parent_id"]


def folders_for_display(folders: Sequence[dict], notes: Sequence[dict],
                        settings: Dict[str, object]) -> List[dict]:
    """Return the notebook list as the side bar shows it, with note_count.

    Basis: packages/lib/folders-screen-utils.js#allForDisplay: ordered by title
    (binary order), DESC when `folders.sortOrder.reverse`; when
    `folders.sortOrder.field` is last_note_user_updated_time, ordered by
    Folder.orderByLastModified; when `showNoteCounts`, Folder.addNoteCounts adds
    note_count = notes of the folder and of all its descendants, counting
    completed to-dos only when `showCompletedTodos`. The conflict folder is
    appended when a conflict note exists (Folder.all includeConflictFolder).
    """
    reverse = bool(settings.get("folders.sortOrder.reverse", False))
    out = sorted((dict(f) for f in folders), key=lambda f: f.get("title") or "", reverse=reverse)
    if settings.get("folders.sortOrder.field", "title") == "last_note_user_updated_time":
        out = order_by_last_modified(out, notes, "DESC" if reverse else "ASC")
    if any(n.get("is_conflict") for n in notes):
        out.append({"id": CONFLICT_FOLDER_ID, "parent_id": "", "title": None, "type_": 2})
    if settings.get("showNoteCounts", True):
        include_completed = bool(settings.get("showCompletedTodos", True))
        by_id = {f["id"]: f for f in out}
        for f in out:
            f["note_count"] = 0
        counts: Dict[str, int] = {}
        for n in notes:
            if not include_completed and n.get("is_todo") and n.get("todo_completed"):
                continue
            counts[n.get("parent_id")] = counts.get(n.get("parent_id"), 0) + 1
        for fid in [f["id"] for f in folders]:
            c = counts.get(fid, 0)
            parent = fid
            while parent:
                f = by_id.get(parent)
                if not f:
                    break
                f["note_count"] = f.get("note_count", 0) + c
                if f["id"] == f.get("parent_id"):
                    break
                parent = f.get("parent_id")
    return out


def order_by_last_modified(folders: Sequence[dict], notes: Sequence[dict], direction: str = "DESC") -> List[dict]:
    """Order notebooks by the latest user_updated_time of their notes.

    Basis: packages/lib/models/Folder.js#orderByLastModified - a notebook takes
    the latest note time of itself or any descendant; notebooks without notes use
    their own user_updated_time.
    """
    times: Dict[str, int] = {}
    for n in notes:
        pid = n.get("parent_id")
        if pid:
            times[pid] = max(times.get(pid, 0), n.get("user_updated_time") or 0)
    by_id = {f["id"]: f for f in folders}

    def apply_to_parent(fid, seen):
        f = by_id.get(fid)
        if not f or not f.get("parent_id") or f["parent_id"] not in by_id or fid in seen:
            return
        seen.add(fid)
        pid = f["parent_id"]
        if not (times.get(pid) and times[pid] >= times.get(fid, 0)):
            times[pid] = times.get(fid, 0)
        apply_to_parent(pid, seen)

    for fid in list(times.keys()):
        apply_to_parent(fid, set())
    sign = 1 if direction.upper() == "DESC" else -1
    return sorted(folders, key=lambda f: sign * -(times.get(f["id"]) or f.get("user_updated_time") or 0))


def default_folder(folders: Sequence[dict]) -> Optional[dict]:
    """Return the notebook the app falls back to.

    Basis: packages/lib/models/Folder.js#defaultFolder - the notebook with the
    largest created_time (used for activeFolderId at start and for data-API notes
    without parent_id).
    """
    if not folders:
        return None
    return max(folders, key=lambda f: f.get("created_time") or 0)
