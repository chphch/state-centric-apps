"""Share read-only checks of Joplin v3.7.22 (Joplin Server / Joplin Cloud shared notebooks)."""

JOPLIN_SERVER_TARGETS = (9, 10, 11)
"""Joplin Server, Joplin Cloud, Joplin Server (SAML). Basis: lib/models/utils/isJoplinServerVariant.ts"""


def needs_share_read_only_checks(item_type: int, change_from_sync: bool, sync_target: int, sync_user_id: str,
                                 invitation_count: int) -> bool:
    """Whether share permissions are checked for a write at all.

    Only notes (1), notebooks (2) and attachments (4), only for a Joplin
    Server variant target, only when the user id is known, not for writes made
    by sync, and only when the user has at least one share invitation.

    Basis: lib/models/utils/readOnly.ts#needsShareReadOnlyChecks.
    """
    if sync_target not in JOPLIN_SERVER_TARGETS:
        return False
    if change_from_sync:
        return False
    if not sync_user_id:
        return False
    if item_type not in (1, 2, 4):
        return False
    return invitation_count > 0


def share_is_read_only(share_id: str, sync_user_id: str, shares: list, invitations: list) -> bool:
    """Whether items in share `share_id` are read-only for the user.

    Not shared ('' share_id) → no. Owned by the user (a share with that id
    whose owner is the user) → no. No invitation for the share → no.
    Otherwise read-only when the invitation's can_write is 0.

    `shares`: rows {id, owner_user_id}; `invitations`: rows {share_id, can_write}.

    Basis: lib/models/utils/readOnly.ts#itemIsReadOnlySync.
    """
    if not share_id:
        return False
    share = next((s for s in shares if s["id"] == share_id), None)
    if share and share.get("owner_user_id") == sync_user_id:
        return False
    inv = next((i for i in invitations if i["share_id"] == share_id), None)
    if not inv:
        return False
    return not inv["can_write"]
