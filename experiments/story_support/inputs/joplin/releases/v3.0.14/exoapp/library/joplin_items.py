"""Ids, titles and other item helpers of Joplin v3.0.14.

Values are in their stored form: ids are 32-character lowercase hex text,
times are epoch milliseconds (integers).
"""

import re
import time
import uuid

_ID_RE = re.compile(r"^[a-f0-9]{32}$")

CONFLICT_FOLDER_ID = "c04f1c7c04f1c7c04f1c7c04f1c7c04f"
TRASH_FOLDER_ID = "de1e7ede1e7ede1e7ede1e7ede1e7ede"


def new_id() -> str:
    """Return a new item id: a version 4 UUID without dashes (32 lowercase hex).

    Basis: packages/lib/uuid.ts#create (`uuidv4().replace(/-/g, '')`), used by
    packages/lib/BaseModel.ts#saveQuery for every new base item (BaseItem.useUuid).
    """
    return uuid.uuid4().hex


def is_valid_id(value: str) -> bool:
    """True when `value` is accepted as an id by the user-side validation.

    Basis: packages/lib/BaseModel.ts#userSideValidation
    (`/^[a-f0-9]{32}$/`, "ID must a 32-characters lowercase hexadecimal string").
    """
    return isinstance(value, str) and bool(_ID_RE.match(value))


def is_valid_user_time(value) -> bool:
    """True when a user_created_time / user_updated_time value passes validation.

    Basis: packages/lib/BaseModel.ts#userSideValidation: the value must be a
    number, not NaN and not negative.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if value != value:  # NaN
        return False
    return value >= 0


def now_ms() -> int:
    """Current time in epoch milliseconds, as `Date.now()` / `time.unixMs()`.

    Basis: packages/lib/time.ts#unixMs; Date.now() throughout the models.
    """
    return int(time.time() * 1000)


def unique_title(title: str, existing_titles, now: int = None) -> str:
    """Return the first free title: `title`, then `title (1)`, `title (2)`, ...

    `existing_titles` is the collection of titles that are taken (for notes:
    the titles of every row of joplin.notes, any folder, trashed or not,
    because the app calls it without a parent id). From the 100th try the
    suffix is the current time in ms; at 1000 tries the app gives up.

    Basis: packages/lib/models/BaseItem.ts#findUniqueItemTitle, used by
    packages/lib/models/Note.ts#duplicate (`uniqueTitle`).
    """
    taken = set(existing_titles)
    counter = 1
    title_to_try = title
    while True:
        if title_to_try not in taken:
            return title_to_try
        title_to_try = f"{title} ({counter})"
        counter += 1
        if counter >= 100:
            title_to_try = f"{title} ({now if now is not None else now_ms()})"
        if counter >= 1000:
            raise ValueError("Cannot find unique title")


def strip_left_slashes(title: str) -> str:
    """Remove every leading '/' and '\\' from a notebook title.

    Basis: packages/lib/models/Folder.ts#save (`stripLeftSlashes`, on when
    `userSideValidation` is set).
    """
    while title and title[0] in ("/", "\\"):
        title = title[1:]
    return title


def normalize_tag_title(title: str) -> str:
    """Trim and lowercase a tag title, as user-side tag saves do.

    Basis: packages/lib/models/Tag.ts#save (`o.title.trim().toLowerCase()`)
    and #setNoteTagsByTitles. JavaScript `trim` removes Unicode white space
    and line terminators; Python `str.strip()` is used here.
    """
    return title.strip().lower()


def display_parent_id(item_parent_id: str, item_deleted_time: int,
                      parent_exists: bool, parent_deleted_time: int) -> str:
    """Return the folder a note or notebook is shown under.

    Not trashed: its parent_id. Trashed and its parent folder is missing or not
    trashed: the trash folder. Trashed inside a trashed folder: its parent_id.

    Basis: packages/lib/services/trash/index.ts#getDisplayParentId.
    """
    if not item_deleted_time:
        return item_parent_id
    if not parent_exists or not parent_deleted_time:
        return TRASH_FOLDER_ID
    return item_parent_id


def selection_after_delete(list_ids, selected_ids, deleted_id):
    """Return the selection that remains after an item leaves a displayed list.

    `list_ids` is the displayed list (note list, notebook list or tag list) in
    display order, `selected_ids` the selected ids (one id for notebooks and
    tags). If a selected item was deleted, the item that took the place of the
    first selected one is selected; otherwise the selection is kept. With
    nothing selected the first remaining item is selected; selections past the
    end move to the last item; an empty list gives no selection.

    Basis: packages/lib/reducer.ts#handleItemDelete (actions NOTE_DELETE,
    FOLDER_DELETE, TAG_DELETE).
    """
    is_selected = deleted_id in selected_ids
    new_items = []
    new_indexes = []
    for item_id in list_ids:
        if is_selected:
            if selected_ids and selected_ids[0] == item_id:
                new_indexes.append(len(new_items))
        elif item_id in selected_ids:
            new_indexes.append(len(new_items))
        if item_id == deleted_id:
            continue
        new_items.append(item_id)
    if not new_items:
        new_indexes = []
    elif not new_indexes:
        new_indexes = [0]
    else:
        for i in new_indexes:
            if i >= len(new_items):
                new_indexes = [len(new_items) - 1]
                break
    return [new_items[i] for i in new_indexes]
