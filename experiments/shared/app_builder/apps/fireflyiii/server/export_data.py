r"""`export_data` · server: follows fireflyiii.exports (Firefly III 6.7.9), a queue the port adds: the app makes an
export in the request that asks for it (GET /api/v1/data/export/<kind>,
app/Api/V1/Controllers/Data/Export/ExportController.php#returnExport), sends the CSV back and keeps no row. A row gets
in file the bytes that endpoint answers for the row's user over the same tables, and finished_at; or error, when the
app would have failed.

The CSV, as app/Support/Export/ExportDataGenerator.php writes it with league/csv 9.28.0 (composer.lock; the release's
image ships the same files): Writer::fromString() with its defaults and EscapeFormula's formatter, header row first.
EscapeFormula#escapeField puts ' before a string that starts with =, -, +, @, a tab or a CR, so a negative amount, a
string in PHP, reads '-12.34, while integers, booleans and NULL pass as they are. Then PHP's own fputcsv(',', '"', '\\',
"\n") (ext/standard/file.c#php_fputcsv): a field is enclosed in " when it holds a comma, ", \, a newline, a CR, a tab or
a space, and inside it " is doubled unless a \ comes before it; true is 1, false and NULL are empty; a record is not
padded to the header's length; lines end with \n; there is no BOM. A moment is Carbon's toAtomString() in the app's
zone (2026-11-24T18:30:00-08:00), a day Y-m-d; a date the app reads with SeparateTimezoneCaster is taken in its *_tz
column's zone (APP_TZ when NULL) and shown in APP_TZ, so it can move a day. Amounts are PostgreSQL's text of the
numeric column (10.000000000000), except in transactions.

Which rows: the user's (user_id), not soft-deleted, in the order of the app's repository.
- accounts by active DESC, name, account_type_id, id (AccountRepository#getAccountsByType); number is the first
  account_number meta, each other meta column the account's only meta row of that name, JSON-decoded (#getMetaValue);
  currency_code from the currency_id meta, for the types in config/firefly.php valid_currency_account_types.
- bills by order, active DESC, name; categories by name; tags by tag; budgets one row per budget limit, budgets by
  order and name, limits by start_date DESC.
- recurring by active DESC, transaction_type_id, title: a recurrence row (14 fields), then a row per repetition (18)
  and per transaction (30: category and budget from the last such rt_meta, piggy bank from the first, tags the last
  tags meta's JSON joined with commas).
- rules: a rule row (its group's id and title come before the rule's title, so from the title column on each value
  sits one column right of its name), then its triggers and its actions.
- piggy_banks: the header alone when the user has no piggy bank; with one, ExportDataGenerator#exportPiggies calls
  PiggyBankRepository#getRepetition without $overrule, which throws "[b] Piggy bank repetitions are EOL.", and so does
  this body.
- transactions as app/Helpers/Collector/GroupCollector.php collects them (#startQuery, #parseArray): journals whose
  group, journal and both transactions are not deleted, dated start 00:00:00 to end 23:59:59 (swapped when end comes
  first; a NULL start is a year before the day the export was asked, a NULL end that day: ExportRequest#getAll),
  ordered by date DESC, order, id DESC, then gathered by group in the order the groups first appear; with account_ids,
  only journals with one of them as source or destination, keeping only the user's asset accounts, and all journals
  when none is left. user_id, created_at, updated_at and group_title are the group's. amount is the source
  transaction's, negative for a withdrawal and for an opening balance from an asset account and positive otherwise,
  rounded half away from zero to the currency's decimal places (Steam#negative, #positive, #bcround under
  bootstrap/app.php's bcscale(12)); foreign_amount, pc_amount and pc_foreign_amount the same, the pc_ ones to the
  primary currency's places (the administration's default currency, EUR when it has none). tags are the tag names
  joined with commas, notes cleaned by ConvertsDataTypes#clearStringKeepNewlines. The header ends with the 25 names of
  config/firefly.php journal_meta_fields, a record with the first 24 (recurrence_date is never written), each the
  JSON-decoded journal_meta value.

Failures, as the app's: a kind with no export route (routes/api.php, v1/data/export) answers 404, a user with no
administration is refused (ValidatesUserGroupTrait#validateUserGroup), and the generator's exceptions (a property read
on a missing related row, a NULL amount, a currency an account's meta names that is not there, the piggy bank one) end
the request. Each is raised as the worker's Permanent, so it is not retried, with the PHP exception's class and
message, which failed() writes into error.

Known differences.
- Where the app's query leaves the order open, this body orders by id: rules (no ORDER BY at all), a rule's triggers
  and actions, a recurrence's repetitions, transactions and meta, the meta rows of accounts and journals, budget limits
  with the same start_date, rows that tie on every ORDER BY key, and the tags of one journal (by the tag link's id).
  The app gets its query plan's order, for rows that are only ever inserted usually the same.
- With no default currency in the administration, the app takes EUR and also makes it the administration's only
  currency (Amount#getPrimaryCurrencyByUserGroup syncs it); this body takes EUR and writes nothing else.
- Zones come from the system's tz database through zoneinfo, not PHP's bundled one; a zone name PHP accepts that
  zoneinfo does not (an abbreviation, an offset, other letter case) fails here.
- error is "<class>: <message>" of the exception the app would throw, where the app answers 401, 403, 404 or 500; for
  a JSON syntax error or an unknown zone the message is this body's own.
- Combining marks in notes are told by Python's unicodedata, whose Unicode version can differ from PHP's PCRE.
"""
from __future__ import annotations

import datetime as dt
import functools
import json
import math
import re
import unicodedata
from decimal import ROUND_DOWN, Context, Decimal
from typing import Any, Callable
from zoneinfo import ZoneInfo

from _common import APP_TZ, now_local

try:  # the worker's own class, so it does not retry what retrying cannot help (../../../../exoapp/server_worker.py)
    from exoapp.server_worker import Permanent
except ImportError:  # loaded without the worker, as the tests load it
    class Permanent(Exception):  # type: ignore[no-redef]
        """A failure of the app's own: retrying cannot help."""

PENDING = "t.finished_at IS NULL AND t.error IS NULL"

ESCAPE_START = ("=", "-", "+", "@", "\t", "\r")  # League\Csv\EscapeFormula::FORMULA_STARTING_CHARS
ENCLOSE = re.compile(r'[,"\\\n\r\t ]')  # php_fputcsv encloses a field holding one of these
# ConvertsDataTypes $characters, each made a space (a tab and a newline are not among them)
ODD = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\xa0\u1680\u180e\u2000-\u200b\u202f\u3000\ufeff]")
INT_MAX = 2 ** 63 - 1
LEADING_NUMBER = re.compile(r"[ \t\n\r\v\f]*([+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)")
ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")  # PHP 8's strtolower
BC = Context(prec=200)  # bcmath has no precision limit

WITHDRAWAL, OPENING_BALANCE, ASSET = "Withdrawal", "Opening balance", "Asset account"
CURRENCY_TYPES = frozenset({"Asset account", "Loan", "Debt", "Mortgage", "Cash account", "Initial balance account",
                            "Liability credit account", "Reconciliation account"})  # valid_currency_account_types
NOTE_OF_JOURNAL = "FireflyIII\\Models\\TransactionJournal"  # notes.noteable_type of a journal's note
META_FIELDS = ("sepa_cc", "sepa_ct_op", "sepa_ct_id", "sepa_db", "sepa_country", "sepa_ep", "sepa_ci", "sepa_batch_id",
               "external_url", "interest_date", "book_date", "process_date", "due_date", "payment_date",
               "invoice_date", "recurrence_id", "internal_reference", "bunq_payment_id", "import_hash",
               "import_hash_v2", "external_id", "original_source", "recurrence_total", "recurrence_count",
               "recurrence_date")  # config/firefly.php journal_meta_fields
WRITTEN_META = META_FIELDS[:-1]  # the 24 a record holds: exportTransactions never writes recurrence_date

HEADERS = {  # ExportDataGenerator's $header of each export
    "accounts": ("user_id", "account_id", "created_at", "updated_at", "type", "name", "virtual_balance", "iban",
                 "number", "active", "currency_code", "role", "cc_type", "cc_payment_date", "in_net_worth", "interest",
                 "interest_period"),
    "bills": ("user_id", "bill_id", "created_at", "updated_at", "currency_code", "name", "amount_min", "amount_max",
              "date", "repeat_freq", "skip", "active"),
    "budgets": ("user_id", "budget_id", "name", "active", "order", "start_date", "end_date", "currency_code", "amount"),
    "categories": ("user_id", "category_id", "created_at", "updated_at", "name"),
    "piggy_banks": ("user_id", "piggy_bank_id", "created_at", "updated_at", "account_name", "account_type", "name",
                    "currency_code", "target_amount", "current_amount", "start_date", "target_date", "order",
                    "active"),
    "recurring": ("user_id", "recurrence_id", "row_contains", "created_at", "updated_at", "type", "title",
                  "description", "first_date", "repeat_until", "latest_date", "repetitions", "apply_rules", "active",
                  "type", "moment", "skip", "weekend", "currency_code", "foreign_currency_code", "source_name",
                  "source_type", "destination_name", "destination_type", "amount", "foreign_amount", "category",
                  "budget", "piggy_bank", "tags"),
    "rules": ("user_id", "rule_id", "row_contains", "created_at", "updated_at", "group_id", "title", "description",
              "order", "active", "stop_processing", "strict", "trigger_type", "trigger_value", "trigger_order",
              "trigger_active", "trigger_stop_processing", "action_type", "action_value", "action_order",
              "action_active", "action_stop_processing"),
    "tags": ("user_id", "tag_id", "created_at", "updated_at", "tag", "date", "description"),
    "transactions": ("user_id", "group_id", "journal_id", "created_at", "updated_at", "group_title", "type",
                     "currency_code", "amount", "foreign_currency_code", "foreign_amount", "primary_currency_code",
                     "pc_amount", "pc_foreign_amount", "description", "date", "source_name", "source_iban",
                     "source_type", "destination_name", "destination_iban", "destination_type", "reconciled",
                     "category", "budget", "bill", "tags", "notes", *META_FIELDS),
}


# ── PHP's values ───────────────────────────────────────────────────────────────────────────────────────────────────
class _Object(dict):
    """A JSON object json_decode() read without $assoc: a stdClass, which PHP cannot turn into a string."""


def _no_constant(name: str) -> Any:
    raise ValueError(f"{name} is not JSON")


def _json_int(text: str) -> int | float:
    value = int(text)
    return value if -INT_MAX - 1 <= value <= INT_MAX else float(text)  # PHP reads a longer integer as a float


def php_json(text: Any, assoc: bool) -> Any:
    """json_decode((string) text, assoc): NULL for text that is not JSON; an object is a dict (assoc) or an _Object."""
    try:
        return json.loads("" if text is None else str(text), parse_int=_json_int, parse_constant=_no_constant,
                          object_hook=None if assoc else _Object)
    except (ValueError, RecursionError):
        return None


def php_float(x: float) -> str:
    """(string) of a PHP float: 14 significant digits (php.ini precision), as 1.0E+20 or 1.0E-5 where PHP goes over to
    an exponent."""
    if math.isnan(x):
        return "NAN"
    if math.isinf(x):
        return "INF" if x > 0 else "-INF"
    if x == 0:
        return "-0" if math.copysign(1.0, x) < 0 else "0"
    text = format(x, ".14G")
    if "E" not in text:
        return text
    mantissa, exponent = text.split("E")
    if x == int(x) and abs(x) < 1e15:  # a 15-digit whole number ending in 5 is an exact tie, which zend_dtoa leaves to
        digits = str(abs(int(x)))      # its small-integer path: rounded to an even 14th digit, it keeps its zeros
        if digits[14] == "5" and int(digits[13]) % 2 == 0:  # (measured: 949224206215105.0 is 9.4922420621510E+14)
            mantissa = ("-" if x < 0 else "") + digits[0] + "." + digits[1:14]
    return f"{mantissa if '.' in mantissa else mantissa + '.0'}E{exponent[0]}{exponent[1:].lstrip('0') or '0'}"


def php_str(value: Any, in_csv: bool = False) -> str:
    """(string) of a value as PHP makes it. An array is "Array" inside fputcsv, where league/csv's Warning::cloak
    swallows the warning (in_csv), and Laravel's ErrorException anywhere else; an object (stdClass) is an Error."""
    if value is None or value is False:
        return ""
    if value is True:
        return "1"
    if isinstance(value, str):
        return value
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return php_float(value)
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, _Object):
        raise Permanent("Error: Object of class stdClass could not be converted to string")
    if isinstance(value, (list, dict)):
        if in_csv:
            return "Array"
        raise Permanent("ErrorException: Array to string conversion")
    return str(value)


def php_int(value: Any) -> int:
    """PHP's (int): a string's leading number (0 without one), truncated and held to 64 bits."""
    if value is None or isinstance(value, (list, dict)):
        return 0
    if isinstance(value, (bool, int)):
        return int(value)
    if isinstance(value, float):
        return int(value) if math.isfinite(value) and -INT_MAX - 1 <= value <= INT_MAX else 0
    match = LEADING_NUMBER.match(str(value))
    if match is None:
        return 0
    text = match.group(1)
    if text.lstrip("+-").isdigit():
        number = int(text)
    else:
        f = float(text)
        number = int(f) if math.isfinite(f) else (INT_MAX if f > 0 else -INT_MAX - 1)
    return max(-INT_MAX - 1, min(INT_MAX, number))


def _null(prop: str) -> Permanent:
    """The ErrorException Laravel makes of PHP's warning when the app reads a property of a missing related row."""
    return Permanent(f'ErrorException: Attempt to read property "{prop}" on null')


def _required(value: Any, method: str) -> Any:
    """The Error PHP throws when the app calls a method of a NULL date (->toAtomString(), ->format())."""
    if value is None:
        raise Permanent(f"Error: Call to a member function {method}() on null")
    return value


# ── the CSV ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _field(value: Any) -> str:
    """One field as League\\Csv\\Writer writes it: EscapeFormula#escapeField, then php_fputcsv."""
    if isinstance(value, str) and value[:1] in ESCAPE_START:
        value = "'" + value
    text = php_str(value, in_csv=True)
    if not ENCLOSE.search(text):
        return text
    out, escaped = ['"'], False
    for ch in text:  # a " right after a \ is not doubled: \ is fputcsv's escape character
        if ch == "\\":
            escaped = True
        elif not escaped and ch == '"':
            out.append('"')
        else:
            escaped = False
        out.append(ch)
    out.append('"')
    return "".join(out)


def write_csv(header: tuple[str, ...] | list[str], records: list[list[Any]]) -> bytes:
    return "".join(",".join(_field(v) for v in record) + "\n" for record in [list(header), *records]).encode("utf-8")


# ── times ──────────────────────────────────────────────────────────────────────────────────────────────────────────
@functools.lru_cache(maxsize=None)
def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        raise Permanent(f"InvalidTimeZoneException: unknown time zone {name!r}") from None


def _as_date(value: Any) -> dt.date:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return dt.date.fromisoformat(str(value)[:10])


def _offset(second: int, zone: ZoneInfo) -> int:
    return int(dt.datetime.fromtimestamp(second, zone).utcoffset().total_seconds())


def _period_start(second: int, zone: ZoneInfo) -> int | None:
    """The second the zone's period holding `second` began: its last change of offset, DST or name (timelib's
    transition), looked for up to 400 days back."""
    def state(s: int) -> tuple[Any, ...]:
        t = dt.datetime.fromtimestamp(s, zone)
        return t.utcoffset(), t.dst(), t.tzname()

    now = state(second)
    for days in range(1, 401):
        if state(second - days * 86400) != now:
            lo, hi = second - days * 86400, second - (days - 1) * 86400
            while hi - lo > 1:
                mid = (lo + hi) // 2
                lo, hi = (lo, mid) if state(mid) == now else (mid, hi)
            return hi
    return None


def _instant(wall: dt.datetime, zone: ZoneInfo) -> int:
    """The UTC second PHP's DateTime gives a wall time in `zone` (timelib's do_adjust_timezone): the wall time taken
    as UTC has offset c, the second c before it offset a; the offset is c when they agree or when the wall time falls
    in the change from c to a, else a. So a wall time a clock change skips moves forward, and one it repeats is the
    first west of UTC and the second east of it (matched against PHP at every change of 18 zones, 2015-2030)."""
    sse = (wall.replace(microsecond=0) - dt.datetime(1970, 1, 1)) // dt.timedelta(seconds=1)
    c = _offset(sse, zone)
    a = _offset(sse - c, zone)
    if c == a:
        return sse - c
    start = _period_start(sse - c, zone)
    return sse - (c if start is not None and start + c <= sse < start + a else a)


def _moment(value: Any, zone: str | None = None) -> dt.datetime | None:
    """A time stored without a zone (a timestamp or a date), read in `zone` (APP_TZ when None) and shown in APP_TZ, as
    Carbon::parse($value, $zone)->setTimezone() and Laravel's datetime cast make it."""
    if value is None:
        return None
    if isinstance(value, str):
        value = dt.datetime.fromisoformat(value) if len(value) > 10 else dt.date.fromisoformat(value)
    if not isinstance(value, dt.datetime):
        value = dt.datetime(value.year, value.month, value.day)
    return dt.datetime.fromtimestamp(_instant(value, _zone(zone or APP_TZ)), _zone(APP_TZ))


def atom(value: Any, zone: str | None = None) -> str | None:
    """Carbon#toAtomString() (Y-m-d\\TH:i:sP) of a stored time."""
    t = _moment(value, zone)
    if t is None:
        return None
    offset = int(t.utcoffset().total_seconds())
    sign, offset = "-" if offset < 0 else "+", abs(offset)
    return (f"{t.year:04d}-{t.month:02d}-{t.day:02d}T{t.hour:02d}:{t.minute:02d}:{t.second:02d}"
            f"{sign}{offset // 3600:02d}:{offset % 3600 // 60:02d}")


def day(value: Any, zone: str | None = None) -> str | None:
    """->format('Y-m-d') of a stored date."""
    t = _moment(value, zone)
    return None if t is None else f"{t.year:04d}-{t.month:02d}-{t.day:02d}"


def _stamps(row: dict[str, Any]) -> tuple[str, str]:
    """A model's ->created_at->toAtomString() and ->updated_at->toAtomString()."""
    return atom(_required(row["created_at"], "toAtomString")), atom(_required(row["updated_at"], "toAtomString"))


# ── Steam (app/Support/Steam.php) under bcscale(12) ───────────────────────────────────────────────────────────────
def _bc(value: Decimal, scale: int) -> str:
    """A bcmath result at `scale`: truncated toward zero, and without a sign when it is zero at that scale."""
    q = value.quantize(Decimal(1).scaleb(-scale), rounding=ROUND_DOWN, context=BC)
    return format(abs(q) if q == 0 else q, "f")


def _bc_sign(value: Decimal) -> int:
    """bccomp(value, '0') at scale 12."""
    q = value.quantize(Decimal("1e-12"), rounding=ROUND_DOWN, context=BC)
    return (q > 0) - (q < 0)


def bcround(number: str | None, precision: int) -> str:
    """Steam#bcround: half away from zero to `precision` places; a number without a point stays as it is."""
    if number is None or not number.strip():
        return "0"
    if "e" in number.lower():
        number = f"{float(number):.12f}"
    if "." not in number:
        return number
    half = Decimal(f"0.{'0' * precision}5")
    d = Decimal(number)
    return _bc(BC.add(d, half) if number[0] != "-" else BC.subtract(d, half), precision)


def negative(amount: str) -> str:
    """Steam#negative (its #floatalize only changes numbers written with E, which PostgreSQL never writes)."""
    if amount == "":
        return "0"
    d = Decimal(amount)
    return _bc(-d, 12) if _bc_sign(d) > 0 else amount


def positive(amount: str) -> str:
    """Steam#positive."""
    if amount == "":
        return "0"
    d = Decimal(amount)
    return _bc(-d, 12) if _bc_sign(d) < 0 else amount


def _rounded(amount: str | None, places: int | None, make_negative: bool) -> str | None:
    """ExportDataGenerator#exportTransactions: Steam::bcround(Steam::negative|positive(amount), places)."""
    if amount is None:
        return None
    if places is None:
        raise Permanent("TypeError: FireflyIII\\Support\\Steam::bcround(): Argument #2 ($precision) must be of type "
                        "int, null given")
    return bcround(negative(amount) if make_negative else positive(amount), places)


def clear_keep_newlines(text: str | None) -> str | None:
    """ConvertsDataTypes#clearStringKeepNewlines: control characters (a tab and a newline stay, a CR does not) and
    unusual spaces become spaces, a run of combining marks keeps its first two, and the ends are trimmed."""
    if text is None or text == "":
        return text
    out, marks = [], 0
    for ch in ODD.sub(" ", text):
        marks = marks + 1 if unicodedata.category(ch).startswith("M") else 0
        if marks <= 2:
            out.append(ch)
    return "".join(out).strip(" \t\n\r\x00\x0b")


# ── reading ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _rows_for(db: Any, sql: str, ids: list[int]) -> list[dict[str, Any]]:
    """The rows of a query over `= ANY(%s)` of ids; none without ids."""
    return db.query(sql, [ids]) if ids else []


def _user(db: Any, user_id: Any) -> dict[str, Any]:
    """The requesting user; ValidatesUserGroupTrait#validateUserGroup refuses one without an administration."""
    rows = db.query(f"SELECT id, email, user_group_id FROM {db.base}.users WHERE id = %s", [user_id])
    if not rows:
        raise Permanent("AuthenticationException: Unauthenticated.")
    if rows[0]["user_group_id"] is None:
        raise Permanent("AuthorizationException: The user has no access to this administration.")
    return rows[0]


def _meta_data(data: Any) -> str:
    """AccountMeta's data: (string) json_decode($value, true)."""
    return php_str(php_json(data, True))


def _iban(value: str | None) -> str | None:
    """Account's iban: trim(str_replace(' ', '', $value))."""
    return None if value is None else value.replace(" ", "").strip(" \t\n\r\x00\x0b")


# ── one export per kind ────────────────────────────────────────────────────────────────────────────────────────────
Records = list[list[Any]]


def _accounts(db: Any, row: dict[str, Any], user: dict[str, Any]) -> Records:
    """ExportDataGenerator#exportAccounts."""
    base = db.base
    accounts = db.query(f"SELECT a.id, a.created_at, a.updated_at, t.type, a.name, a.virtual_balance::text AS "
                        f"virtual_balance, a.iban, a.active FROM {base}.accounts a LEFT JOIN {base}.account_types t ON "
                        "t.id = a.account_type_id WHERE a.user_id = %s AND a.deleted_at IS NULL ORDER BY "
                        "a.active DESC, a.name ASC, a.account_type_id ASC, a.id ASC", [user["id"]])
    meta: dict[int, list[dict[str, Any]]] = {}
    for m in _rows_for(db, f"SELECT account_id, name, data FROM {base}.account_meta WHERE account_id = ANY(%s) "
                           "ORDER BY id", [a["id"] for a in accounts]):
        meta.setdefault(m["account_id"], []).append(m)
    codes = {c["id"]: c["code"] for c in db.query(f"SELECT id, code FROM {base}.transaction_currencies WHERE "
                                                  "deleted_at IS NULL")} if accounts else {}

    def value(account: dict[str, Any], name: str) -> str | None:  # AccountRepository#getMetaValue
        found = [m for m in meta.get(account["id"], []) if m["name"].translate(ASCII_LOWER) == name]
        return _meta_data(found[0]["data"]) if len(found) == 1 else None

    records = []
    for a in accounts:
        if a["type"] is None:
            raise _null("type")
        code = None
        if a["type"] in CURRENCY_TYPES:  # AccountRepository#getAccountCurrency
            currency_id = php_int(value(a, "currency_id"))
            if currency_id > 0:
                if currency_id not in codes:
                    raise Permanent(f"FireflyException: Could not find a transaction currency with ID #{currency_id} "
                                    "in FireflyIII\\Support\\Amount::getTransactionCurrencyById")
                code = codes[currency_id]
        created, updated = _stamps(a)
        number = next((m for m in meta.get(a["id"], []) if m["name"] == "account_number"), None)  # #accountNumber
        records.append([user["id"], a["id"], created, updated, a["type"], a["name"], php_str(a["virtual_balance"]),
                        _iban(a["iban"]), "" if number is None else _meta_data(number["data"]), a["active"], code,
                        value(a, "account_role"), value(a, "cc_type"), value(a, "cc_monthly_payment_date"),
                        value(a, "include_net_worth"), value(a, "interest"), value(a, "interest_period")])
    return records


def _bills(db: Any, row: dict[str, Any], user: dict[str, Any]) -> Records:
    """ExportDataGenerator#exportBills over BillRepository#getBills."""
    base, records = db.base, []
    for r in db.query(f"SELECT b.id, b.created_at, b.updated_at, c.code AS currency_code, b.name, b.amount_min::text "
                      "AS amount_min, b.amount_max::text AS amount_max, b.date, b.date_tz, b.repeat_freq, b.skip, "
                      f"b.active FROM {base}.bills b LEFT JOIN {base}.transaction_currencies c ON c.id = "
                      "b.transaction_currency_id AND c.deleted_at IS NULL WHERE b.user_id = %s AND b.deleted_at IS "
                      'NULL ORDER BY b."order" ASC, b.active DESC, b.name ASC, b.id ASC', [user["id"]]):
        created, updated = _stamps(r)
        if r["currency_code"] is None:
            raise _null("code")
        records.append([user["id"], r["id"], created, updated, r["currency_code"], r["name"], r["amount_min"],
                        r["amount_max"], day(_required(r["date"], "format"), r["date_tz"]), r["repeat_freq"],
                        r["skip"], r["active"]])
    return records


def _budgets(db: Any, row: dict[str, Any], user: dict[str, Any]) -> Records:
    """ExportDataGenerator#exportBudgets: BudgetRepository#getBudgets, then BudgetLimitRepository#getBudgetLimits of
    each."""
    base, records = db.base, []
    for r in db.query('SELECT b.id, b.name, b.active, b."order", l.start_date, l.start_date_tz, l.end_date, '
                      f"l.end_date_tz, c.code AS currency_code, l.amount::text AS amount FROM {base}.budgets b JOIN "
                      f"{base}.budget_limits l ON l.budget_id = b.id LEFT JOIN {base}.transaction_currencies c ON "
                      "c.id = l.transaction_currency_id AND c.deleted_at IS NULL WHERE b.user_id = %s AND b.deleted_at "
                      'IS NULL ORDER BY b."order" ASC, b.name ASC, b.id ASC, l.start_date DESC, l.id ASC',
                      [user["id"]]):
        start = day(_required(r["start_date"], "format"), r["start_date_tz"])
        end = day(_required(r["end_date"], "format"), r["end_date_tz"])
        if r["currency_code"] is None:
            raise _null("code")
        records.append([user["id"], r["id"], r["name"], r["active"], r["order"], start, end, r["currency_code"],
                        r["amount"]])
    return records


def _categories(db: Any, row: dict[str, Any], user: dict[str, Any]) -> Records:
    """ExportDataGenerator#exportCategories over CategoryRepository#getCategories."""
    rows = db.query(f"SELECT id, created_at, updated_at, name FROM {db.base}.categories WHERE user_id = %s AND "
                    "deleted_at IS NULL ORDER BY name ASC, id ASC", [user["id"]])
    return [[user["id"], r["id"], *_stamps(r), r["name"]] for r in rows]


def _piggy_banks(db: Any, row: dict[str, Any], user: dict[str, Any]) -> Records:
    """ExportDataGenerator#exportPiggies over PiggyBankRepository#getPiggyBanks: its first piggy bank throws."""
    base = db.base
    rows = db.query(f"SELECT count(DISTINCT p.id) AS n FROM {base}.piggy_banks p LEFT JOIN {base}.account_piggy_bank "
                    f"ap ON ap.piggy_bank_id = p.id LEFT JOIN {base}.accounts a ON a.id = ap.account_id WHERE "
                    "a.user_id = %s AND p.deleted_at IS NULL", [user["id"]])
    if rows and rows[0]["n"]:
        raise Permanent("FireflyException: [b] Piggy bank repetitions are EOL.")
    return []


def _tags_of(meta: list[dict[str, Any]]) -> list[Any] | dict[str, Any]:
    """RecurringRepository#getTags: the last tags meta that is not empty, through json_decode(..., true, 512,
    JSON_THROW_ON_ERROR); its declared return type is array."""
    tags: Any = []
    for m in meta:
        if m["name"] == "tags" and m["value"] != "":
            try:
                tags = json.loads(m["value"], parse_int=_json_int, parse_constant=_no_constant)
            except (ValueError, RecursionError):
                raise Permanent("JsonException: Syntax error") from None
    if not isinstance(tags, (list, dict)):
        kind = {str: "string", int: "int", float: "float", bool: "bool"}.get(type(tags), "null")
        raise Permanent("TypeError: FireflyIII\\Repositories\\Recurring\\RecurringRepository::getTags(): Return value "
                        f"must be of type array, {kind} returned")
    return tags


def _recurring(db: Any, row: dict[str, Any], user: dict[str, Any]) -> Records:
    """ExportDataGenerator#exportRecurring over RecurringRepository#get."""
    base, uid = db.base, user["id"]
    recurrences = db.query(f"SELECT r.id, r.created_at, r.updated_at, t.type, r.title, r.description, r.first_date, "
                           "r.first_date_tz, r.repeat_until, r.repeat_until_tz, r.latest_date, r.latest_date_tz, "
                           f"r.repetitions, r.apply_rules, r.active FROM {base}.recurrences r LEFT JOIN "
                           f"{base}.transaction_types t ON t.id = r.transaction_type_id AND t.deleted_at IS NULL WHERE "
                           "r.user_id = %s AND r.deleted_at IS NULL ORDER BY r.active DESC, r.transaction_type_id ASC, "
                           "r.title ASC, r.id ASC", [uid])
    ids = [r["id"] for r in recurrences]
    repetitions: dict[int, list[dict[str, Any]]] = {}
    for p in _rows_for(db, "SELECT recurrence_id, repetition_type, repetition_moment, repetition_skip, weekend FROM "
                           f"{base}.recurrences_repetitions WHERE recurrence_id = ANY(%s) AND deleted_at IS NULL "
                           "ORDER BY id", ids):
        repetitions.setdefault(p["recurrence_id"], []).append(p)
    transactions: dict[int, list[dict[str, Any]]] = {}
    for t in _rows_for(db, "SELECT rt.id, rt.recurrence_id, c.code AS currency_code, fc.code AS foreign_currency_code, "
                           "sa.id AS source_id, sa.name AS source_name, sat.type AS source_type, da.id AS "
                           "destination_id, da.name AS destination_name, dat.type AS destination_type, rt.amount::text "
                           f"AS amount, rt.foreign_amount::text AS foreign_amount FROM {base}.recurrences_transactions "
                           f"rt LEFT JOIN {base}.transaction_currencies c ON c.id = rt.transaction_currency_id AND "
                           f"c.deleted_at IS NULL LEFT JOIN {base}.transaction_currencies fc ON fc.id = "
                           f"rt.foreign_currency_id AND fc.deleted_at IS NULL LEFT JOIN {base}.accounts sa ON sa.id = "
                           f"rt.source_id AND sa.deleted_at IS NULL LEFT JOIN {base}.account_types sat ON sat.id = "
                           f"sa.account_type_id LEFT JOIN {base}.accounts da ON da.id = rt.destination_id AND "
                           f"da.deleted_at IS NULL LEFT JOIN {base}.account_types dat ON dat.id = da.account_type_id "
                           "WHERE rt.recurrence_id = ANY(%s) AND rt.deleted_at IS NULL ORDER BY rt.id", ids):
        transactions.setdefault(t["recurrence_id"], []).append(t)
    meta: dict[int, list[dict[str, Any]]] = {}
    for m in _rows_for(db, f"SELECT rt_id, name, value FROM {base}.rt_meta WHERE rt_id = ANY(%s) AND deleted_at IS "
                           "NULL ORDER BY id", [t["id"] for ts in transactions.values() for t in ts]):
        meta.setdefault(m["rt_id"], []).append(m)

    records = []
    for r in recurrences:
        created, updated = _stamps(r)
        if r["type"] is None:
            raise _null("type")
        records.append([uid, r["id"], "recurrence", created, updated, r["type"], r["title"], r["description"],
                        day(r["first_date"], r["first_date_tz"]), day(r["repeat_until"], r["repeat_until_tz"]),
                        day(r["latest_date"], r["latest_date_tz"]), r["repetitions"], r["apply_rules"], r["active"]])
        for p in repetitions.get(r["id"], []):
            records.append([uid, r["id"], "repetition", *[None] * 11, p["repetition_type"], p["repetition_moment"],
                            php_int(p["repetition_skip"]), php_int(p["weekend"])])
        for t in transactions.get(r["id"], []):
            m = meta.get(t["id"], [])  # #getCategoryName and #getBudget keep the last row, #getPiggyBank the first
            category = next((str(x["value"]) for x in reversed(m) if x["name"] == "category_name"), "")
            budget = next((php_int(x["value"]) for x in reversed(m) if x["name"] == "budget_id"), 0)
            piggy_bank = next((php_int(x["value"]) for x in m if x["name"] == "piggy_bank_id"), None)
            tags = _tags_of(m)
            if t["currency_code"] is None:
                raise _null("code")
            for account, kind in (("source_id", "source_type"), ("destination_id", "destination_type")):
                if t[account] is None:
                    raise _null("name")
                if t[kind] is None:
                    raise _null("type")
            joined = ",".join(php_str(v) for v in (tags.values() if isinstance(tags, dict) else tags))
            records.append([uid, r["id"], "transaction", *[None] * 15, t["currency_code"], t["foreign_currency_code"],
                            t["source_name"], t["source_type"], t["destination_name"], t["destination_type"],
                            t["amount"], php_str(t["foreign_amount"]), category or None, budget or None, piggy_bank,
                            joined])
    return records


def _rules(db: Any, row: dict[str, Any], user: dict[str, Any]) -> Records:
    """ExportDataGenerator#exportRules over RuleRepository#getAll, which orders nothing."""
    base, uid = db.base, user["id"]
    rules = db.query("SELECT r.id, r.created_at, r.updated_at, g.id AS group_id, g.title AS group_title, r.title, "
                     f'r.description, r."order", r.active, r.stop_processing, r.strict FROM {base}.rules r LEFT JOIN '
                     f"{base}.rule_groups g ON g.id = r.rule_group_id AND g.deleted_at IS NULL WHERE r.user_id = "
                     "%s AND r.deleted_at IS NULL ORDER BY r.id", [uid])
    ids = [r["id"] for r in rules]
    triggers: dict[int, list[dict[str, Any]]] = {}
    for t in _rows_for(db, 'SELECT rule_id, trigger_type, trigger_value, "order", active, stop_processing FROM '
                           f"{base}.rule_triggers WHERE rule_id = ANY(%s) ORDER BY id", ids):
        triggers.setdefault(t["rule_id"], []).append(t)
    actions: dict[int, list[dict[str, Any]]] = {}
    for a in _rows_for(db, 'SELECT rule_id, action_type, action_value, "order", active, stop_processing FROM '
                           f"{base}.rule_actions WHERE rule_id = ANY(%s) ORDER BY id", ids):
        actions.setdefault(a["rule_id"], []).append(a)
    records = []
    for r in rules:
        created, updated = _stamps(r)
        if r["group_id"] is None:
            raise _null("id")
        records.append([uid, r["id"], "rule", created, updated, r["group_id"], r["group_title"], r["title"],
                        r["description"], r["order"], r["active"], r["stop_processing"], r["strict"], *[None] * 9])
        for t in triggers.get(r["id"], []):
            records.append([uid, r["id"], "trigger", *[None] * 9, t["trigger_type"], t["trigger_value"], t["order"],
                            t["active"], t["stop_processing"], *[None] * 5])
        for a in actions.get(r["id"], []):
            records.append([uid, r["id"], "action", *[None] * 14, a["action_type"], a["action_value"], a["order"],
                            a["active"], a["stop_processing"]])
    return records


def _tags(db: Any, row: dict[str, Any], user: dict[str, Any]) -> Records:
    """ExportDataGenerator#exportTags over TagRepository#get."""
    rows = db.query(f"SELECT id, created_at, updated_at, tag, date, date_tz, description FROM {db.base}.tags WHERE "
                    "user_id = %s AND deleted_at IS NULL ORDER BY tag ASC, id ASC", [user["id"]])
    return [[user["id"], r["id"], *_stamps(r), r["tag"], day(r["date"], r["date_tz"]), r["description"]] for r in rows]


def _year_before(d: dt.date) -> dt.date:
    """Carbon's subYear(), which lets the month overflow: 29 February goes to 1 March."""
    try:
        return d.replace(year=d.year - 1)
    except ValueError:
        return dt.date(d.year - 1, 3, 1)


def export_range(db: Any, row: dict[str, Any]) -> tuple[dt.date, dt.date]:
    """ExportRequest#getAll's start and end (for NULL, a year before and the day in the app's zone when the export was
    asked, its created_at), as TimeCollection#setRange takes them: swapped when end comes before start."""
    asked = _as_date(row["created_at"]) if row.get("created_at") else now_local(db).date()
    start = _as_date(row["start"]) if row.get("start") else _year_before(asked)
    end = _as_date(row["end"]) if row.get("end") else asked
    return (end, start) if end < start else (start, end)


def _account_ids(value: Any) -> list[int]:
    """ExportRequest#getAll's parts of the accounts parameter, each cast with PHP's (int), zeros dropped: here a JSON
    list (a comma-separated string, as the app's request has it, is split the same way)."""
    if isinstance(value, str):
        parsed = php_json(value, True)
        value = value if parsed is None else parsed
    if isinstance(value, str):
        value = value.split(",")
    elif not isinstance(value, list):
        value = [] if value is None else [value]
    return [n for n in (php_int(v) for v in value) if n != 0]


def asset_accounts(db: Any, user: dict[str, Any], value: Any) -> list[int]:
    """ExportRequest#getAll: the ids that are the user's asset accounts (AccountRepository#find), in their order."""
    wanted = _account_ids(value)
    if not wanted:
        return []
    found = {r["id"]: r["type"] for r in db.query(
        f"SELECT a.id, t.type FROM {db.base}.accounts a LEFT JOIN {db.base}.account_types t ON t.id = "
        "a.account_type_id WHERE a.user_id = %s AND a.deleted_at IS NULL AND a.id = ANY(%s)",
        [user["id"], sorted(set(wanted))])}
    keep = []
    for n in wanted:
        if n in found:
            if found[n] is None:
                raise _null("type")
            if found[n] == ASSET:
                keep.append(n)
    return keep


def primary_currency(db: Any, user: dict[str, Any]) -> dict[str, Any]:
    """Amount#getPrimaryCurrencyByUserGroup: the administration's default currency, else #getSystemCurrency (EUR)."""
    rows = db.query(f"SELECT c.code, c.decimal_places FROM {db.base}.transaction_currency_user_group g JOIN "
                    f"{db.base}.transaction_currencies c ON c.id = g.transaction_currency_id WHERE g.user_group_id = "
                    "%s AND g.group_default AND c.deleted_at IS NULL ORDER BY g.id LIMIT 1", [user["user_group_id"]])
    rows = rows or db.query(f"SELECT code, decimal_places FROM {db.base}.transaction_currencies WHERE deleted_at IS "
                            "NULL AND code = %s ORDER BY id LIMIT 1", ["EUR"])
    if not rows:
        raise Permanent("TypeError: FireflyIII\\Support\\Amount::getSystemCurrency(): Return value must be of type "
                        "FireflyIII\\Models\\TransactionCurrency, null returned")
    return rows[0]


def _transactions(db: Any, row: dict[str, Any], user: dict[str, Any]) -> Records:
    """ExportDataGenerator#exportTransactions over GroupCollector#getExtractedJournals."""
    base = db.base
    start, end = export_range(db, row)
    accounts = asset_accounts(db, user, row.get("account_ids"))
    primary = primary_currency(db, user)
    params: list[Any] = [NOTE_OF_JOURNAL, user["id"], dt.datetime.combine(start, dt.time(0, 0, 0)),
                         dt.datetime.combine(end, dt.time(23, 59, 59))]
    only = ""
    if accounts:  # AccountCollection#setAccounts
        only, params = " AND (src.account_id = ANY(%s) OR dst.account_id = ANY(%s))", [*params, accounts, accounts]
    rows = db.query(
        "SELECT tg.id AS transaction_group_id, tg.user_id, tg.created_at, tg.updated_at, tg.title AS "
        "transaction_group_title, tj.id AS transaction_journal_id, tj.description, tj.date, tj.date_tz, tt.type AS "
        "transaction_type_type, src.reconciled, src.amount::text AS amount, src.native_amount::text AS pc_amount, "
        "cur.code AS currency_code, cur.decimal_places AS currency_decimal_places, src.foreign_amount::text AS "
        "foreign_amount, src.native_foreign_amount::text AS pc_foreign_amount, fcur.code AS foreign_currency_code, "
        "fcur.decimal_places AS foreign_currency_decimal_places, sa.name AS source_account_name, sa.iban AS "
        "source_account_iban, sat.type AS source_account_type, da.name AS destination_account_name, da.iban AS "
        "destination_account_iban, dat.type AS destination_account_type, c.name AS category_name, bu.name AS "
        "budget_name, bi.name AS bill_name, t.id AS tag_id, t.tag AS tag_name, n.text AS notes "
        f"FROM {base}.transaction_journals tj "
        f"LEFT JOIN {base}.transaction_groups tg ON tj.transaction_group_id = tg.id "
        f"LEFT JOIN {base}.transactions src ON src.transaction_journal_id = tj.id AND src.amount < 0 "
        f"LEFT JOIN {base}.transactions dst ON dst.transaction_journal_id = tj.id AND dst.amount > 0 "
        f"LEFT JOIN {base}.transaction_types tt ON tt.id = tj.transaction_type_id "
        f"LEFT JOIN {base}.transaction_currencies cur ON cur.id = src.transaction_currency_id "
        f"LEFT JOIN {base}.transaction_currencies fcur ON fcur.id = src.foreign_currency_id "
        f"LEFT JOIN {base}.accounts sa ON sa.id = src.account_id "
        f"LEFT JOIN {base}.account_types sat ON sat.id = sa.account_type_id "
        f"LEFT JOIN {base}.accounts da ON da.id = dst.account_id "
        f"LEFT JOIN {base}.account_types dat ON dat.id = da.account_type_id "
        f"LEFT JOIN {base}.category_transaction_journal ctj ON ctj.transaction_journal_id = tj.id "
        f"LEFT JOIN {base}.categories c ON ctj.category_id = c.id "
        f"LEFT JOIN {base}.bills bi ON bi.id = tj.bill_id "
        f"LEFT JOIN {base}.budget_transaction_journal btj ON btj.transaction_journal_id = tj.id "
        f"LEFT JOIN {base}.budgets bu ON btj.budget_id = bu.id "
        f"LEFT JOIN {base}.tag_transaction_journal ttj ON ttj.transaction_journal_id = tj.id "
        f"LEFT JOIN {base}.tags t ON ttj.tag_id = t.id "
        f"LEFT JOIN {base}.notes n ON n.noteable_id = tj.id AND n.noteable_type = %s AND n.deleted_at IS NULL "
        "WHERE tj.user_id = %s AND tj.deleted_at IS NULL AND tg.deleted_at IS NULL AND src.deleted_at IS NULL "
        "AND tg.id IS NOT NULL AND dst.deleted_at IS NULL AND tj.date >= %s AND tj.date <= %s" + only +
        ' ORDER BY tj.date DESC, tj."order" ASC, tj.id DESC, tj.description DESC, src.amount DESC, ttj.id, n.id, '
        "ctj.id, btj.id", params)

    groups: dict[int, dict[int, dict[str, Any]]] = {}  # GroupCollector#parseArray: journals gathered by group
    for r in rows:
        journals = groups.setdefault(r["transaction_group_id"], {})
        journal = journals.get(r["transaction_journal_id"])
        if journal is None:  # #parseAugmentedJournal
            journal = journals[r["transaction_journal_id"]] = {**r, "tags": {}}
            if r["tag_id"] is not None:
                journal["tags"][r["tag_id"]] = r["tag_name"]
        else:  # #mergeTags: a later row of the journal adds its tag, a missing one as tag 0
            journal["tags"][php_int(r["tag_id"])] = r["tag_name"]
    for group_id, journals in groups.items():  # #parseSums
        if any(j["amount"] is None for j in journals.values()):
            raise Permanent(f"FireflyException: Amount is NULL for a transaction in group #{group_id}, please "
                            "investigate.")
    extracted = [j for journals in groups.values() for j in journals.values()]

    ids = [j["transaction_journal_id"] for j in extracted]
    found = db.query(f"SELECT transaction_journal_id, name, data FROM {base}.journal_meta WHERE transaction_journal_id "
                     "= ANY(%s) AND name = ANY(%s) AND deleted_at IS NULL ORDER BY id", [ids, list(META_FIELDS)]) \
        if ids else []
    meta: dict[int, dict[str, Any]] = {}  # TransactionGroupRepository#getMetaFields: a later row of a name wins
    for m in found:
        meta.setdefault(m["transaction_journal_id"], {})[m["name"]] = php_json(m["data"], False)

    now = now_local(db) if any(j["created_at"] is None or j["updated_at"] is None for j in extracted) else None
    records = []
    for j in extracted:
        kind = j["transaction_type_type"]
        down = kind == WITHDRAWAL or (kind == OPENING_BALANCE and j["source_account_type"] == ASSET)
        values = meta.get(j["transaction_journal_id"], {})
        records.append([
            j["user_id"], j["transaction_group_id"], j["transaction_journal_id"],
            atom(j["created_at"] or now), atom(j["updated_at"] or now),  # new Carbon(NULL) is the current time
            j["transaction_group_title"], kind, j["currency_code"],
            _rounded(j["amount"], j["currency_decimal_places"], down), j["foreign_currency_code"],
            _rounded(j["foreign_amount"], j["foreign_currency_decimal_places"], down), primary["code"],
            _rounded(j["pc_amount"], primary["decimal_places"], down),
            _rounded(j["pc_foreign_amount"], primary["decimal_places"], down),
            j["description"], atom(j["date"], j["date_tz"]), j["source_account_name"], j["source_account_iban"],
            j["source_account_type"], j["destination_account_name"], j["destination_account_iban"],
            j["destination_account_type"], php_int(j["reconciled"]) == 1, j["category_name"], j["budget_name"],
            j["bill_name"], ",".join(php_str(name) for name in j["tags"].values()), clear_keep_newlines(j["notes"]),
            *[values.get(name) for name in WRITTEN_META],
        ])
    return records


EXPORTS: dict[str, Callable[[Any, dict[str, Any], dict[str, Any]], Records]] = {
    "accounts": _accounts, "bills": _bills, "budgets": _budgets, "categories": _categories,
    "piggy_banks": _piggy_banks, "recurring": _recurring, "rules": _rules, "tags": _tags,
    "transactions": _transactions,
}


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    kind = row.get("kind")
    export = EXPORTS.get(kind) if isinstance(kind, str) else None
    if export is None:
        raise Permanent(f"NotFoundHttpException: the app has no export of kind {kind!r} (routes/api.php "
                        f"v1/data/export: {', '.join(EXPORTS)})")
    user = _user(db, row.get("user_id"))
    records = export(db, row, user)
    return {"columns": {"file": write_csv(HEADERS[kind], records), "finished_at": now_local(db)}}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return {"error": reason[:2000]}
