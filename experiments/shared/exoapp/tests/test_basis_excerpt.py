"""Tests of the code a basis judgment is shown (basis.excerpt): the declaration of the cited name in the file's
language, cut by brace depth. The first three are the cases found checking Tasks.org 15.13's basis (a Kotlin
`.let {` read as a definition, `val x = f(` matched before `fun f(`, an excerpt ended at a line whose braces open
and close on it). Standard library only:

    python3 -m unittest discover -s experiments/shared/exoapp/tests -p 'test_basis_excerpt.py' -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
from exoapp.basis import excerpt  # noqa: E402


def cut(source: str, name: str, path: str) -> list[str]:
    """The excerpt's lines without their numbers."""
    text = excerpt(source, name, path, before=0)
    assert text is not None
    return [line[7:] for line in text.splitlines()]


class KotlinCases(unittest.TestCase):
    def test_a_let_block_is_not_a_definition(self):
        source = """class TaskMover {
    fun move(task: Task) {
        task.parent.let { createCaldavSubtree(it) }
    }

    suspend fun createCaldavSubtree(tasks: List<Task>) {
        tasks.forEach { save(it) }
        done()
    }

    fun other() = 1
}
"""
        lines = cut(source, "createCaldavSubtree", "TaskMover.kt")
        self.assertEqual(lines[0], "    suspend fun createCaldavSubtree(tasks: List<Task>) {")
        self.assertEqual(lines[-1], "    }")
        self.assertIn("        done()", lines)

    def test_the_declaration_before_an_earlier_call(self):
        source = """val remote = remoteList(account)

fun remoteList(account: Account): List<String> {
    return listOf(account.id)
}
"""
        self.assertEqual(cut(source, "remoteList", "TaskCreator.kt"),
                         ["fun remoteList(account: Account): List<String> {", "    return listOf(account.id)", "}"])

    def test_braces_closed_on_one_line_do_not_end_it(self):
        source = """fun updateTimer(
    task: Task,
    onDone: () -> Unit = {},
) {
    if (task.timerStart > 0) { task.elapsedSeconds += 1 }
    onDone()
}

fun next() {}
"""
        lines = cut(source, "updateTimer", "TimerPlugin.kt")
        self.assertEqual(lines[-2:], ["    onDone()", "}"])
        self.assertNotIn("fun next() {}", lines)

    def test_a_body_goes_on_through_else_and_a_use_shows_its_function(self):
        source = """import org.tasks.data.entity.CaldavAccount.Companion.TYPE_GOOGLE_TASKS

class Provider {
    suspend fun getStartupFilter(): Filter =
        if (preferences.getBoolean(R.string.p_open_last_viewed_list, true)) {
            getLastViewedFilter()
        } else {
            getDefaultOpenFilter()
        }

    private suspend fun getAuthToken(name: String) {
        val account = caldavDao.getAccount(TYPE_GOOGLE_TASKS, name)
        save(account)
    }
}
"""
        self.assertEqual(cut(source, "getStartupFilter", "DefaultFilterProvider.kt")[-2:],
                         ["            getDefaultOpenFilter()", "        }"])
        # declared in another file: the function that uses it here, not the import
        self.assertEqual(cut(source, "TYPE_GOOGLE_TASKS", "GtasksLoginActivity.kt"),
                         ["    private suspend fun getAuthToken(name: String) {",
                          "        val account = caldavDao.getAccount(TYPE_GOOGLE_TASKS, name)", "        save(account)",
                          "    }"])

    def test_a_property_an_extension_and_an_annotation_argument(self):
        source = """@Entity(
    tableName = "caldav_tasks",
    foreignKeys = [
        ForeignKey(entity = Task::class, childColumns = ["cd_task"], onDelete = CASCADE),
    ],
)
data class CaldavTask(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
) {
    companion object {
        const val KEY = "}"
    }
}

val Task.isRecurring: Boolean
    get() = recurrence?.isNotBlank() == true
"""
        self.assertEqual(cut(source, "KEY", "CaldavTask.kt"), ['        const val KEY = "}"'])
        self.assertEqual(cut(source, "foreignKeys", "CaldavTask.kt")[-1], ")")
        self.assertEqual(cut(source, "CaldavTask", "CaldavTask.kt")[-1], "}")
        self.assertEqual(cut(source, "isRecurring", "Task.kt"),
                         ["val Task.isRecurring: Boolean", "    get() = recurrence?.isNotBlank() == true"])


class OtherLanguages(unittest.TestCase):
    def test_a_return_is_not_a_declaration(self):
        source = """public class TaskCreator {
    public Task quickAdd(String title) {
        Task t = prepare(title);
        return createTask(title);
    }

    public Task createTask(String title) {
        return new Task(title);
    }
}
"""
        self.assertEqual(cut(source, "createTask", "TaskCreator.java")[0], "    public Task createTask(String title) {")
        self.assertEqual(cut(source, "createTask", "TaskCreator")[0], "    public Task createTask(String title) {")

    def test_a_java_method(self):
        source = """public class Notifier {
    public Notifier(Foo foo) {
        return;
    }

    @Override
    public void triggerNotifications(List<Long> ids) throws IOException {
        for (Long id : ids) { notify(id); }
        triggerNotifications(ids.subList(1, 2));
    }
}
"""
        lines = cut(source, "triggerNotifications", "Notifier.java")
        self.assertEqual(lines[0], "    public void triggerNotifications(List<Long> ids) throws IOException {")
        self.assertEqual(lines[-1], "    }")

    def test_a_python_def_with_its_signature_on_lines(self):
        source = '''def helper():
    return mark_done(1)

def mark_done(
    note,
    when=None,
):
    d = {"a": 1}
    return note

def other():
    pass
'''
        self.assertEqual(cut(source, "mark_done", "src/notes.py"),
                         ["def mark_done(", "    note,", "    when=None,", "):", '    d = {"a": 1}', "    return note"])

    def test_a_name_only_a_string_holds(self):
        source = 'const val QUERY = "SELECT dueDate FROM tasks"\n'
        self.assertEqual(cut(source, "dueDate", "TaskDao.kt"), [source.rstrip("\n")])
        self.assertIsNone(excerpt(source, "absent", "TaskDao.kt"))


class DottedNames(unittest.TestCase):
    """`Class.member`, as wger 2.0's step 1 cites its Django code (`wger/manager/models.py#Schedule.save`): the whole
    dotted name never appears in the file, so before this every such basis went unjudged."""

    MODELS = '''class Day(models.Model):
    def save(self, *args, **kwargs):
        return "the day's save"


class Schedule(models.Model):
    GENDER = (
        ("1", "male"),
    )
    user = models.ForeignKey(User, on_delete=models.CASCADE)

    def save(self, *args, **kwargs):
        if self.is_active:
            Schedule.objects.filter(user=self.user).update(is_active=False)
        super().save(*args, **kwargs)

    class Meta:
        ordering = ["-start_date"]
'''

    def test_a_method_inside_its_class_not_another_class_s(self):
        self.assertEqual(cut(self.MODELS, "Schedule.save", "wger/manager/models.py"),
                         ["    def save(self, *args, **kwargs):", "        if self.is_active:",
                          "            Schedule.objects.filter(user=self.user).update(is_active=False)",
                          "        super().save(*args, **kwargs)"])

    def test_a_class_attribute_and_a_field(self):
        self.assertEqual(cut(self.MODELS, "Schedule.GENDER", "wger/manager/models.py"),
                         ["    GENDER = (", '        ("1", "male"),', "    )"])
        self.assertEqual(cut(self.MODELS, "Schedule.user", "wger/manager/models.py"),
                         ["    user = models.ForeignKey(User, on_delete=models.CASCADE)"])

    def test_a_nested_class(self):
        self.assertEqual(cut(self.MODELS, "Schedule.Meta", "wger/manager/models.py"),
                         ["    class Meta:", '        ordering = ["-start_date"]'])

    def test_a_member_the_class_does_not_have(self):
        self.assertIsNone(excerpt(self.MODELS, "Day.user", "wger/manager/models.py"))

    def test_a_typescript_method_with_a_return_type(self):
        source = """export class AlbumController {
  constructor(private service: AlbumService) {}

  @Get()
  getAllAlbums(@Auth() auth: AuthDto): Promise<AlbumResponseDto[]> {
    return this.service.getAll(auth);
  }
}
"""
        self.assertEqual(cut(source, "AlbumController.getAllAlbums", "album.controller.ts"),
                         ["  getAllAlbums(@Auth() auth: AuthDto): Promise<AlbumResponseDto[]> {",
                          "    return this.service.getAll(auth);", "  }"])


    def test_a_bare_typescript_method_with_a_return_type_after_an_earlier_call(self):
        # Immich 1.105.1 cites library.service.ts#update: the reader was shown init(), where this.repository.update
        # is first called, and 49 of 134 sentences were judged cannot-tell (2026-11-27)
        source = """export class LibraryService {
  constructor(private repository: ILibraryRepository) {}

  async init() {
    await this.repository.update({ id: 'x' });
    update(x);
  }

  async update(auth: AuthDto, id: string, dto: UpdateLibraryDto): Promise<LibraryResponseDto> {
    return mapLibrary(await this.repository.update({ id, ...dto }));
  }
}
"""
        self.assertEqual(cut(source, "update", "library.service.ts")[0],
                         "  async update(auth: AuthDto, id: string, dto: UpdateLibraryDto): Promise<LibraryResponseDto> {")


    def test_a_slash_star_inside_a_typescript_string_opens_no_comment(self):
        # Immich 1.105.1's library.service.ts: picomatch(`**/*{…}`) read as a block comment that never closed, so
        # every method after it (create, update, delete) was invisible to the basis check (2026-11-27)
        source = """export class LibraryService {
  watch(library: LibraryEntity) {
    const matcher = picomatch(`**/*{${extensions.join(',')}}`, {
      nocase: true,
    });
    const glob = '**/*.xmp';
  }

  async delete(id: string) {
    await this.repository.softDelete(id);
  }
}
"""
        self.assertEqual(cut(source, "delete", "library.service.ts"),
                         ["  async delete(id: string) {", "    await this.repository.softDelete(id);", "  }"])


class SqlCases(unittest.TestCase):
    SOURCE = """BEGIN;

CREATE TABLE "user" (
  id             SERIAL,
  musicbrainz_id VARCHAR NOT NULL
);
ALTER TABLE "user" ADD CONSTRAINT user_musicbrainz_id_key UNIQUE (musicbrainz_id);

CREATE TABLE listen (
  user_id INTEGER NOT NULL -- FK to user.name
);
"""

    def test_a_quoted_identifier_is_found_where_it_is_created(self):
        # ListenBrainz v-2017-07-27 cites admin/sql/create_tables.sql#"user": the quotes are part of the name
        self.assertEqual(cut(self.SOURCE, '"user"', "admin/sql/create_tables.sql"),
                         ['CREATE TABLE "user" (', "  id             SERIAL,", "  musicbrainz_id VARCHAR NOT NULL",
                          ");"])

    def test_a_plain_name_still_needs_its_word_boundaries(self):
        self.assertEqual(cut(self.SOURCE, "listen", "admin/sql/create_tables.sql")[0], "CREATE TABLE listen (")


if __name__ == "__main__":
    unittest.main()
