"""Files wger 1.0 sends to the browser: the workout PDF, the nutrition plan PDF
and the weight CSV.

The release builds the PDFs with reportlab tables; this module gives the same
table content (rows, title, footer, metadata, file names) and a plain one-column
text PDF writer, so that a download carries the same information.  Labels are
English, or German when the interface language is 'de' (the release's German
catalogues and Django's for weekday names).

Standard library only.
"""

import csv
import io

VERSION = "1.0"  # workout_manager/__init__.py#get_version for VERSION (1, 0, 0, 'final', 0)
NR_OF_WEEKS = 7  # manager/views.py#pdf_workout: columns for the weight log

_LABELS = {
    "en": {
        "Date": "Date", "Nr.": "Nr.", "Exercise": "Exercise", "Reps": "Reps",
        "Weight": "Weight", "Workout": "Workout", "Workout Manager": "Workout Manager",
        "Workout for %s": "Workout for %s", "Nutritional plan %s": "Nutritional plan %s",
        "Created on the %s": "Created on the %s", "nutritional-plan": "nutritional-plan",
        "weightdata": "weightdata",
        "Monday": "Monday", "Tuesday": "Tuesday", "Wednesday": "Wednesday",
        "Thursday": "Thursday", "Friday": "Friday", "Saturday": "Saturday", "Sunday": "Sunday",
    },
    "de": {
        "Date": "Datum", "Nr.": "Nr.", "Exercise": "Übung", "Reps": "Wdh.",
        "Weight": "Gewicht", "Workout": "Trainingsplan",
        "Workout Manager": "Trainingsplan Manager",
        "Workout for %s": "Trainingsplan für %s",
        "Nutritional plan %s": "Ernährungplan für %s",
        "Created on the %s": "Erstellt am %s", "nutritional-plan": "Ernaehrungplan",
        "weightdata": "Gewichtsdaten",
        "Monday": "Montag", "Tuesday": "Dienstag", "Wednesday": "Mittwoch",
        "Thursday": "Donnerstag", "Friday": "Freitag", "Saturday": "Samstag", "Sunday": "Sonntag",
    },
}


def label(text, lang="en"):
    """Return `text` in the interface language `lang` ('de' German, else English).

    Basis: `manager/locale/de/LC_MESSAGES/django.po`,
    `nutrition/locale/de/LC_MESSAGES/django.po`, `weight/locale/de/LC_MESSAGES/django.po`
    (weekday names from Django's own German catalogue).
    """
    table = _LABELS["de"] if (lang or "").split("-")[0] == "de" else _LABELS["en"]
    return table.get(text, text)


def _reps(reps):
    return "∞" if reps == 99 else str(reps)


def workout_pdf_rows(days, nr_of_weeks=NR_OF_WEEKS, lang="en"):
    """Return the rows of the workout PDF table.

    days: the workout's days in display order, each a dict
      {'weekdays': [day_of_week English names], 'description': str,
       'sets': [{'sets': int, 'exercises': [{'name': str, 'reps': [int, ...]}]}]}
      with sets in display order, exercises in name order and reps of that
      exercise's settings in that set in (order, id) order.
    nr_of_weeks: empty weight-log columns, 7 in the release.  lang: interface language.
    Returns a list of rows (lists of cells).  Per day: a heading
    '<weekdays joined by ", ">: <description>'; a row 'Date ' + empties; a row
    'Nr.', 'Exercise', 'Reps', then 'Weight' per week; then one row per
    exercise of each set: set number (1, 2, … per day, shared by the exercises
    of a set), exercise name, and '' (no settings), '<sets> × <reps>' (one
    setting) or the reps joined by ', ' (several; 99 as ∞), then empties.

    Basis: `manager/views.py#pdf_workout`.  Called by the app (workout PDF download).
    """
    rows = []
    for day in days:
        weekdays = ", ".join(label(w, lang) for w in day.get("weekdays", []))
        rows.append(["%s: %s" % (weekdays, day.get("description", ""))])
        rows.append([label("Date", lang) + " ", "", ""] + [""] * nr_of_weeks)
        rows.append([label("Nr.", lang), label("Exercise", lang), label("Reps", lang)]
                    + [label("Weight", lang)] * nr_of_weeks)
        set_count = 1
        for set_row in day.get("sets", []):
            for exercise in set_row.get("exercises", []):
                reps = [_reps(r) for r in exercise.get("reps", [])]
                if not reps:
                    out = ""
                elif len(reps) == 1:
                    out = "%s × %s" % (set_row["sets"], reps[0])
                else:
                    out = ", ".join(reps)
                rows.append([set_count, exercise["name"], out] + [""] * nr_of_weeks)
            set_count += 1
    return rows


def nutrition_pdf_rows(meals):
    """Return the rows of the nutrition plan PDF table.

    meals: the plan's meals in display order, each
      {'time': 'HH:MM:SS' or None, 'items': [(amount_gramm, ingredient name), ...]}.
    Returns per meal a heading '<n>' or '<n> - HH:MM:SS' (n = 1, 2, …) and one
    row ['<amount>g', name] per item.

    Basis: `nutrition/views.py#export_pdf`.  Called by the app (plan PDF download).
    """
    rows = []
    for number, meal in enumerate(meals, start=1):
        if meal.get("time"):
            rows.append(["%s - %s" % (number, meal["time"])])
        else:
            rows.append(["%s" % number])
        for amount, name in meal.get("items", []):
            rows.append(["%sg" % amount, name])
    return rows


def pdf_footer(creation_date, lang="en"):
    """Return the footer line of both PDFs.

    creation_date: the workout's or plan's creation_date, 'YYYY-MM-DD'.
    Returns 'Created on the DD.MM.YYYY - Workout Manager v1.0' (the release
    makes the date bold; 'Workout Manager' here is not translated).

    Basis: `manager/views.py#pdf_workout`; `nutrition/views.py#export_pdf`.
    Called by the app.
    """
    year, month, day = creation_date.split("-")
    date_text = label("Created on the %s", lang) % ("%s.%s.%s" % (day, month, year))
    return "%s - %s v%s" % (date_text, "Workout Manager", VERSION)


def pdf_metadata(kind, username, lang="en"):
    """Return the PDF's (title, author, subject).

    kind: 'workout' or 'nutrition'.  username: auth_user.username of the owner.
    Both PDFs are titled 'Workout' and authored 'Workout Manager'; the subject
    is 'Workout for <username>' or 'Nutritional plan <username>'.

    Basis: `manager/views.py#pdf_workout`; `nutrition/views.py#export_pdf`.  Called by the app.
    """
    subject = "Workout for %s" if kind == "workout" else "Nutritional plan %s"
    return (label("Workout", lang), label("Workout Manager", lang), label(subject, lang) % username)


def pdf_filename(kind, lang="en"):
    """Return the download file name: '<Workout>.pdf' or '<nutritional-plan>.pdf', translated.

    Basis: `manager/views.py#pdf_workout`; `nutrition/views.py#export_pdf`
    (Content-Disposition).  Called by the app.
    """
    return "%s.pdf" % label("Workout" if kind == "workout" else "nutritional-plan", lang)


def _pdf_text(text):
    data = str(text).encode("cp1252", errors="replace")
    return data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def render_pdf(title, rows, footer, metadata=None):
    """Return the bytes of a plain A4 PDF holding the title, the table rows and the footer.

    title: the workout comment or plan description ('' for none; then no title
      line, as in the release).  rows: from workout_pdf_rows or
      nutrition_pdf_rows; cells are joined by ' | '.  footer: from pdf_footer.
    metadata: (title, author, subject) from pdf_metadata, or None.
    Text is Helvetica 8 pt in Windows-1252; characters outside it (the ∞ sign)
    become '?'.  Layout (column widths, shading, spans) is the release's
    presentation and is not reproduced.

    Basis: the reportlab document of `manager/views.py#pdf_workout` and
    `nutrition/views.py#export_pdf` (A4 portrait, title paragraph, table,
    blank line, footer).  Called by the app.
    """
    lines = []
    if title:
        lines += [str(title), ""]
    lines += [" | ".join(str(c) for c in row) for row in rows]
    lines += ["", footer]

    width, height, margin, leading = 595, 842, 28, 11
    per_page = max(1, int((height - 2 * margin) // leading))
    pages = [lines[i:i + per_page] for i in range(0, len(lines), per_page)] or [[]]

    objects = []  # object bodies, 1-based numbering
    def add(body):
        objects.append(body)
        return len(objects)

    catalog = add(None)
    pages_obj = add(None)
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    info = None
    if metadata:
        t, a, s = metadata
        info = add(b"<< /Title (" + _pdf_text(t) + b") /Author (" + _pdf_text(a)
                   + b") /Subject (" + _pdf_text(s) + b") >>")
    page_ids = []
    for page_lines in pages:
        stream = [b"BT /F1 8 Tf %d TL %d %d Td" % (leading, margin, height - margin)]
        for line in page_lines:
            stream.append(b"(" + _pdf_text(line) + b") Tj T*")
        stream.append(b"ET")
        content = b"\n".join(stream)
        content_id = add(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        page_ids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] "
                            b"/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>"
                            % (pages_obj, width, height, font, content_id)))
    objects[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % pages_obj
    objects[pages_obj - 1] = (b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % p for p in page_ids)
                              + b"] /Count %d >>" % len(page_ids))

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    trailer = b"trailer\n<< /Size %d /Root %d 0 R" % (len(objects) + 1, catalog)
    if info:
        trailer += b" /Info %d 0 R" % info
    out.write(trailer + b" >>\nstartxref\n%d\n%%%%EOF\n" % xref)
    return out.getvalue()


def weight_csv(entries, lang="en"):
    """Return the text of the weight CSV export.

    entries: the user's weight_weightentry rows as (weight, creation_date)
      with weight a real (kg) and creation_date 'YYYY-MM-DD', oldest first.
    Returns CSV text (comma-separated, CRLF line ends): a header row
    'Weight','Date' (translated), then one row per entry: the weight as Python
    writes a float (e.g. 80.5) and the date.

    Basis: `weight/views.py#export_csv` (csv.writer, default dialect).
    Called by the app (CSV download).
    """
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([label("Weight", lang), label("Date", lang)])
    for weight, creation_date in entries:
        writer.writerow([repr(float(weight)), creation_date])
    return out.getvalue()


def weight_csv_filename(username, lang="en"):
    """Return the CSV download name '<weightdata>-<username>.csv' (translated).

    Basis: `weight/views.py#export_csv`.  Called by the app.
    """
    return "%s-%s.csv" % (label("weightdata", lang), username)
