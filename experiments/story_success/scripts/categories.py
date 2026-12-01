"""The app categories of this experiment's three apps, for the shared request steps (../../shared/requests/scripts):
the words and examples their prompts put in their ${NAME} slots (../../shared/categories/__init__.py, SLOTS).

The shared loader finds a category as a module file in ../../shared/categories/, which this experiment does not
change; it also returns a category already in sys.modules under its key, so register(app) builds the module here and
puts it there before any shared step is imported. The slots of steps 1-4 (virtual users, which this experiment does
not make) are left empty; the shared code stops if a prompt it runs needs one of them.

OUTSIDE_EXAMPLES is this experiment's own slot: the examples, in requests.py's prompt for an X story, of what can
happen outside what the app holds (the to-do request writer of ../../extended_app_success/ named a map, an address
lookup, the phone's location, a calendar and a sync server). Standard library only.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import types
from pathlib import Path

EXPERIMENTS = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("dataact_categories",
                                               EXPERIMENTS / "shared" / "categories" / "__init__.py")
_categories = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_categories)

# The app's category name (DATAACT_CATEGORY) per app.
NAME = {"immich": "photos", "listenbrainz": "listening", "wger": "fitness", "tasksorg": "tasks",
        "zotero": "references", "joplin": "notes"}

WORDS = {
    "photos": dict(
        STUDY="how people in the United States keep and look back on their photos and videos",
        APP="photo library app", AN_APP="a photo library app", APPS="photo library apps",
        ASSISTANT="photo assistant", THINGS="photos and videos", ITEMS="photos and videos",
        ITEM="photo or video", AN_ITEM="a photo or video",
        TOPIC="their photos and videos: albums, the people and places in them, favorites, sharing and what they "
              "took when",
        OPTIONS_EXAMPLE="the beach album or the hiking album?",
        OVERRIDES="photos get added to or removed from albums, favorited, archived, moved to the trash or restored, "
                  "their dates or places get corrected, the people in them get named or merged, and shared links get "
                  "changed or removed",
        EITHER_OR="Is the photo of the lighthouse still in the trash, or did I restore it?",
        EITHER_OR_OPTION="still in the trash",
        PLAIN_OR="Did I take any photos or videos in Portland last month?",
        READ_COVERS="photos only or videos too, archived or trashed ones or not, photos someone shared with them or "
                    "only their own",
        READ_RECORDED="in an album, as a favorite, by the name of a person in it, or by the place or date it was "
                      "taken",
        READ_MEANS='"last summer" as June to August or one trip in it; "this year" as since January or the last '
                   'twelve months; "recent" as recently taken or recently added',
        READ_COUNTS="a burst or a live photo as one photo or several, a duplicate, a photo in the trash, a photo "
                    "someone shared with them",
        OUTSIDE_EXAMPLES="a model that recognizes faces, objects or text in photos, a map or place lookup, the "
                         "phone's camera roll, a server the app syncs with, a link sent to someone",
    ),
    "listening": dict(
        STUDY="how people in the United States keep track of the music they listen to",
        APP="music listening history service", AN_APP="a music listening history service",
        APPS="music listening history services", ASSISTANT="music assistant", THINGS="listening history",
        ITEMS="listens", ITEM="listen", AN_ITEM="a listen",
        TOPIC="their music: what they listened to, the songs they loved or hated, playlists, the people they follow "
              "and their listening statistics",
        OPTIONS_EXAMPLE="the road trip playlist or the workout playlist?",
        OVERRIDES="listens get deleted, feedback on a song gets changed or removed, playlists get renamed, reordered, "
                  "edited or deleted, follows get added or removed, and statistics change as new listens come in",
        EITHER_OR="Is Karma Police still in my road trip playlist, or did I take it out?",
        EITHER_OR_OPTION="still in my road trip playlist",
        PLAIN_OR="Did I listen to any Beatles or Rolling Stones songs this week?",
        READ_COVERS="every listen or only those of one artist or album, listens they deleted or not, songs in any "
                    "playlist or only one",
        READ_RECORDED="as a listen, as feedback (loved or hated), in a playlist, as a pinned song, or as a "
                      "recommendation",
        READ_MEANS='"this week" as since Monday or the last seven days; "most played" by number of listens or by '
                   'time; "lately" as this month or the last few weeks',
        READ_COUNTS="a song played twice in a row, a listen of a few seconds, a deleted listen, a song in a playlist "
                    "someone else made",
        OUTSIDE_EXAMPLES="a streaming service that plays songs, a music database that looks up artists, albums or "
                         "songs, a recommendation engine, another listening service the history is imported from",
    ),
    "fitness": dict(
        STUDY="how people in the United States keep track of their workouts, body weight and what they eat",
        APP="workout and nutrition log app", AN_APP="a workout and nutrition log app",
        APPS="workout and nutrition log apps", ASSISTANT="fitness assistant", THINGS="workouts, weight and meals",
        ITEMS="entries", ITEM="entry", AN_ITEM="an entry",
        TOPIC="their training and eating: workout routines and sessions, the sets and weights they lifted, their "
              "body weight and measurements, and their meals and nutrition plans",
        OPTIONS_EXAMPLE="leg day or push day?",
        OVERRIDES="weights and reps get corrected, sets, exercises or whole sessions get deleted or moved to another "
                  "day, routines get edited, body weight entries get fixed, and meals or nutrition plans get changed",
        EITHER_OR="Did I log a workout yesterday, or did I skip it?",
        EITHER_OR_OPTION="skip it",
        PLAIN_OR="Did I do any squats or lunges this week?",
        READ_COVERS="every routine or only the active one, warm-up sets or only working sets, the meals eaten or the "
                    "meals a plan lays out",
        READ_RECORDED="as a logged workout session, a set in a routine, a body weight entry or a measurement; in a "
                      "nutrition plan or as a meal eaten",
        READ_MEANS='"this week" as since Monday or the last seven days; "my best" as the heaviest weight or the most '
                   'reps; "today\'s calories" as what was eaten or what the plan allows',
        READ_COUNTS="a warm-up set, a set logged twice, a skipped exercise, a meal that was planned but not eaten",
        OUTSIDE_EXAMPLES="a food database that looks up nutrition values, a barcode scanner, a phone or watch that "
                         "records workouts, a server the app syncs with",
    ),
    "tasks": dict(  # the words of ../../shared/categories/todo.py (the to-do category of the first experiments)
        STUDY="how people in the United States keep track of their personal to-dos",
        APP="to-do app", AN_APP="a to-do app", APPS="to-do apps", ASSISTANT="to-do assistant", THINGS="to-dos",
        ITEMS="to-dos", ITEM="to-do", AN_ITEM="a to-do", TOPIC="the things they need to do",
        OPTIONS_EXAMPLE="recycling or general?",
        OVERRIDES="items get done, moved, handed off or dropped",
        EITHER_OR="Is it due today, or do I have till later?",
        EITHER_OR_OPTION="due today",
        PLAIN_OR="Is anything due Friday or Saturday?",
        READ_COVERS="all of them or some, a parent to-do or its steps too",
        READ_RECORDED="on a line of the title or in a note; in a list, a tag or a section; as a reminder or a due time",
        READ_MEANS='"top of my list" by due date or by the person\'s own order; "my normal night time"; "this week"',
        READ_COUNTS="done late, done by someone else, checked off but kept",
        OUTSIDE_EXAMPLES="a map or an address lookup, the phone's location, the phone's calendar, a sync server the "
                         "app's lists are kept on",
    ),
    "references": dict(
        STUDY="how researchers and students in the United States keep track of the papers, books and web pages they "
              "read and cite",
        APP="reference manager", AN_APP="a reference manager", APPS="reference managers",
        ASSISTANT="research assistant", THINGS="papers, books and notes", ITEMS="items", ITEM="item", AN_ITEM="an item",
        TOPIC="their research reading: the papers, books and web pages they collect, the notes, tags and "
              "collections they organize them with, and the citations they make",
        OPTIONS_EXAMPLE="the thesis collection or the reading list collection?",
        OVERRIDES="items get retagged, moved to another collection, merged as duplicates, trashed or restored, and "
                  "notes and attachments get edited or removed",
        EITHER_OR="Is that paper in my thesis collection, or did I only tag it?",
        EITHER_OR_OPTION="in my thesis collection",
        PLAIN_OR="Do I have any papers by Kahneman or Tversky from before 2000?",
        READ_COVERS="every item or only top-level items, a paper's notes and attachments too, items in the trash or "
                    "not",
        READ_RECORDED="as a field of an item, a creator, a tag, a note or an attachment; in a collection or a saved "
                      "search",
        READ_MEANS='"recent" as added lately or published lately; "my papers" as items I wrote or items I own; "this '
                   'year" as the calendar year or the last twelve months',
        READ_COUNTS="a duplicate copy, an item in the trash, a note under an item, a linked file that is missing",
        OUTSIDE_EXAMPLES="a publisher's site or a DOI lookup that fills in an item's details, a word processor that "
                          "cites items, a sync server the library is kept on, a PDF viewer that opens an attachment",
    ),
    "notes": dict(
        STUDY="how people in the United States keep and look back on their notes",
        APP="note-taking app", AN_APP="a note-taking app", APPS="note-taking apps", ASSISTANT="notes assistant",
        THINGS="notes, notebooks and to-dos", ITEMS="notes", ITEM="note", AN_ITEM="a note",
        TOPIC="their notes: the notebooks and tags they file them under, the to-dos and reminders among them, the "
              "files attached to them, their older versions, and what they share with others",
        OPTIONS_EXAMPLE="the meeting notes or the project notes?",
        OVERRIDES="notes get edited, moved to another notebook, retagged, copied, moved to the trash or restored, "
                  "to-dos get checked off or reopened, attachments get added or removed, and notebooks get renamed, "
                  "merged or deleted",
        EITHER_OR="Is the recipe note still in the trash, or did I restore it?",
        EITHER_OR_OPTION="still in the trash",
        PLAIN_OR="Do I have any notes about taxes or insurance from last year?",
        READ_COVERS="notes only or to-dos too, notes in the trash or not, notes in a notebook only or in its "
                    "sub-notebooks too, a note's older versions or only its current text",
        READ_RECORDED="in the title or in the body; in a notebook, with a tag, as a to-do or as an attachment; in "
                      "an older version of the note",
        READ_MEANS='"recent" as created lately or changed lately; "my notes" as the notes in one notebook or all of '
                   'them; "this week" as since Monday or the last seven days',
        READ_COUNTS="a note in the trash, a to-do that is checked off, an older version of a note, a conflicting "
                    "copy a sync left behind",
        OUTSIDE_EXAMPLES="a sync service the notes are kept on, a text editor or other program that opens a note or "
                         "an attachment, the phone's clipboard or share menu, a web page a note is published to",
    ),
}

# Steps 1-4 (virtual users) are not run: their slots are empty, so a shared prompt that needs one stops.
EMPTY = dict(USERS_DATA=None, REQUESTS_DATA=None, APP_FEATURES=None, NEEDS=[], N_REGULAR=0, CELLS_PER=0, SEED=0,
             AXES=(), HABIT={}, allowed=lambda axis, first: [], LEAD_TRAITS=[], LEAD_FIRST=[], FIRST_TODAY=None,
             PROFILE_STUDY=None, WEEK_ROUTINE=None, HOUSEHOLD_SPLIT=None, HABIT_NOTES=None, APP_EVENTS=None,
             HABIT_USE=None, LOG_LINES=(0, 0), SAID_MIX=None, LOOSE_ENDS=None, OPEN_AT_END=None, PLAIN_WORDS=None,
             N_MOMENTS=0)


def register(app: str) -> types.ModuleType:
    """The category of app as a module in sys.modules under the shared loader's key, and DATAACT_CATEGORY set to it;
    stops on a missing slot or a { or } in a slot's text, as the shared loader does for a file."""
    name = NAME[app]
    key = f"dataact_category_{name}"
    module = types.ModuleType(key)
    module.__dict__.update(EMPTY)
    module.__dict__.update(WORDS[name])
    missing = [slot for slot in _categories.SLOTS if not hasattr(module, slot)]
    braced = [slot for slot, value in vars(module).items()
              if isinstance(value, str) and ("{" in value or "}" in value)]
    if missing or braced:
        raise SystemExit(f"category {name}: missing slots {missing}; {{ or }} in {braced}")
    os.environ[_categories.ENV] = name
    sys.modules[key] = module
    return module
