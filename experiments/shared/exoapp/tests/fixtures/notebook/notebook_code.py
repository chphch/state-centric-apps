"""The test app's app code: the one function its SQL calls (App code in test-1.md)."""
import re

ZONE = None


def exoapp_setup(zone):
    """Called once with the user's zone before the functions are used."""
    global ZONE
    ZONE = zone


def note_slug(title):
    """A note's short name: its title in lower case, every run of other characters a dash."""
    if title is None:
        return None
    return re.sub(r"[^a-z0-9]+", "-", str(title).lower()).strip("-")
