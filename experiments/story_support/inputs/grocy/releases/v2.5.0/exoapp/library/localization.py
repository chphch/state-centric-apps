"""Translations of Grocy v2.5.0 (gettext .po files in localization/<culture>/)."""

import re

PO_FILES = ("chore_period_types.po", "chore_assignment_types.po", "component_translations.po", "demo_data.po",
            "stock_transaction_types.po", "strings.po", "userfield_types.po")


def _unquote(s):
    s = s.strip()
    if s.startswith('"') and s.endswith('"'):
        s = s[1:-1]
    return s.replace('\\n', '\n').replace('\\"', '"').replace('\\\\', '\\')


def load_po(text):
    """Parse a .po file's text into {msgid: msgstr} (singular entries; empty translations are left out).

    Basis: services/LocalizationService.php#LoadLocalizations (Gettext\\Translations::fromPoFile).
    """
    catalog = {}
    msgid = msgstr = None
    field = None
    for raw in text.splitlines() + [""]:
        line = raw.strip()
        if line.startswith("msgid "):
            if msgid is not None and msgstr:
                catalog[msgid] = msgstr
            msgid, msgstr, field = _unquote(line[6:]), None, "id"
        elif line.startswith("msgstr "):
            msgstr, field = _unquote(line[7:]), "str"
        elif line.startswith('"') and field:
            if field == "id":
                msgid += _unquote(line)
            elif field == "str" and msgstr is not None:
                msgstr += _unquote(line)
        elif line == "" or line.startswith("#"):
            field = None if line == "" else field
    if msgid is not None and msgstr:
        catalog[msgid] = msgstr
    return catalog


def php_sprintf(fmt, *args):
    """PHP sprintf/vsprintf for the conversions Grocy's texts use: %s, %d, %1$s style, %%."""
    out = []
    i = 0
    auto = 0
    pattern = re.compile(r"%(?:(\d+)\$)?([sd%])")
    for m in pattern.finditer(fmt):
        out.append(fmt[i:m.start()])
        if m.group(2) == "%":
            out.append("%")
        else:
            if m.group(1):
                idx = int(m.group(1)) - 1
            else:
                idx = auto
                auto += 1
            val = args[idx] if idx < len(args) else ""
            if m.group(2) == "d":
                try:
                    val = str(int(float(val)))
                except (TypeError, ValueError):
                    val = "0"
            out.append("" if val is None else str(val))
        i = m.end()
    out.append(fmt[i:])
    return "".join(out)


def translate(text, catalog, *args):
    """LocalizationService::__t: the culture's translation of `text` (the text itself when untranslated), filled with args.

    Used for stored text: the note "Added for recipe %s", the recipe name "New recipe", and the
    first-install names "Piece"/"Pieces", "Pack"/"Packs", "Fridge" and "Shopping list".
    Basis: services/LocalizationService.php#__t; services/RecipesService.php; controllers/RecipesController.php#RecipeEditForm;
    migrations/0031.php; migrations/0063.php.
    """
    translated = catalog.get(text) or text
    if not args:
        return translated
    return php_sprintf(translated, *args)
