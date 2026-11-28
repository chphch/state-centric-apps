"""Search conditions and search evaluation of Zotero 1.0.0.

Reproduces Zotero.Search (_buildQuery and search), Zotero.SearchConditions
and the items-list search of a folder (Zotero.ItemGroup.getSearchObject),
over an sqlite3 connection that holds the zotero.* tables under the app's
table names.  Standard library only.  Paths in the docstrings are relative to
the app folder (app/).

A condition is a dict {'condition', 'mode', 'operator', 'value', 'required'}
like a row of savedSearchConditions after parse_condition.
"""

import re

from zotero_items import collection_descendants
from zotero_text import is_sql_datetime, str_to_date

# fields.fieldName values of system.sql (version 20)
FIELD_NAMES = [
    'url', 'rights', 'series', 'volume', 'issue', 'edition', 'place', 'publisher',
    'pages', 'ISBN', 'publicationTitle', 'ISSN', 'date', 'section', 'callNumber',
    'archiveLocation', 'distributor', 'extra', 'journalAbbreviation', 'DOI',
    'accessDate', 'seriesTitle', 'seriesText', 'seriesNumber', 'institution',
    'reportType', 'code', 'session', 'legislativeBody', 'history', 'reporter',
    'court', 'numberOfVolumes', 'committee', 'assignee', 'patentNumber',
    'priorityNumbers', 'issueDate', 'references', 'legalStatus', 'codeNumber',
    'artworkMedium', 'number', 'artworkSize', 'repository', 'videoRecordingType',
    'interviewMedium', 'letterType', 'manuscriptType', 'mapType', 'scale',
    'thesisType', 'websiteType', 'audioRecordingType', 'label', 'presentationType',
    'meetingName', 'studio', 'runningTime', 'network', 'postType', 'audioFileType',
    'version', 'system', 'company', 'conferenceName', 'encyclopediaTitle',
    'dictionaryTitle', 'language', 'programmingLanguage', 'university',
    'abstractNote', 'websiteTitle', 'reportNumber', 'billNumber', 'codeVolume',
    'codePages', 'dateDecided', 'reporterVolume', 'firstPage', 'documentNumber',
    'dateEnacted', 'publicLawNumber', 'country', 'applicationNumber', 'forumTitle',
    'episodeNumber', 'blogTitle', 'type', 'medium', 'title', 'caseName', 'nameOfAct',
    'subject', 'proceedingsTitle', 'bookTitle', 'shortTitle',
]

_TF = {'true', 'false'}
_CONDITIONS = {
    'noChildren': {'operators': _TF},
    'includeParentsAndChildren': {'operators': _TF},
    'includeParents': {'operators': _TF},
    'includeChildren': {'operators': _TF},
    'recursive': {'operators': _TF},
    'joinMode': {'operators': {'any', 'all'}},
    'savedSearchID': {'operators': {'is', 'isNot'}, 'table': 'savedSearches',
                      'field': 'savedSearchID'},
    'quicksearch': {'operators': {'is', 'isNot', 'contains', 'doesNotContain'}},
    'blockStart': {},
    'blockEnd': {},
    'collectionID': {'operators': {'is', 'isNot'}, 'table': 'collectionItems',
                     'field': 'collectionID'},
    'dateAdded': {'operators': {'is', 'isNot', 'isBefore', 'isAfter', 'isInTheLast'},
                  'table': 'items', 'field': 'dateAdded'},
    'dateModified': {'operators': {'is', 'isNot', 'isBefore', 'isAfter', 'isInTheLast'},
                     'table': 'items', 'field': 'dateModified'},
    'itemTypeID': {'operators': {'is', 'isNot'}, 'table': 'items', 'field': 'itemTypeID'},
    'fileTypeID': {'operators': {'is', 'isNot'}, 'table': 'itemAttachments',
                   'field': 'fileTypeID'},
    'tagID': {'operators': {'is', 'isNot'}, 'table': 'itemTags', 'field': 'tagID'},
    'tag': {'operators': {'is', 'isNot', 'contains', 'doesNotContain'},
            'table': 'itemTags', 'field': 'tag'},
    'note': {'operators': {'contains', 'doesNotContain'}, 'table': 'itemNotes',
             'field': 'note'},
    'childNote': {'operators': {'contains', 'doesNotContain'}, 'table': 'items',
                  'field': 'note'},
    'creator': {'operators': {'is', 'isNot', 'contains', 'doesNotContain'},
                'table': 'itemCreators', 'field': "firstName || ' ' || lastName"},
    'field': {'operators': {'is', 'isNot', 'contains', 'doesNotContain'},
              'table': 'itemData', 'field': 'value'},
    'datefield': {'operators': {'is', 'isNot', 'isBefore', 'isAfter', 'isInTheLast'},
                  'table': 'itemData', 'field': 'value'},
    'numberfield': {'operators': {'is', 'isNot', 'contains', 'doesNotContain',
                                  'isLessThan', 'isGreaterThan'},
                    'table': 'itemData', 'field': 'value'},
    'annotation': {'operators': {'contains', 'doesNotContain'}, 'table': 'annotations',
                   'field': 'text'},
    'fulltextWord': {'operators': {'contains', 'doesNotContain'},
                     'table': 'fulltextItemWords', 'field': 'word', 'leftbound': True},
    'fulltextContent': {'operators': {'contains', 'doesNotContain'}},
}
_DATE_ALIASES = ('accessDate', 'date')
_NUMBER_ALIASES = ('pages', 'section', 'seriesNumber', 'issue')


def _condition_master(name):
    if name in _CONDITIONS:
        return name
    if name in _DATE_ALIASES:
        return 'datefield'
    if name in _NUMBER_ALIASES:
        return 'numberfield'
    if name in FIELD_NAMES:
        return 'field'
    return None


def parse_condition(condition):
    """'name/mode' -> (name, mode or False).

    basis: chrome/content/zotero/xpcom/search.js#Zotero.SearchConditions.parseCondition
    """
    pos = condition.find('/')
    if pos != -1:
        return condition[:pos], condition[pos + 1:]
    return condition, False


def condition_operators(condition):
    """Operators a condition allows: a set; an empty set for conditions that
    take no operator (blockStart, blockEnd), where only a missing operator is
    valid; None for an unknown condition (the app throws).

    basis: chrome/content/zotero/xpcom/search.js#Zotero.SearchConditions._init
    and #hasOperator (field names map to the 'field', 'datefield' and
    'numberfield' templates).
    """
    name, _ = parse_condition(condition)
    master = _condition_master(name)
    if master is None:
        return None
    return set(_CONDITIONS[master].get('operators', set()))


def operator_allowed(condition, operator):
    """savedSearchConditions.R2 as one test.  basis: search.js#hasOperator"""
    ops = condition_operators(condition)
    if ops is None:
        return False
    if not operator:
        return not ops
    return operator in ops


def parse_search_string(text):
    """Quick-search text -> [{'text', 'inQuotes'}]: words and "quoted phrases";
    unpaired quotes at word ends are dropped.

    basis: chrome/content/zotero/xpcom/search.js#parseSearchString (the split
    captures non-participating groups; they are skipped here like empty parts).
    """
    parts = re.split(r'\s*("[^"]*")\s*|"\s|\s"|^"|"$|\'\s|\s\'|^\'|\'$|\s', text,
                     flags=re.M)
    out = []
    for part in parts:
        if not part:
            continue
        if part[0] == '"' and part[-1] == '"' and len(part) >= 2:
            out.append({'text': part[1:-1], 'inQuotes': True})
        else:
            out.append({'text': part, 'inQuotes': False})
    return out


def saved_search_conditions(conn, saved_search_id):
    """Conditions of a saved search in condition-number order; unknown
    conditions are skipped.  Raises LookupError when the search does not exist.

    basis: chrome/content/zotero/xpcom/search.js#Zotero.Search.prototype.load
    """
    row = conn.execute('SELECT savedSearchName FROM savedSearches WHERE savedSearchID=?',
                       (saved_search_id,)).fetchone()
    if not row:
        raise LookupError('Saved search %s does not exist' % saved_search_id)
    out = []
    for cond, op, value, required in conn.execute(
            'SELECT condition, operator, value, required FROM savedSearchConditions '
            'WHERE savedSearchID=? ORDER BY searchConditionID', (saved_search_id,)):
        name, mode = parse_condition(cond)
        if _condition_master(name) is None:
            continue
        out.append({'condition': name, 'mode': mode, 'operator': op,
                    'value': value, 'required': required})
    return out


def _expand_quicksearch(conditions):
    """addCondition('quicksearch', …) expands into blocks.
    basis: chrome/content/zotero/xpcom/search.js#Zotero.Search.prototype.addCondition"""
    from zotero_fulltext import semantic_split
    out = []
    for c in conditions:
        if c['condition'] != 'quicksearch':
            out.append(c)
            continue
        op = c['operator']
        for part in parse_search_string(c.get('value') or ''):
            out.append({'condition': 'blockStart'})
            for name in ('field', 'creator', 'tag', 'note', 'annotation'):
                out.append({'condition': name, 'operator': op, 'value': part['text'],
                            'required': False})
            if part['inQuotes']:
                out.append({'condition': 'fulltextContent', 'operator': op,
                            'value': part['text'], 'required': False})
            else:
                for w in semantic_split(part['text']) or []:
                    out.append({'condition': 'fulltextWord', 'operator': op,
                                'value': w, 'required': False})
            out.append({'condition': 'blockEnd'})
    return out


class _Search(object):
    """One Zotero.Search with optional scope (another _Search)."""

    def __init__(self, conn, conditions, scope=None, scope_include_children=False,
                 data_dir=None, use_left_bound=True):
        self.conn = conn
        self.conditions = _expand_quicksearch([dict(c) for c in conditions])
        for c in self.conditions:
            name, mode = parse_condition(c['condition'])
            c['condition'] = name
            c.setdefault('mode', mode)
            if c['mode'] is None:
                c['mode'] = mode
        self.scope = scope
        self.scope_include_children = scope_include_children
        self.data_dir = data_dir
        self.use_left_bound = use_left_bound
        self.has_primary = False
        self.sql = None
        self.params = []

    # -- Zotero.Search.prototype._buildQuery
    def build(self):
        conn = self.conn
        sql = 'SELECT itemID FROM items'
        params = []
        any_sql, any_params = '', []
        conds = []
        flags = {'noChildren': False, 'includeParentsAndChildren': False,
                 'includeParents': False, 'includeChildren': False, 'recursive': False}
        join_mode = None
        for c in self.conditions:
            master = _condition_master(c['condition'])
            data = _CONDITIONS[master]
            if data.get('table'):
                conds.append({'name': master,
                              'alias': c['condition'] if master != c['condition'] else False,
                              'table': data['table'], 'field': data['field'],
                              'operator': c.get('operator'), 'value': c.get('value'),
                              'leftbound': data.get('leftbound', False),
                              'required': c.get('required')})
                self.has_primary = True
            elif master in flags:
                flags[master] = c.get('operator') == 'true'
            elif master == 'joinMode':
                join_mode = (c.get('operator') or '').upper()
            elif master == 'fulltextContent':
                continue
            elif master in ('blockStart', 'blockEnd'):
                conds.append({'name': master})
            else:
                raise ValueError('Unhandled special condition ' + c['condition'])

        if flags['noChildren']:
            sql += (" WHERE (itemID NOT IN (SELECT itemID FROM itemNotes "
                    "WHERE sourceItemID IS NOT NULL) AND itemID NOT IN "
                    "(SELECT itemID FROM itemAttachments WHERE sourceItemID IS NOT NULL))")
        qs_sets, qs_param_sets = None, None
        non_qs = False
        if self.has_primary:
            sql += ' AND ' if flags['noChildren'] else ' WHERE '
            in_qs = False
            qs_sql, qs_params = '', []
            for cond in conds:
                skip_ops = False
                open_parens = 0
                cond_sql = ''
                sel_parens = 0
                cond_select = ''
                cp = []
                if cond.get('table'):
                    if cond['table'] != 'savedSearches':
                        cond_select += 'itemID '
                        if cond['operator'] in ('isNot', 'doesNotContain'):
                            cond_select += 'NOT '
                        cond_select += 'IN ('
                        sel_parens = 1
                        cond_sql += 'SELECT itemID FROM ' + cond['table'] + ' WHERE ('
                        open_parens = 1
                name = cond['name']
                if name in ('field', 'datefield', 'numberfield'):
                    if cond['alias']:
                        fid = conn.execute('SELECT fieldID FROM fields WHERE fieldName=?',
                                           (cond['alias'],)).fetchone()
                        cp.append(fid[0] if fid else None)
                        type_fields = [r[0] for r in conn.execute(
                            'SELECT fieldID FROM baseFieldMappings WHERE baseFieldID=?',
                            (fid[0] if fid else None,))]
                        if type_fields:
                            cond_sql += 'fieldID IN (?,' + ','.join('?' * len(type_fields)) + ') AND '
                            cp.extend(type_fields)
                        else:
                            cond_sql += 'fieldID=? AND '
                    cond_sql += 'valueID IN (SELECT valueID FROM itemDataValues WHERE '
                    open_parens += 1
                elif name == 'collectionID':
                    ids = [int(cond['value'])]
                    if flags['recursive']:
                        exists = conn.execute('SELECT COUNT(*) FROM collections WHERE '
                                              'collectionID=?', (cond['value'],)).fetchone()[0]
                        if not exists:
                            continue
                        ids += collection_descendants(conn, int(cond['value']))
                    cond_sql += 'collectionID IN (' + ','.join('?' * len(ids)) + ')'
                    cp.extend(ids)
                    skip_ops = True
                elif name == 'savedSearchID':
                    cond_sql += 'itemID '
                    if cond['operator'] == 'isNot':
                        cond_sql += 'NOT '
                    cond_sql += 'IN ('
                    sub = _Search(conn, saved_search_conditions(conn, cond['value']),
                                  data_dir=self.data_dir, use_left_bound=self.use_left_bound)
                    if sub.has_post_search_filter():
                        cond_sql += ','.join(str(i) for i in (sub.run() or []))
                    else:
                        sub.build()
                        cond_sql += sub.sql
                        cp.extend(sub.params)
                    cond_sql += ')'
                    skip_ops = True
                elif name == 'fileTypeID':
                    patterns = [r[0] for r in conn.execute(
                        'SELECT mimeType FROM fileTypeMimeTypes WHERE fileTypeID IN '
                        '(SELECT fileTypeID FROM fileTypes WHERE fileTypeID=?)',
                        (int(cond['value']),))]
                    if not patterns:
                        raise ValueError("Invalid fileTypeID '%s'" % cond['value'])
                    cond_sql += ' OR '.join(['mimeType LIKE ?'] * len(patterns))
                    cp.extend(p + '%' for p in patterns)
                    skip_ops = True
                elif name == 'tag':
                    cond_sql += 'tagID IN (SELECT tagID FROM tags WHERE '
                    open_parens += 1
                elif name == 'creator':
                    cond_sql += 'creatorID IN (SELECT creatorID FROM creators WHERE '
                    open_parens += 1
                elif name == 'childNote':
                    cond_sql += 'itemID IN (SELECT sourceItemID FROM itemNotes WHERE '
                    open_parens += 1
                elif name == 'fulltextWord':
                    cond_sql += 'wordID IN (SELECT wordID FROM fulltextWords WHERE '
                    open_parens += 1
                elif name in ('blockStart', 'blockEnd'):
                    skip_ops = True

                if not skip_ops:
                    op = cond['operator']
                    value = cond['value'] if cond['value'] is not None else ''
                    field = cond['field']
                    if (name in ('dateAdded', 'dateModified', 'datefield') and
                            not is_sql_datetime(value)):
                        if op in ('is', 'isNot'):
                            parse, alt, freeform = True, '__', True
                        elif op == 'isBefore':
                            parse, alt, freeform = True, '00', False
                        elif op == 'isAfter':
                            parse, alt, freeform = True, '__', False
                        elif op == 'isInTheLast':
                            parse = False
                        else:
                            raise ValueError('Invalid date field operator in search')
                        if name in ('dateAdded', 'dateModified') or cond['alias'] == 'accessDate':
                            cond_sql += 'DATE(' + field + ", 'localtime')"
                        else:
                            cond_sql += 'SUBSTR(' + field + ', 1, 10)'
                        if parse:
                            go = False
                            d = str_to_date(value)
                            sqldate = str(d['year']).rjust(4, '0') if d['year'] else '____'
                            sqldate += '-'
                            sqldate += (str(d['month'] + 1).rjust(2, '0')
                                        if d['month'] else alt)
                            sqldate += '-'
                            sqldate += str(d['day']).rjust(2, '0') if d['day'] else alt
                            if sqldate != '____-__-__':
                                go = True
                                if op in ('is', 'isNot'):
                                    cond_sql += ' LIKE ?'
                                elif op == 'isBefore':
                                    cond_sql += '<?' + ' AND ' + field + ">'0000-00-00'"
                                elif op == 'isAfter':
                                    cond_sql += '>?'
                                cp.append(sqldate)
                            if freeform and d['part']:
                                go = True
                                for part in d['part'].split(' '):
                                    cond_sql += ' AND SUBSTR(' + field + ', 12, 100) LIKE ?'
                                    cp.append('%' + part + '%')
                            if not go:
                                cond_sql += '=0'
                        else:
                            cond_sql += ">DATE('NOW', 'localtime', ?)"
                            cp.append('-' + value)
                    else:
                        op_append = ''
                        if op in ('isLessThan', 'isGreaterThan'):
                            cond_sql += 'CAST(' + field + ' AS INT)'
                            op_append = (" AND (TYPEOF(" + field + ") = 'integer' OR CAST("
                                         "CAST(" + field + " AS INT) AS STRING) = " + field + ")")
                        else:
                            cond_sql += field
                        if op in ('contains', 'doesNotContain'):
                            cond_sql += ' LIKE ?'
                            if cond['leftbound'] and self.use_left_bound:
                                cp.append(value + '%')
                            else:
                                cp.append('%' + value + '%')
                        elif op in ('is', 'isNot'):
                            cond_sql += ' LIKE ?' if re.match(r'^[1-9]+[0-9]*$', value) else '=?'
                            cp.append(value)
                        elif op == 'beginsWith':
                            cond_sql += ' LIKE ?'
                            cp.append(value + '%')
                        elif op == 'isLessThan':
                            cond_sql += '<?' + op_append
                            cp.append(int(value))
                        elif op == 'isGreaterThan':
                            cond_sql += '>?' + op_append
                            cp.append(int(value))
                        elif op == 'isBefore':
                            cond_sql += '<?'
                            cp.append(value)
                        elif op == 'isAfter':
                            cond_sql += '>?'
                            cp.append(value)
                cond_sql += ')' * open_parens

                if flags['includeParentsAndChildren'] or flags['includeParents']:
                    parent_sql = ('SELECT itemID FROM items WHERE itemID IN (SELECT '
                                  'sourceItemID FROM itemAttachments WHERE itemID IN (' +
                                  cond_sql + ')) OR itemID IN (SELECT sourceItemID FROM '
                                  'itemNotes WHERE itemID IN (' + cond_sql + ')) ')
                    parent_params = cp + cp
                if flags['includeParentsAndChildren'] or flags['includeChildren']:
                    children_sql = ('SELECT itemID FROM itemAttachments WHERE sourceItemID IN (' +
                                    cond_sql + ') UNION SELECT itemID FROM itemNotes WHERE '
                                    'sourceItemID IN (' + cond_sql + ')')
                    child_params = cp + cp
                if flags['includeParentsAndChildren'] or flags['includeParents']:
                    cond_sql += ' UNION ' + parent_sql
                    cp = cp + parent_params
                if flags['includeParentsAndChildren'] or flags['includeChildren']:
                    cond_sql += ' UNION ' + children_sql
                    cp = cp + child_params
                cond_sql = cond_select + cond_sql + ')' * sel_parens

                if name == 'blockStart':
                    in_qs = True
                    qs_sql, qs_params = '', []
                    continue
                elif name == 'blockEnd':
                    in_qs = False
                    qs_sql = qs_sql[:-4]
                    if qs_sets is None:
                        qs_sets, qs_param_sets = [], []
                    qs_sets.append(qs_sql)
                    qs_param_sets.append(qs_params)
                elif in_qs:
                    qs_sql += cond_sql + ' OR '
                    qs_params += cp
                elif not cond.get('required') and join_mode == 'ANY':
                    non_qs = True
                    any_sql += cond_sql + ' OR '
                    any_params += cp
                else:
                    non_qs = True
                    sql += cond_sql + ' AND '
                    params += cp
            if any_sql:
                sql += '(' + any_sql[:-4] + ')'
                params += any_params
            elif non_qs:
                sql = sql[:-5]
            else:
                sql = sql[:-7]
            if qs_sets:
                sql = ('SELECT itemID FROM items WHERE itemID IN (' + sql + ') AND ((' +
                       ') AND ('.join(qs_sets) + '))')
                for p in qs_param_sets:
                    params += p
        self.sql, self.params = sql, params

    def has_post_search_filter(self):
        return any(c['condition'] == 'fulltextContent' for c in self.conditions)

    def _ids(self, sql, params):
        return [r[0] for r in self.conn.execute(sql, params)]

    # -- Zotero.Search.prototype.search
    def run(self):
        if self.sql is None:
            self.build()
        conn = self.conn
        join_mode = 'all'
        include_pc = include_p = include_c = has_qs = False
        for c in self.conditions:
            n = c['condition']
            if n == 'joinMode' and c.get('operator') == 'any':
                join_mode = 'any'
            elif n == 'includeParentsAndChildren' and c.get('operator') == 'true':
                include_pc = True
            elif n == 'includeParents' and c.get('operator') == 'true':
                include_p = True
            elif n == 'includeChildren' and c.get('operator') == 'true':
                include_c = True
            elif n == 'blockStart':
                has_qs = True

        if self.scope is not None:
            if self.scope.has_post_search_filter():
                scope_ids = self.scope.run()
                if not scope_ids:
                    return []
            else:
                self.scope.build()
                scope_ids = self._ids(self.scope.sql, self.scope.params)
            scope_set = set(scope_ids)
            if self.scope_include_children and scope_set:
                q = ','.join('?' * len(scope_set))
                scope_set |= set(self._ids(
                    'SELECT itemID FROM itemAttachments WHERE sourceItemID IN (' + q + ') '
                    'UNION SELECT itemID FROM itemNotes WHERE sourceItemID IN (' + q + ')',
                    list(scope_set) * 2))
            ids = [i for i in self._ids(self.sql, self.params) if i in scope_set]
        else:
            ids = self._ids(self.sql, self.params)

        for c in self.conditions:
            if c['condition'] != 'fulltextContent':
                continue
            from zotero_fulltext import find_text_in_items, semantic_split
            op = c.get('operator')
            state = {'hash': {}}

            def filt(val):
                return (op == 'contains') if state['hash'].get(val) else (op == 'doesNotContain')
            mode = c.get('mode') or ''
            if mode.startswith('regexp'):
                if join_mode == 'any':
                    have = set(ids)
                    scope_ids = [i for i in self._ids('SELECT itemID FROM items', [])
                                 if i not in have]
                else:
                    scope_ids = ids
            else:
                sub_conds = []
                in_qs = False
                for c2 in self.conditions:
                    if c2['condition'] == 'blockStart':
                        in_qs = True
                        continue
                    if c2['condition'] == 'blockEnd':
                        in_qs = False
                        continue
                    if c2['condition'] == 'fulltextContent' or in_qs:
                        continue
                    if join_mode == 'any' and not c2.get('required'):
                        continue
                    sub_conds.append({'condition': c2['condition'],
                                      'operator': c2.get('operator'),
                                      'value': c2.get('value')})
                for w in semantic_split(c.get('value') or '') or []:
                    sub_conds.append({'condition': 'fulltextWord', 'operator': op, 'value': w})
                word_ids = _Search(conn, sub_conds, data_dir=self.data_dir,
                                   use_left_bound=self.use_left_bound).run()
                if join_mode == 'all' and not has_qs:
                    state['hash'] = dict.fromkeys(word_ids, True)
                    scope_ids = [i for i in ids if filt(i)] if ids else []
                else:
                    scope_ids = word_ids
            found = find_text_in_items(conn, self.data_dir, scope_ids, c.get('value'),
                                       mode or None)
            if scope_ids:
                state['hash'] = dict.fromkeys((f['id'] for f in found), True)
                filtered = [i for i in scope_ids if filt(i)]
            else:
                filtered = []
            if self.has_primary and (join_mode == 'any' or has_qs) and ids:
                for i in filtered:
                    if i not in ids:
                        ids.append(i)
            else:
                ids = filtered

        if self.has_post_search_filter() and (include_pc or include_p or include_c) and ids:
            q = ','.join('?' * len(ids))
            parts = []
            if include_pc or include_p:
                parts.append('SELECT sourceItemID FROM itemAttachments WHERE itemID IN (' + q +
                             ') AND sourceItemID IS NOT NULL UNION SELECT sourceItemID FROM '
                             'itemNotes WHERE itemID IN (' + q + ') AND sourceItemID IS NOT NULL')
            if include_pc or include_c:
                parts.append('SELECT itemID FROM itemAttachments WHERE sourceItemID IN (' + q +
                             ') UNION SELECT itemID FROM itemNotes WHERE sourceItemID IN (' + q + ')')
            sql = 'SELECT itemID FROM items WHERE itemID IN (' + ' UNION '.join(parts) + ')'
            for i in self._ids(sql, list(ids) * (2 * len(parts))):
                if i not in ids:
                    ids.append(i)
        return ids


def run_search(conn, conditions, data_dir=None, scope=None, scope_include_children=False,
               use_left_bound=True):
    """Item IDs a list of conditions selects (unsorted).

    scope: a list of conditions whose results limit this search (the folder
    search of the items list), with scope_include_children adding their child
    notes and attachments.  data_dir is needed for 'fulltextContent'.

    basis: chrome/content/zotero/xpcom/search.js#Zotero.Search.prototype._buildQuery
    and #search (join mode, required conditions, quick-search blocks,
    date-field matching through str_to_date, recursive collections,
    sub-searches, the fulltextContent post filter, include parents/children).
    Raises LookupError for a savedSearchID condition naming a deleted search.
    """
    scope_search = None
    if scope is not None:
        scope_search = _Search(conn, scope, data_dir=data_dir, use_left_bound=use_left_bound)
    s = _Search(conn, conditions, scope=scope_search,
                scope_include_children=scope_include_children, data_dir=data_dir,
                use_left_bound=use_left_bound)
    return s.run()


def view_items(conn, folder, search_text='', tag_names=(), recursive_collections=False,
               data_dir=None, use_left_bound=True):
    """Top-level item IDs the items list shows for a folder (unsorted; see
    zotero_items.sort_items), with the parents of matching child items.

    folder: 'L', 'C<collectionID>' or 'S<savedSearchID>'.  A deleted saved
    search shows nothing.

    basis: chrome/content/zotero/xpcom/collectionTreeView.js#getSearchObject and
    #getChildItems; chrome/content/zotero/xpcom/itemTreeView.js#refresh
    """
    include_children = False
    if folder == 'L':
        inner = [{'condition': 'noChildren', 'operator': 'true'}]
        include_children = True
    elif folder.startswith('C'):
        inner = [{'condition': 'noChildren', 'operator': 'true'},
                 {'condition': 'collectionID', 'operator': 'is', 'value': folder[1:]}]
        if recursive_collections:
            inner.append({'condition': 'recursive', 'operator': 'true'})
        include_children = True
    elif folder.startswith('S'):
        try:
            inner = saved_search_conditions(conn, int(folder[1:]))
        except LookupError:
            return []
    else:
        raise ValueError('Invalid folder ' + folder)
    outer = []
    if search_text:
        outer.append({'condition': 'quicksearch', 'operator': 'contains', 'value': search_text})
    for tag in tag_names:
        outer.append({'condition': 'tag', 'operator': 'is', 'value': tag})
    try:
        ids = run_search(conn, outer, data_dir=data_dir, scope=inner,
                         scope_include_children=include_children,
                         use_left_bound=use_left_bound)
    except LookupError:
        return []
    shown, parents = [], []
    matched = set(ids)
    for item_id in ids:
        # Item.getSource: a note's parent is in itemNotes, an attachment's in
        # itemAttachments (an attachment's itemNotes row has a NULL parent)
        src = conn.execute(
            'SELECT N.sourceItemID FROM itemNotes N JOIN items I USING (itemID) '
            'WHERE N.itemID=? AND I.itemTypeID=1 UNION ALL '
            'SELECT sourceItemID FROM itemAttachments WHERE itemID=?',
            (item_id, item_id)).fetchone()
        if src and src[0]:
            if src[0] not in parents:
                parents.append(src[0])
        else:
            shown.append(item_id)
    for p in parents:
        if p not in matched:
            shown.append(p)
    return shown
