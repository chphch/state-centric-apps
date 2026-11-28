"""Text computations of Joplin v2.8.6: note titles, links, search normalisation,
reserved titles, tag titles and attachment links.

Standard library only. Values are in their stored form (text). JavaScript
string semantics (UTF-16 lengths, ``String.prototype.trim``) are reproduced
where the app relies on them.
"""

import re
import unicodedata

# ---------------------------------------------------------------------------
# JavaScript string helpers
# ---------------------------------------------------------------------------

# Characters removed by String.prototype.trim (ECMAScript WhiteSpace + LineTerminator).
_JS_WHITESPACE = (
    '\u0009\u000A\u000B\u000C\u000D       '
    '           　﻿'
)

# Characters JavaScript's "." does not match.
_JS_NOT_DOT = '\n\r  '


def js_trim(text: str) -> str:
    """Return ``text`` trimmed like JavaScript ``String.prototype.trim``.

    Basis: used wherever the app calls ``.trim()`` (packages/lib/markdownUtils.ts#titleFromBody,
    packages/lib/models/Tag.ts#save).
    """
    return text.strip(_JS_WHITESPACE)


def _utf16_units(text: str) -> list:
    """Split ``text`` into a list of strings, one per UTF-16 code unit position.

    A character outside the BMP takes two positions: the character itself, then ''.
    """
    out = []
    for ch in text:
        out.append(ch)
        if ord(ch) > 0xFFFF:
            out.append('')
    return out


def js_substring(text: str, start: int, end: int = None) -> str:
    """Return ``text.substring(start, end)`` with JavaScript (UTF-16 code unit) indexes.

    A surrogate pair cut in half keeps no half character (Python strings cannot
    hold lone surrogates); the cut character is dropped.
    """
    units = _utf16_units(text)
    n = len(units)
    if end is None:
        end = n
    start = max(0, min(start, n))
    end = max(0, min(end, n))
    if start > end:
        start, end = end, start
    piece = units[start:end]
    # Drop a trailing high half (character whose second unit is outside the slice).
    if piece and end < n and units[end] == '' and piece[-1] != '':
        piece = piece[:-1]
    return ''.join(piece)


def js_length(text: str) -> int:
    """Return JavaScript ``text.length`` (UTF-16 code units)."""
    return len(_utf16_units(text))


# ---------------------------------------------------------------------------
# Note titles
# ---------------------------------------------------------------------------

_MD_LINK_RE = re.compile(r'!?\[([^\]]+?)\]\([^' + _JS_NOT_DOT + r']+?\)')
_EMPTY_MD_LINK_RE = re.compile(r'!?\[\]\(([^' + _JS_NOT_DOT + r']+?)\)')
_TITLE_FILTER_RE = re.compile(r'^[# \n\t*`-]*')


def title_from_body(body: str) -> str:
    """Return the title the app derives from a note body.

    The body is trimmed, its first line taken and trimmed, leading ``#``,
    spaces, tabs, ``*``, backticks and ``-`` removed, Markdown links
    ``[text](url)`` / ``![text](url)`` replaced by their text, empty links
    ``[](url)`` by their URL, and the result cut to 80 UTF-16 units.
    Returns '' for an empty body.

    Basis: packages/lib/markdownUtils.ts#titleFromBody, called by
    packages/lib/models/Note.ts#defaultTitle from the desktop editor
    (packages/app-desktop/gui/NoteEditor/NoteEditor.tsx#onFieldChange) and the
    mobile save (packages/lib/components/shared/note-screen-shared.js#saveNoteButton_press).
    """
    if not body:
        return ''
    lines = js_trim(body).split('\n')
    title = js_trim(lines[0])
    title = _TITLE_FILTER_RE.sub('', title, count=1)
    title = _MD_LINK_RE.sub(r'\1', title)
    title = _EMPTY_MD_LINK_RE.sub(r'\1', title)
    return js_substring(title, 0, 80)


# ---------------------------------------------------------------------------
# Links to items inside a note body
# ---------------------------------------------------------------------------

_MARKDOWN_LINK_RE = re.compile(r'\]\(([^' + _JS_NOT_DOT + r']*?)\)')
_RESOURCE_URL_RE = re.compile(
    r'^(joplin://|:/)([0-9a-zA-Z]{32})(|#[^\s]*)(|\s"[^' + _JS_NOT_DOT + r']*?")$'
)
_HTML_LINK_RES = [
    re.compile(r'<img[\s\S]*?src=["\x27]:/([a-zA-Z0-9]{32})["\x27][\s\S]*?>', re.IGNORECASE),
    re.compile(r'<a[\s\S]*?href=["\x27]:/([a-zA-Z0-9]{32})["\x27][\s\S]*?>', re.IGNORECASE),
]


def linked_item_ids(body: str) -> list:
    """Return the ids of the items a note body links to, unique, in order of first appearance.

    Markdown links ``](<url>)`` whose URL is ``:/<32 alnum>`` or
    ``joplin://<32 alnum>`` (optionally followed by ``#anchor`` and/or a
    ``"title"``) count first, then ``<img src=":/id">`` and ``<a href=":/id">``.
    A body of 32 UTF-16 units or fewer has no links.

    Basis: packages/lib/models/Note.ts#linkedItemIds and
    packages/lib/urlUtils.js#extractResourceUrls, #parseResourceUrl;
    packages/lib/ArrayUtils.js#unique.
    """
    if not body or js_length(body) <= 32:
        return []
    ids = []
    for m in _MARKDOWN_LINK_RE.finditer(body):
        url_match = _RESOURCE_URL_RE.match(m.group(1))
        if url_match:
            ids.append(url_match.group(2))
    for regex in _HTML_LINK_RES:
        for m in regex.finditer(body):
            ids.append(m.group(1))
    out = []
    for item_id in ids:
        if item_id not in out:
            out.append(item_id)
    return out


def linked_resource_ids(body: str, resource_ids: set) -> list:
    """Return the linked ids of ``body`` that are attachments (present in ``resource_ids``).

    Basis: packages/lib/models/Note.ts#linkedResourceIds, which loads the linked
    items and keeps those of type resource (4); ``resource_ids`` is the set of
    ids in joplin.resources.
    """
    return [i for i in linked_item_ids(body) if i in resource_ids]


# ---------------------------------------------------------------------------
# Search normalisation
# ---------------------------------------------------------------------------

# Copied from packages/lib/string-utils.js#defaultDiacriticsRemovalMap (same order).
_DIACRITICS_MAP = [
    ('A', 'AⒶＡÀÁÂẦẤẪẨÃĀĂẰẮẴẲȦǠÄǞẢÅǺǍȀȂẠẬẶḀĄȺⱯ'),
    ('AA', 'Ꜳ'),
    ('AE', 'ÆǼǢ'),
    ('AO', 'Ꜵ'),
    ('AU', 'Ꜷ'),
    ('AV', 'ꜸꜺ'),
    ('AY', 'Ꜽ'),
    ('B', 'BⒷＢḂḄḆɃƂƁ'),
    ('C', 'CⒸＣĆĈĊČÇḈƇȻꜾ'),
    ('D', 'DⒹＤḊĎḌḐḒḎĐƋƊƉꝹ'),
    ('DZ', 'ǱǄ'),
    ('Dz', 'ǲǅ'),
    ('E', 'EⒺＥÈÉÊỀẾỄỂẼĒḔḖĔĖËẺĚȄȆẸỆȨḜĘḘḚƐƎ'),
    ('F', 'FⒻＦḞƑꝻ'),
    ('G', 'GⒼＧǴĜḠĞĠǦĢǤƓꞠꝽꝾ'),
    ('H', 'HⒽＨĤḢḦȞḤḨḪĦⱧⱵꞍ'),
    ('I', 'IⒾＩÌÍÎĨĪĬİÏḮỈǏȈȊỊĮḬƗ'),
    ('J', 'JⒿＪĴɈ'),
    ('K', 'KⓀＫḰǨḲĶḴƘⱩꝀꝂꝄꞢ'),
    ('L', 'LⓁＬĿĹĽḶḸĻḼḺŁȽⱢⱠꝈꝆꞀ'),
    ('LJ', 'Ǉ'),
    ('Lj', 'ǈ'),
    ('M', 'MⓂＭḾṀṂⱮƜ'),
    ('N', 'NⓃＮǸŃÑṄŇṆŅṊṈȠƝꞐꞤ'),
    ('NJ', 'Ǌ'),
    ('Nj', 'ǋ'),
    ('O', 'OⓄＯÒÓÔỒỐỖỔÕṌȬṎŌṐṒŎȮȰÖȪỎŐǑȌȎƠỜỚỠỞỢỌỘǪǬØǾƆƟꝊꝌ'),
    ('OI', 'Ƣ'),
    ('OO', 'Ꝏ'),
    ('OU', 'Ȣ'),
    ('P', 'PⓅＰṔṖƤⱣꝐꝒꝔ'),
    ('Q', 'QⓆＱꝖꝘɊ'),
    ('R', 'RⓇＲŔṘŘȐȒṚṜŖṞɌⱤꝚꞦꞂ'),
    ('S', 'SⓈＳẞŚṤŜṠŠṦṢṨȘŞⱾꞨꞄ'),
    ('T', 'TⓉＴṪŤṬȚŢṰṮŦƬƮȾꞆ'),
    ('TZ', 'Ꜩ'),
    ('U', 'UⓊＵÙÚÛŨṸŪṺŬÜǛǗǕǙỦŮŰǓȔȖƯỪỨỮỬỰỤṲŲṶṴɄ'),
    ('V', 'VⓋＶṼṾƲꝞɅ'),
    ('VY', 'Ꝡ'),
    ('W', 'WⓌＷẀẂŴẆẄẈⱲ'),
    ('X', 'XⓍＸẊẌ'),
    ('Y', 'YⓎＹỲÝŶỸȲẎŸỶỴƳɎỾ'),
    ('Z', 'ZⓏＺŹẐŻŽẒẔƵȤⱿⱫꝢ'),
    ('a', 'aⓐａẚàáâầấẫẩãāăằắẵẳȧǡäǟảåǻǎȁȃạậặḁąⱥɐ'),
    ('aa', 'ꜳ'),
    ('ae', 'æǽǣ'),
    ('ao', 'ꜵ'),
    ('au', 'ꜷ'),
    ('av', 'ꜹꜻ'),
    ('ay', 'ꜽ'),
    ('b', 'bⓑｂḃḅḇƀƃɓ'),
    ('c', 'cⓒｃćĉċčçḉƈȼꜿↄ'),
    ('d', 'dⓓｄḋďḍḑḓḏđƌɖɗꝺ'),
    ('dz', 'ǳǆ'),
    ('e', 'eⓔｅèéêềếễểẽēḕḗĕėëẻěȅȇẹệȩḝęḙḛɇɛǝ'),
    ('f', 'fⓕｆḟƒꝼ'),
    ('g', 'gⓖｇǵĝḡğġǧģǥɠꞡᵹꝿ'),
    ('h', 'hⓗｈĥḣḧȟḥḩḫẖħⱨⱶɥ'),
    ('hv', 'ƕ'),
    ('i', 'iⓘｉìíîĩīĭïḯỉǐȉȋịįḭɨı'),
    ('j', 'jⓙｊĵǰɉ'),
    ('k', 'kⓚｋḱǩḳķḵƙⱪꝁꝃꝅꞣ'),
    ('l', 'lⓛｌŀĺľḷḹļḽḻſłƚɫⱡꝉꞁꝇ'),
    ('lj', 'ǉ'),
    ('m', 'mⓜｍḿṁṃɱɯ'),
    ('n', 'nⓝｎǹńñṅňṇņṋṉƞɲŉꞑꞥ'),
    ('nj', 'ǌ'),
    ('o', 'oⓞｏòóôồốỗổõṍȭṏōṑṓŏȯȱöȫỏőǒȍȏơờớỡởợọộǫǭøǿɔꝋꝍɵ'),
    ('oi', 'ƣ'),
    ('ou', 'ȣ'),
    ('oo', 'ꝏ'),
    ('p', 'pⓟｐṕṗƥᵽꝑꝓꝕ'),
    ('q', 'qⓠｑɋꝗꝙ'),
    ('r', 'rⓡｒŕṙřȑȓṛṝŗṟɍɽꝛꞧꞃ'),
    ('s', 'sⓢｓßśṥŝṡšṧṣṩșşȿꞩꞅẛ'),
    ('t', 'tⓣｔṫẗťṭțţṱṯŧƭʈⱦꞇ'),
    ('tz', 'ꜩ'),
    ('u', 'uⓤｕùúûũṹūṻŭüǜǘǖǚủůűǔȕȗưừứữửựụṳųṷṵʉ'),
    ('v', 'vⓥｖṽṿʋꝟʌ'),
    ('vy', 'ꝡ'),
    ('w', 'wⓦｗẁẃŵẇẅẘẉⱳ'),
    ('x', 'xⓧｘẋẍ'),
    ('y', 'yⓨｙỳýŷỹȳẏÿỷẙỵƴɏỿ'),
    ('z', 'zⓩｚźẑżžẓẕƶȥɀⱬꝣ'),
]

_DIACRITICS_TABLE = {}
for _base, _letters in _DIACRITICS_MAP:
    for _ch in _letters:
        # The JS code applies the replacements in list order; each letter is in
        # exactly one class, so a single translation table gives the same result.
        _DIACRITICS_TABLE.setdefault(ord(_ch), _base)


def remove_diacritics(text: str) -> str:
    """Replace accented and decorated Latin letters by their base letters.

    Basis: packages/lib/string-utils.js#removeDiacritics (same replacement map).
    """
    return text.translate(_DIACRITICS_TABLE)


def normalize_text(text: str) -> str:
    """Return the search form of a text: Unicode NFC, lower-cased, diacritics removed.

    Basis: packages/lib/services/searchengine/SearchEngine.ts#normalizeText_
    (``text.normalize()`` is NFC, then ``toLowerCase()``, then removeDiacritics),
    used by #normalizeNote_ for joplin.notes_normalized ``title`` and ``body``.
    """
    if text is None:
        text = ''
    return remove_diacritics(unicodedata.normalize('NFC', text).lower())


# ---------------------------------------------------------------------------
# Localized reserved titles
# ---------------------------------------------------------------------------

# Locale codes registered in packages/lib/locales/index.js, in that order.
SUPPORTED_LOCALES = [
    'en_GB', 'ar', 'bg_BG', 'bs_BA', 'ca', 'cs_CZ', 'da_DK', 'de_DE', 'el_GR', 'en_US',
    'eo', 'es_ES', 'et_EE', 'eu', 'fa', 'fi_FI', 'fr_FR', 'gl_ES', 'hr_HR', 'hu_HU',
    'id_ID', 'it_IT', 'ja_JP', 'ko', 'nb_NO', 'nl_BE', 'nl_NL', 'pl_PL', 'pt_BR', 'pt_PT',
    'ro', 'ru_RU', 'sl_SI', 'sr_RS', 'sv', 'th_TH', 'tr_TR', 'uk_UA', 'vi', 'zh_CN', 'zh_TW',
]

# "Conflicts" in packages/lib/locales/<locale>.json (locales without it use English).
_CONFLICTS = {
    'ar': 'التعارضات', 'bg_BG': 'Конфликти', 'bs_BA': 'Sukobi', 'ca': 'Conflictes',
    'cs_CZ': 'Konflikty', 'da_DK': 'Konflikter', 'de_DE': 'Konflikte', 'el_GR': 'Διενέξεις',
    'eo': 'Konfliktoj', 'es_ES': 'Conflictos', 'et_EE': 'Konfliktid', 'eu': 'Gatazkak',
    'fa': 'تداخل ها', 'fi_FI': 'Ristiriitoja', 'fr_FR': 'Conflits', 'gl_ES': 'Conflitos',
    'hr_HR': 'Konflikti', 'hu_HU': 'Ütközés', 'id_ID': 'Konflik', 'it_IT': 'Conflitti',
    'ja_JP': '衝突', 'ko': '충돌', 'nb_NO': 'Konflikter', 'nl_BE': 'Conflicten',
    'nl_NL': 'Conflicten', 'pl_PL': 'Konflikty', 'pt_BR': 'Conflitos', 'pt_PT': 'Conflitos',
    'ro': 'Conflicte', 'ru_RU': 'Конфликты', 'sl_SI': 'Konfikti', 'sr_RS': 'Неслагања',
    'sv': 'Konflikter', 'th_TH': 'ขัดแย้ง', 'tr_TR': 'Çakışmalar', 'uk_UA': 'Конфлікти',
    'vi': 'Xung đột', 'zh_CN': '冲突', 'zh_TW': '衝突',
}

# "Restored Notes" in packages/lib/locales/<locale>.json.
_RESTORED_NOTES = {
    'ar': 'الملاحظات المستعادة', 'bg_BG': 'Възстановени бележки', 'bs_BA': 'Rekonstruisane bilješke',
    'ca': 'Notes restaurades', 'cs_CZ': 'Obnovené Poznámky', 'da_DK': 'Gendannede noter',
    'de_DE': 'Wiederhergestellte Notizen', 'el_GR': 'Ανακτημένες σημειώσεις', 'eo': 'Restaŭritaj Notoj',
    'es_ES': 'Notas Restauradas', 'et_EE': 'Taastatud märkmed', 'fa': 'یادداشت های بازیابی شده',
    'fi_FI': 'Palautetut muistiinpanot', 'fr_FR': 'Notes restaurées', 'hr_HR': 'Obnovljene bilješke',
    'hu_HU': 'Visszaállított jegyzetek', 'id_ID': 'Catatan yang Dipulihkan', 'it_IT': 'Ripristina note',
    'ja_JP': '復元されたノート', 'ko': '복구된 노트들', 'nb_NO': 'Gjenopprettede notater',
    'nl_BE': 'Teruggezette Notities', 'nl_NL': 'Herstelde notities', 'pl_PL': 'Przywrócone notatki',
    'pt_BR': 'Notas restauradas', 'pt_PT': 'Notas Recuperadas', 'ru_RU': 'Восстановленные заметки',
    'sl_SI': 'Obnovljene beležke', 'sr_RS': 'Повраћене белешке', 'sv': 'Återställda anteckningar',
    'tr_TR': 'Geri Yüklenen Notlar', 'uk_UA': 'Відновлені нотатки', 'vi': 'Hồi phục Notes',
    'zh_CN': '已恢复的笔记', 'zh_TW': '恢復的記事',
}


# "%s - Copy" in packages/lib/locales/<locale>.json (locales without it use English).
_COPY_TITLE = {
    'ar': '%s - نسخ', 'bg_BG': '%s - Копие', 'bs_BA': '%s – Kopija', 'ca': '%s - Copia',
    'cs_CZ': '%s - Kopírovat', 'da_DK': '%s - Kopier', 'de_DE': '%s - Kopieren',
    'el_GR': '%s - Αντίγραφο', 'eo': '%s - Kopii', 'es_ES': '%s - Copiar', 'et_EE': '%s - Kopeeri',
    'fa': '%s - کپی', 'fi_FI': '%s - Kopio', 'fr_FR': '%s – Copie', 'hr_HR': '%s – Kopija',
    'hu_HU': '%s - Másolás', 'id_ID': '%s - Salin', 'it_IT': '%s - Copia', 'ja_JP': '%s - コピー',
    'ko': '%s - 복사', 'nb_NO': '%s - Kopier', 'nl_BE': '%s - Kopieer', 'nl_NL': '%s - kopiëren',
    'pl_PL': '%s - Kopiuj', 'pt_BR': '%s - Copiar', 'pt_PT': '%s - Copiar', 'ro': '%s - Copiați',
    'ru_RU': '%s - Копия', 'sl_SI': '%s - Kopiraj', 'sr_RS': '%s - Копирај', 'sv': '%s - Kopiera',
    'tr_TR': '%s - Kopyala', 'uk_UA': '%s - Копіювати', 'vi': '%s - Sao chép', 'zh_CN': '%s - 副本',
    'zh_TW': '%s - 複本',
}


def closest_supported_locale(locale: str) -> str:
    """Return the catalog locale the app uses for a ``locale`` setting value.

    An exact supported code is kept; otherwise the first supported code with
    the same two-letter language; otherwise ``en_GB``.

    Basis: packages/lib/locale.ts#closestSupportedLocale, #languageCodeOnly, #setLocale.
    """
    if locale in SUPPORTED_LOCALES:
        return locale
    language = (locale or '')[:2].lower() if len(locale or '') >= 2 else (locale or '')
    for candidate in SUPPORTED_LOCALES:
        if candidate.split('_')[0] == language:
            return candidate
    return 'en_GB'


def conflict_folder_title(locale: str) -> str:
    """Return the reserved title of the conflict notebook for a ``locale`` setting value.

    Basis: packages/lib/models/Folder.ts#conflictFolderTitle (``_('Conflicts')``)
    and packages/lib/locale.ts#_ (missing or empty translation -> English).
    Used by the reserved-title check of packages/lib/models/Folder.ts#save.
    """
    return _CONFLICTS.get(closest_supported_locale(locale), 'Conflicts')


def restored_notes_folder_title(locale: str) -> str:
    """Return the title of the notebook revisions are restored into.

    Basis: packages/lib/services/RevisionService.ts#restoreFolderTitle (``_('Restored Notes')``),
    #restoreFolder (notebook looked up by this exact title, created when missing).
    """
    return _RESTORED_NOTES.get(closest_supported_locale(locale), 'Restored Notes')


def copy_title(title: str, locale: str) -> str:
    """Return the title the desktop note list's "Duplicate" proposes for a copy.

    The translation of ``%s - Copy`` for a ``locale`` setting value with
    ``%s`` replaced by ``title`` (English ``"<title> - Copy"``); the caller then
    makes it unique with ``unique_item_title``.

    Basis: packages/app-desktop/gui/utils/NoteListUtils.ts#makeContextMenu
    (``_('%s - Copy', note.title)``) and packages/lib/locale.ts#_ (missing or
    empty translation -> English, then sprintf).
    """
    template = _COPY_TITLE.get(closest_supported_locale(locale), '%s - Copy')
    return template.replace('%s', title or '', 1)


def strip_left_slashes(title: str) -> str:
    """Remove leading ``/`` and ``\\`` characters from a notebook title.

    Basis: packages/lib/models/Folder.ts#save (``stripLeftSlashes`` on user-side
    validated writes, applied before the reserved-title check).
    """
    i = 0
    while i < len(title) and title[i] in '/\\':
        i += 1
    return title[i:]


def normalize_tag_title(title: str) -> str:
    """Return a tag title as user writes store it: trimmed, then lower-cased.

    Basis: packages/lib/models/Tag.ts#save (``o.title.trim().toLowerCase()``) and
    #setNoteTagsByTitles. Uniqueness is then checked case-insensitively
    (#loadByTitle uses ``COLLATE NOCASE``, which folds ASCII letters only).
    """
    return js_trim(title).lower()


def tag_titles_equal(a: str, b: str) -> bool:
    """True when two tag titles are equal for the uniqueness check.

    Basis: packages/lib/models/Tag.ts#loadByTitle -> BaseModel.loadByField with
    ``caseInsensitive`` (SQLite ``= ? COLLATE NOCASE``: ASCII A-Z folded, other
    characters compared exactly).
    """
    def fold(s):
        return ''.join(chr(ord(c) + 32) if 'A' <= c <= 'Z' else c for c in s)
    return fold(a) == fold(b)


def unique_item_title(title: str, existing_titles: set, now_ms: int) -> str:
    """Return ``title`` or the first ``"<title> (n)"`` not in ``existing_titles``.

    n counts from 1; from the 99th try the candidate is ``"<title> (<now_ms>)"``;
    after 999 tries the app gives up (ValueError here).

    Basis: packages/lib/models/BaseItem.ts#findUniqueItemTitle (without a
    parent id: compared with every note title, exact match), used through
    packages/lib/models/Note.ts#duplicate by #duplicateMultipleNotes (mobile,
    the source title) and by the desktop note list (``copy_title``).
    """
    counter = 1
    title_to_try = title
    while True:
        if title_to_try not in existing_titles:
            return title_to_try
        title_to_try = '%s (%d)' % (title, counter)
        counter += 1
        if counter >= 100:
            title_to_try = '%s (%d)' % (title, now_ms)
        if counter >= 1000:
            raise ValueError('Cannot find unique title')


# ---------------------------------------------------------------------------
# Attachment links
# ---------------------------------------------------------------------------

_IMAGE_MIME_TYPES = ['image/jpg', 'image/jpeg', 'image/png', 'image/gif', 'image/svg+xml', 'image/webp']


def is_supported_image_mime_type(mime: str) -> bool:
    """True for the image types the app embeds with ``![…]``.

    Basis: packages/lib/models/Resource.ts#isSupportedImageMimeType.
    """
    return (mime or '').lower() in _IMAGE_MIME_TYPES


def escape_title_text(text: str) -> str:
    """Escape ``[`` and ``]`` with a backslash.

    Basis: packages/lib/markdownUtils.ts#escapeTitleText.
    """
    return re.sub(r'(\[|\])', r'\\\1', text)


def resource_markdown_tag(resource: dict) -> str:
    """Return the Markdown link the app inserts for an attachment.

    ``![<alt>](:/<id>)`` for supported image types, ``[<alt>](:/<id>)`` otherwise;
    ``<alt>`` is the resource's ``alt`` or ``title`` (escaped), '' when none.

    Basis: packages/lib/models/Resource.ts#markdownTag.
    """
    alt = resource.get('alt') or resource.get('title') or ''
    prefix = '![' if is_supported_image_mime_type(resource.get('mime') or '') else '['
    return '%s%s](:/%s)' % (prefix, escape_title_text(alt), resource['id'])


def attach_to_body(body: str, tag: str, position: int = None) -> str:
    """Return a note body with an attachment link inserted.

    Pieces joined with a blank line: the body before ``position`` (when the
    body is non-empty and position > 0), the link, then the rest of the body
    (when the body is non-empty, even if the rest is ''). Default position is
    the end of the body. Positions are UTF-16 indexes, as in the app.

    Basis: packages/lib/shim-init-node.js#attachFileToNoteBody.
    """
    if position is None:
        position = js_length(body) if body else 0
    parts = []
    if body and position:
        parts.append(js_substring(body, 0, position))
    parts.append(tag)
    if body:
        parts.append(js_substring(body, position))
    return '\n\n'.join(parts)
