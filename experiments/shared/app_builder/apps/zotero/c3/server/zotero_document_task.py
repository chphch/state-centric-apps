"""`zotero_document_task` · server: follows zotero.documentTasks. For a row with no outcome it asks the document's word processor
(Word, LibreOffice or Google Docs, through its Zotero plugin or the connector in the user's browser; `word_processor.run_task`) to
carry the task out, for the row's document and user, in taskID order: the tasks of one document run one after another, so a task
waits while an earlier one of its document has no outcome. The task's kind, its citation or note and the document's style and
locale go with the call. The processor's answer decides the outcome: `done`, or `failed` with the reason it gives (e.g. the
document is not open or the plugin does not answer). A processor that cannot be reached fails the task with that reason, and the
state stays as it was: the citations and the bibliography that the processor's answer describes are not written here.
"""
from __future__ import annotations

from typing import Any

import _common as C

PENDING = "t.status IS NULL"


def failed(reason: str, row: dict[str, Any], db: Any) -> dict[str, Any]:
    return C.failed_row(reason)


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    earlier = C.one(db, f'SELECT 1 AS n FROM {db.base}."documentTasks" WHERE "documentID" = %s AND "userID" = %s '
                        'AND "taskID" < %s AND "status" IS NULL', [row["documentID"], row["userID"], row["taskID"]])
    if earlier:
        raise C.Unavailable("an earlier task of the document has not run yet")
    doc = C.one(db, f'SELECT "title", "styleID", "locale" FROM {db.base}.documents WHERE "documentID" = %s AND "userID" = %s',
                [row["documentID"], row["userID"]])
    if doc is None:
        raise C.Refused("the document no longer exists")
    answer = C.outside("word_processor", "run_task", processor=row["processor"], document=doc["title"], kind=row["kind"],
                       citation=row["citationID"], note=row["noteItemID"], style=doc["styleID"], locale=doc["locale"])
    if answer.get("ok") is False:
        raise C.Refused(str(answer.get("error") or "the processor did not do it"))
    return C.done()
