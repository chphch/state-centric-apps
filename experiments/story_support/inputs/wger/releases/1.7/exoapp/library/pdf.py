"""PDF exports of wger 1.7, simplified to text lines.

Basis: wger/manager/views/pdf.py (workout_log, workout_view), wger/manager/helpers.py#render_workout_day,
wger/manager/views/schedule.py#export_pdf, wger/nutrition/views/plan.py#export_pdf,
wger/utils/pdf.py#render_footer. The app draws ReportLab tables (A4, OpenSans, header colour
#738a5f, exercise images when asked); with the standard library only these functions lay out
the same content as plain text lines on A4 pages (Helvetica), which is the documented difference.
"""

import datetime

A4 = (595.27, 841.89)


def _pdf_escape(s):
    return s.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')


def _simple_pdf(lines, title):
    """Minimal multi-page PDF with one text line per entry."""
    per_page = 60
    pages = [lines[i:i + per_page] for i in range(0, max(len(lines), 1), per_page)] or [[]]
    objects = []
    objects.append('<< /Type /Catalog /Pages 2 0 R >>')
    kids = ' '.join('%d 0 R' % (4 + 2 * i) for i in range(len(pages)))
    objects.append('<< /Type /Pages /Kids [%s] /Count %d >>' % (kids, len(pages)))
    objects.append('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>')
    for i, page in enumerate(pages):
        content = ['BT', '/F1 9 Tf', '40 800 Td', '12 TL']
        for line in page:
            content.append('(%s) Tj T*' % _pdf_escape(line))
        content.append('ET')
        stream = '\n'.join(content)
        objects.append('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] '
                       '/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>'
                       % (A4[0], A4[1], 5 + 2 * i))
        objects.append('<< /Length %d >>\nstream\n%s\nendstream'
                       % (len(stream.encode('cp1252', 'replace')), stream))
    out = '%PDF-1.4\n'
    offsets = []
    for n, obj in enumerate(objects, start=1):
        offsets.append(len(out.encode('cp1252', 'replace')))
        out += '%d 0 obj\n%s\nendobj\n' % (n, obj)
    xref = len(out.encode('cp1252', 'replace'))
    out += 'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1)
    for off in offsets:
        out += '%010d 00000 n \n' % off
    out += ('trailer\n<< /Size %d /Root 1 0 R /Info << /Title (%s) /Author (wger Workout Manager) >> >>\n'
            'startxref\n%d\n%%%%EOF\n' % (len(objects) + 1, _pdf_escape(title), xref))
    return out.encode('cp1252', 'replace')


def _footer(url, today):
    # wger/utils/pdf.py#render_footer: creation date, link and app name/version
    return ['', 'Created on the %s - %s - wger Workout Manager 1.7' % (today.strftime('%d.%m.%Y'), url)]


def _day_lines(day, weeks, comments, only_table):
    lines = ['%s: %s' % (day['days_text'], day['description'])]
    if not only_table:
        lines.append('Nr. | Exercise | Reps | ' + ' | '.join(['Weight'] * weeks))
    for nr, s in enumerate(day['sets'], start=1):
        for ex in s['exercises']:
            lines.append('%d | %s | %s' % (nr, ex['name'], ex['setting_text']))
            if comments:
                for c in ex.get('comments', []):
                    lines.append('      - %s' % c)
    return lines


def workout_pdf(title, days, footer_url, weeks=7, comments=False, only_table=False, today=None):
    """PDF of a workout: with `only_table` False a log sheet with `weeks` empty weight columns
    (file Workout-<id>-log.pdf), with True the plain table (file Workout-<id>-table.pdf).

    Basis: wger/manager/views/pdf.py#workout_log, #workout_view; wger/manager/helpers.py#render_workout_day.
    title: the workout's name; days: canonical days, each {'days_text', 'description',
    'sets': [{'exercises': [{'name', 'setting_text', 'comments'}]}]}; comments: print exercise
    comments; footer_url: absolute link to the workout.
    Returns PDF bytes.
    Called by the app (owner, or anyone with a valid share token).
    """
    today = today or datetime.date.today()
    lines = [title, '']
    for day in days:
        lines += _day_lines(day, 0 if only_table else weeks, comments, only_table) + ['']
    return _simple_pdf(lines + _footer(footer_url, today), 'Workout')


def schedule_pdf(name, steps, footer_url, today=None):
    """PDF of a schedule: per step '<duration> Weeks' and the days of its workout as log sheets
    with 7 weight columns (file Schedule-<id>-log.pdf).

    Basis: wger/manager/views/schedule.py#export_pdf.
    steps: list of (duration, days) with days as in workout_pdf.
    Returns PDF bytes.
    Called by the app.
    """
    today = today or datetime.date.today()
    lines = [name, '']
    for duration, days in steps:
        lines.append('%s Weeks' % duration)
        for day in days:
            lines += _day_lines(day, 7, False, False) + ['']
    return _simple_pdf(lines + _footer(footer_url, today), 'Workout')


def nutrition_plan_pdf(description, meals, values, footer_url, today=None):
    """PDF of a nutrition plan (file nutritional-plan.pdf).

    Basis: wger/nutrition/views/plan.py#export_pdf: the description as title when set; per meal
    'Nr. <n>' or 'Nr. <n> - HH:MM', and per item '<amount>g' or '<amount> <unit name>' and the
    ingredient name; an empty plan prints a note; then the nutritional data table (energy,
    protein, carbohydrates, sugar, fat, saturated fat, fibres, sodium with total, percent of
    energy and g per body kg), then the footer.
    meals: list of {'time' (time or None), 'items': [(amount, unit_name or None, ingredient_name)]}.
    values: the dict of nutrition.plan_values.
    Returns PDF bytes.
    Called by the app.
    """
    today = today or datetime.date.today()
    lines = []
    if description:
        lines += [description, '']
    body = []
    for n, meal in enumerate(meals, start=1):
        body.append('Nr. %d' % n if not meal['time'] else 'Nr. %d - %s' % (n, meal['time'].strftime('%H:%M')))
        for amount, unit_name, ingredient in meal['items']:
            body.append('  %s%s  %s' % (amount, 'g' if not unit_name else ' ' + unit_name, ingredient))
    lines += body or ['This is an empty plan, what did you expect on the PDF?']
    t, p, k = values['total'], values['percent'], values['per_kg']
    lines += ['', 'Nutritional data', 'Macronutrients | Total | Percent of energy | g per body kg',
              'Energy | %s' % t['energy'],
              'Protein | %s | %s | %s' % (t['protein'], p['protein'], k['protein']),
              'Carbohydrates | %s | %s | %s' % (t['carbohydrates'], p['carbohydrates'], k['carbohydrates']),
              'Sugar content in carbohydrates | %s' % t['carbohydrates_sugar'],
              'Fat | %s | %s | %s' % (t['fat'], p['fat'], k['fat']),
              'Saturated fat content in fats | %s' % t['fat_saturated'],
              'Fibres | %s' % t['fibres'],
              'Sodium | %s' % t['sodium']]
    return _simple_pdf(lines + _footer(footer_url, today), 'Nutrition plan')
