"""Tests of export_data (../server/export_data.py) without a database: a stand-in `db` answers each query, and each CSV
is checked against what app/Support/Export/ExportDataGenerator.php (Firefly III 6.7.9) writes for the same rows. A value
marked "measured" was printed by PHP 8.6.0 running the same code (the app's image runs PHP 8.5.12), with the release's
bcscale(12). Standard library only:

    python3 -m unittest discover -s experiments/shared/app_builder/apps/fireflyiii/tests -p 'test_export_data.py' -v
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve()
SERVER = HERE.parents[1] / "server"
sys.path.insert(0, str(SERVER))
sys.path.append(str(HERE.parents[4]))  # experiments/shared: the worker's package, so the body takes its Permanent
from exoapp import server_worker  # noqa: E402
import export_data as ED  # noqa: E402

NOW = dt.datetime(2026, 11, 24, 18, 30, 0)
USER = {"id": 1, "email": "user@example.invalid", "user_group_id": 1}
EUR = {"code": "EUR", "decimal_places": 2}
LA = mock.patch.object(ED, "APP_TZ", "America/Los_Angeles")  # as pg_env.py starts the app, whatever FIREFLY_TZ says


def setUpModule():  # noqa: N802
    LA.start()


def tearDownModule():  # noqa: N802
    LA.stop()


class FakeDb:
    """Answers a query by the first (substring, rows) whose substring the SQL holds; records what was asked. The user
    is USER unless an answer names public.users first."""
    base = "public"

    def __init__(self, answers):
        self.answers, self.asked = [*answers, ("FROM public.users", [USER])], []

    def query(self, sql, params=None):
        self.asked.append((sql, params))
        if "exoapp.now()" in sql:
            return [{"now": NOW}]
        for part, rows in self.answers:
            if part in sql:
                return rows(params) if callable(rows) else rows
        return []

    def sql(self, part):
        [(sql, params)] = [a for a in self.asked if part in a[0]]
        return sql, params


def export(kind, answers, **row):
    """The CSV the body writes for a row of exports (created at NOW by user 1), as text."""
    db = FakeDb(answers)
    out = ED.run({"id": 9, "created_at": NOW, "user_id": 1, "kind": kind, "start": None, "end": None,
                  "account_ids": [], "file": None, "finished_at": None, "error": None, **row}, db)
    assert set(out) == {"columns"} and out["columns"]["finished_at"] == NOW, out
    return out["columns"]["file"].decode("utf-8")


def fails(case, kind, answers, message, **row):
    with case.assertRaises(server_worker.Permanent) as caught:
        export(kind, answers, **row)
    case.assertEqual(str(caught.exception), message)


def records(text):
    return list(csv.reader(io.StringIO(text)))


def stamp(day):
    return f"{day}T10:00:00-08:00"


def stamped(**row):
    """A row whose created_at and updated_at are 10:00 on 2026-01-05."""
    return {"created_at": dt.datetime(2026, 1, 5, 10, 0), "updated_at": dt.datetime(2026, 1, 5, 10, 0), **row}


class Values(unittest.TestCase):
    def test_a_field_is_escaped_and_enclosed_as_league_csv_writes_it(self):
        # measured: EscapeFormula's formatter, then fputcsv($s, $row, ',', '"', '\\', "\n") inside Warning::cloak. A
        # space encloses ("b c"), a " after a \ is not doubled, an int is never escaped, an array is "Array"
        got = ED.write_csv(("a", "b c"), [["-1.5", -5, True, False, None, 'q"x', 'b\\"q', "t\tx", "=SUM(A1)", "",
                                           1.5, ["x"], "end\\", '\\\\"x']])
        self.assertEqual(got, b'a,"b c"\n\'-1.5,-5,1,,,"q""x","b\\"q","t\tx",\'=SUM(A1),,1.5,Array,"end\\","\\\\"x"\n')

    def test_values_become_strings_and_integers_as_php_makes_them(self):
        floats = [(1e20, "1.0E+20"), (1e14, "1.0E+14"), (1e13, "10000000000000"), (0.0001, "0.0001"),
                  (0.00001, "1.0E-5"), (-0.0, "-0"), (0.1 + 0.2, "0.3"), (123456789012345.0, "1.2345678901234E+14"),
                  (1.0, "1"), (2.5e-5, "2.5E-5"), (1.2345678901234567, "1.2345678901235"), (float("inf"), "INF"),
                  (949224206215105.0, "9.4922420621510E+14"), (712403556093401.0, "7.124035560934E+14")]
        for x, want in floats:  # measured: (string) $x with precision 14
            self.assertEqual(ED.php_float(x), want, x)
        ints = [("12abc", 12), (" 12", 12), ("1e3", 1000), ("1.9", 1), ("abc", 0), ("9999999999999999999", 2 ** 63 - 1),
                ("-3", -3), ("", 0), ("12 ", 12), ("0x1A", 0), ("+7", 7), (".5", 0)]
        for text, want in ints:  # measured: (int) $text
            self.assertEqual(ED.php_int(text), want, text)
        self.assertEqual(ED.php_json("12345678901234567890", False), 1.2345678901234567e19)  # measured: a float
        self.assertIsNone(ED.php_json("nope", True))
        self.assertEqual(ED.php_str(ED.php_json("true", True)), "1")
        with self.assertRaises(server_worker.Permanent):  # (string) of an array outside fputcsv: ErrorException
            ED.php_str(ED.php_json("[1]", True))

    def test_amounts_round_half_away_from_zero_under_bcscale_12(self):
        cases = [("12.345000000000", 2, "12.35"), ("12.344999999999", 2, "12.34"), ("-12.345000000000", 2, "-12.35"),
                 ("-0.001000000000", 2, "0.00"), ("0.000000000000", 2, "0.00"), ("12", 2, "12"),
                 ("1234.500000000000", 0, "1235"), ("-1234.500000000000", 0, "-1235"), ("0.004999999999", 2, "0.00")]
        for number, places, want in cases:  # measured: Steam#bcround's body
            self.assertEqual(ED.bcround(number, places), want, (number, places))
        self.assertEqual(ED.negative("12.34"), "-12.340000000000")  # measured: bcmul('12.34', '-1') at scale 12
        self.assertEqual(ED.negative("-12.340000000000"), "-12.340000000000")
        self.assertEqual(ED.positive("-12.340000000000"), "12.340000000000")
        self.assertEqual(ED.negative("0.0000000000001"), "0.0000000000001")  # measured: bccomp sees 0 at scale 12

    def test_times_are_read_in_their_zone_and_shown_in_the_apps(self):
        # measured with DateTime: an hour the clock skips moves forward; an hour it repeats is the first west of UTC
        # (Los Angeles) and the second east of it (02:30 in Amsterdam on 25 October is 02:30+01:00); midnight in
        # Amsterdam is the afternoon before in the app's zone
        self.assertEqual(ED.atom(dt.datetime(2026, 3, 8, 2, 30)), "2026-03-08T03:30:00-07:00")
        self.assertEqual(ED.atom(dt.datetime(2026, 11, 1, 1, 30)), "2026-11-01T01:30:00-07:00")
        self.assertEqual(ED.atom(dt.datetime(2026, 10, 25, 2, 30), "Europe/Amsterdam"), "2026-10-24T18:30:00-07:00")
        self.assertEqual(ED.atom(dt.datetime(2026, 3, 29, 2, 30), "Europe/Amsterdam"), "2026-03-28T18:30:00-07:00")
        self.assertEqual(ED.atom(NOW), "2026-11-24T18:30:00-08:00")
        self.assertEqual(ED.atom(dt.date(2026, 11, 24), "Europe/Amsterdam"), "2026-11-23T15:00:00-08:00")
        self.assertEqual(ED.day(dt.date(2026, 11, 24), "Europe/Amsterdam"), "2026-11-23")
        with self.assertRaises(server_worker.Permanent):
            ED.atom(NOW, "Not/A_Zone")

    def test_notes_are_cleaned_as_clear_string_keep_newlines_cleans_them(self):
        # a CR, a no-break space and a control character become spaces; a tab and a newline stay inside, the ends go
        self.assertEqual(ED.clear_keep_newlines(f"  line 1\r\nline{chr(0xA0)}2\t\x01 "), "line 1 \nline 2")
        marks = "".join(chr(c) for c in (0x301, 0x302, 0x303, 0x304))
        self.assertEqual(ED.clear_keep_newlines(f"e{marks}x"), f"e{marks[:2]}x")  # measured: preg_replace's result
        self.assertIsNone(ED.clear_keep_newlines(None))


class Accounts(unittest.TestCase):
    ROWS = [stamped(id=3, type="Asset account", name="Main checking", virtual_balance="-100.000000000000",
                    iban="NL02 ABNA 0123 4567 89", active=True),
            stamped(id=5, type="Expense account", name="Shop", virtual_balance=None, iban=None, active=False)]
    META = [{"account_id": 3, "name": "account_role", "data": '"defaultAsset"'},
            {"account_id": 3, "name": "currency_id", "data": '"1"'},
            {"account_id": 3, "name": "account_number", "data": '"123"'},
            {"account_id": 3, "name": "include_net_worth", "data": "true"},
            {"account_id": 5, "name": "currency_id", "data": '"1"'}]

    def answers(self, currencies=({"id": 1, "code": "EUR"},)):
        return [("ORDER BY a.active DESC", self.ROWS), ("FROM public.account_meta", self.META),
                ("FROM public.transaction_currencies WHERE deleted_at IS NULL", list(currencies))]

    def test_the_header_and_a_row_per_account(self):
        lines = export("accounts", self.answers()).split("\n")
        self.assertEqual(lines[0], "user_id,account_id,created_at,updated_at,type,name,virtual_balance,iban,number,"
                                   "active,currency_code,role,cc_type,cc_payment_date,in_net_worth,interest,"
                                   "interest_period")
        # the type and name hold a space, so fputcsv encloses them; the negative balance gets EscapeFormula's '; the
        # IBAN loses its spaces (Account#iban); the JSON true of include_net_worth is "1" (AccountMeta#data)
        self.assertEqual(lines[1], f'1,3,{stamp("2026-01-05")},{stamp("2026-01-05")},"Asset account","Main checking",'
                                   "'-100.000000000000,NL02ABNA0123456789,123,1,EUR,defaultAsset,,,1,,")
        # an expense account has no currency (valid_currency_account_types); a NULL balance is ""
        # (Account#virtualBalance)
        self.assertEqual(lines[2], f'1,5,{stamp("2026-01-05")},{stamp("2026-01-05")},"Expense account",Shop' + "," * 11)
        self.assertEqual(lines[3:], [""])

    def test_the_order_is_the_repositorys_and_a_missing_currency_fails_as_the_app_does(self):
        db = FakeDb(self.answers())
        ED.run({"id": 9, "created_at": NOW, "user_id": 1, "kind": "accounts"}, db)
        sql, params = db.sql("ORDER BY a.active DESC")
        self.assertIn("ORDER BY a.active DESC, a.name ASC, a.account_type_id ASC, a.id ASC", sql)  # #getAccountsByType
        self.assertEqual(params, [1])
        fails(self, "accounts", self.answers(currencies=()), "FireflyException: Could not find a transaction currency "
              "with ID #1 in FireflyIII\\Support\\Amount::getTransactionCurrencyById")


class Bills(unittest.TestCase):
    ROW = stamped(id=2, currency_code="EUR", name="Rent, flat", amount_min="10.000000000000",
                  amount_max="12.500000000000", date=dt.date(2026, 11, 24), date_tz="Europe/Amsterdam",
                  repeat_freq="monthly", skip=0, active=True)

    def test_the_header_and_a_row(self):
        lines = export("bills", [("FROM public.bills", [self.ROW])]).split("\n")
        self.assertEqual(lines[0], "user_id,bill_id,created_at,updated_at,currency_code,name,amount_min,amount_max,"
                                   "date,repeat_freq,skip,active")
        # SeparateTimezoneCaster reads the date in its date_tz: midnight in Amsterdam is the day before in the app's
        # zone
        self.assertEqual(lines[1], f'1,2,{stamp("2026-01-05")},{stamp("2026-01-05")},EUR,"Rent, flat",10.000000000000,'
                                   "12.500000000000,2026-11-23,monthly,0,1")

    def test_a_bill_whose_currency_is_gone_fails(self):
        fails(self, "bills", [("FROM public.bills", [{**self.ROW, "currency_code": None}])],
              'ErrorException: Attempt to read property "code" on null')


class Budgets(unittest.TestCase):
    LIMITS = [{"id": 4, "name": "Groceries", "active": True, "order": 1, "start_date": dt.date(2026, 11, 1),
               "start_date_tz": "America/Los_Angeles", "end_date": dt.date(2026, 11, 30), "end_date_tz": None,
               "currency_code": "EUR", "amount": "300.000000000000"},
              {"id": 4, "name": "Groceries", "active": True, "order": 1, "start_date": dt.date(2026, 10, 1),
               "start_date_tz": None, "end_date": dt.date(2026, 10, 31), "end_date_tz": None, "currency_code": "EUR",
               "amount": "250.000000000000"}]

    def test_a_row_per_budget_limit(self):
        text = export("budgets", [("FROM public.budgets", self.LIMITS)])
        self.assertEqual(text, "user_id,budget_id,name,active,order,start_date,end_date,currency_code,amount\n"
                               "1,4,Groceries,1,1,2026-11-01,2026-11-30,EUR,300.000000000000\n"
                               "1,4,Groceries,1,1,2026-10-01,2026-10-31,EUR,250.000000000000\n")

    def test_the_order_and_a_limit_without_an_end(self):
        db = FakeDb([("FROM public.budgets", self.LIMITS)])
        ED.run({"id": 9, "created_at": NOW, "user_id": 1, "kind": "budgets"}, db)
        sql, _ = db.sql("FROM public.budgets")  # #getBudgets, then each budget's #getBudgetLimits
        self.assertIn('ORDER BY b."order" ASC, b.name ASC, b.id ASC, l.start_date DESC', sql)
        fails(self, "budgets", [("FROM public.budgets", [{**self.LIMITS[0], "end_date": None}])],
              "Error: Call to a member function format() on null")


class Categories(unittest.TestCase):
    def test_names_are_quoted_and_escaped(self):
        rows = [stamped(id=1, name='Say "hi"'), stamped(id=2, name="=cmd"), stamped(id=3, name="+1 tip")]
        lines = export("categories", [("FROM public.categories", rows)]).split("\n")
        self.assertEqual(lines[0], "user_id,category_id,created_at,updated_at,name")
        s = stamp("2026-01-05")
        self.assertEqual(lines[1:], [f'1,1,{s},{s},"Say ""hi"""', f"1,2,{s},{s},'=cmd", f"1,3,{s},{s},\"'+1 tip\"", ""])


class PiggyBanks(unittest.TestCase):
    def test_the_header_alone_without_piggy_banks_and_the_apps_exception_with_one(self):
        self.assertEqual(export("piggy_banks", [("count(DISTINCT p.id)", [{"n": 0}])]),
                         "user_id,piggy_bank_id,created_at,updated_at,account_name,account_type,name,currency_code,"
                         "target_amount,current_amount,start_date,target_date,order,active\n")
        # ExportDataGenerator#exportPiggies calls PiggyBankRepository#getRepetition($piggy), whose $overrule is false
        fails(self, "piggy_banks", [("count(DISTINCT p.id)", [{"n": 2}])],
              "FireflyException: [b] Piggy bank repetitions are EOL.")


class Recurring(unittest.TestCase):
    RECURRENCE = stamped(id=6, type="Withdrawal", title="Rent", description="Monthly rent",
                         first_date=dt.date(2026, 1, 1), first_date_tz=None, repeat_until=None, repeat_until_tz=None,
                         latest_date=dt.date(2026, 11, 1), latest_date_tz="America/Los_Angeles", repetitions=0,
                         apply_rules=True, active=True)
    REPETITION = {"recurrence_id": 6, "repetition_type": "monthly", "repetition_moment": "1", "repetition_skip": 0,
                  "weekend": 1}
    TRANSACTION = {"id": 20, "recurrence_id": 6, "currency_code": "EUR", "foreign_currency_code": None, "source_id": 3,
                   "source_name": "Main checking", "source_type": "Asset account", "destination_id": 7,
                   "destination_name": "Landlord", "destination_type": "Expense account", "amount": "500.000000000000",
                   "foreign_amount": None}
    META = [{"rt_id": 20, "name": "category_name", "value": "Old"},
            {"rt_id": 20, "name": "category_name", "value": "Housing"},
            {"rt_id": 20, "name": "budget_id", "value": "7"},
            {"rt_id": 20, "name": "tags", "value": '["home","rent"]'}]

    def answers(self, meta=None):
        return [("FROM public.recurrences r", [self.RECURRENCE]),
                ("FROM public.recurrences_repetitions", [self.REPETITION]),
                ("FROM public.recurrences_transactions", [self.TRANSACTION]),
                ("FROM public.rt_meta", self.META if meta is None else meta)]

    def test_a_recurrence_row_then_its_repetitions_and_transactions(self):
        text = export("recurring", self.answers())
        lines = text.split("\n")
        self.assertEqual(lines[0], ",".join(ED.HEADERS["recurring"]))
        s = stamp("2026-01-05")
        self.assertEqual(lines[1], f'1,6,recurrence,{s},{s},Withdrawal,Rent,"Monthly rent",2026-01-01,,2026-11-01,'
                                   "0,1,1")
        self.assertEqual(lines[2], ",".join(["1", "6", "repetition", *[""] * 11, "monthly", "1", "0", "1"]))
        # the last category_name and budget_id rows win (RecurringRepository#getCategoryName, #getBudget); tags are
        # the JSON list joined with commas, so fputcsv encloses them
        self.assertEqual(lines[3], ",".join(["1", "6", "transaction", *[""] * 15, "EUR", "", '"Main checking"',
                                             '"Asset account"', "Landlord", '"Expense account"', "500.000000000000", "",
                                             "Housing", "7", "", '"home,rent"']))
        self.assertEqual([len(r) for r in records(text)], [30, 14, 18, 30])  # records are not padded to the header

    def test_tags_that_are_not_a_json_array_fail_as_get_tags_does(self):
        fails(self, "recurring", self.answers(meta=[{"rt_id": 20, "name": "tags", "value": "home"}]),
              "JsonException: Syntax error")
        fails(self, "recurring", self.answers(meta=[{"rt_id": 20, "name": "tags", "value": '"home"'}]),
              "TypeError: FireflyIII\\Repositories\\Recurring\\RecurringRepository::getTags(): Return value must be of "
              "type array, string returned")


class Rules(unittest.TestCase):
    RULE = stamped(id=8, group_id=2, group_title="Default rules", title="Groceries", description=None, order=1,
                   active=True, stop_processing=False, strict=True)
    TRIGGERS = [{"rule_id": 8, "trigger_type": "user_action", "trigger_value": "store-journal", "order": 1,
                 "active": True, "stop_processing": False},
                {"rule_id": 8, "trigger_type": "description_contains", "trigger_value": "albert heijn", "order": 2,
                 "active": True, "stop_processing": False}]
    ACTIONS = [{"rule_id": 8, "action_type": "set_category", "action_value": "Groceries", "order": 1, "active": True,
                "stop_processing": False}]

    def answers(self, rule=None):
        return [("FROM public.rules r", [rule or self.RULE]), ("FROM public.rule_triggers", self.TRIGGERS),
                ("FROM public.rule_actions", self.ACTIONS)]

    def test_a_rule_row_then_its_triggers_and_actions(self):
        text = export("rules", self.answers())
        lines = text.split("\n")
        self.assertEqual(lines[0], ",".join(ED.HEADERS["rules"]))
        s = stamp("2026-01-05")
        # the group's id and title come before the rule's title: under "title" stands the group's title
        self.assertEqual(lines[1], ",".join(["1", "8", "rule", s, s, "2", '"Default rules"', "Groceries", "", "1", "1",
                                             "", "1", *[""] * 9]))
        self.assertEqual(lines[2], ",".join(["1", "8", "trigger", *[""] * 9, "user_action", "store-journal", "1", "1",
                                             "", *[""] * 5]))
        self.assertEqual(lines[3], ",".join(["1", "8", "trigger", *[""] * 9, "description_contains",
                                             '"albert heijn"', "2", "1", "", *[""] * 5]))
        self.assertEqual(lines[4], ",".join(["1", "8", "action", *[""] * 14, "set_category", "Groceries", "1", "1",
                                             ""]))
        self.assertEqual({len(r) for r in records(text)}, {22})

    def test_a_rule_whose_group_is_gone_fails(self):
        fails(self, "rules", self.answers(rule={**self.RULE, "group_id": None, "group_title": None}),
              'ErrorException: Attempt to read property "id" on null')


class Tags(unittest.TestCase):
    def test_the_header_and_rows(self):
        rows = [stamped(id=11, tag="holiday 2026", date=None, date_tz=None, description="line1\nline2"),
                stamped(id=12, tag="work", date=dt.date(2026, 6, 1), date_tz="America/Los_Angeles", description=None)]
        s = stamp("2026-01-05")
        self.assertEqual(export("tags", [("FROM public.tags", rows)]),
                         "user_id,tag_id,created_at,updated_at,tag,date,description\n"
                         f'1,11,{s},{s},"holiday 2026",,"line1\nline2"\n'
                         f"1,12,{s},{s},work,2026-06-01,\n")


JOURNAL = dict(user_id=1, created_at=dt.datetime(2026, 11, 20, 12, 5), updated_at=dt.datetime(2026, 11, 20, 12, 5),
               transaction_group_title="Weekly shop", transaction_type_type="Withdrawal", reconciled=True,
               pc_amount=None, currency_code="EUR", currency_decimal_places=2, foreign_amount=None,
               pc_foreign_amount=None, foreign_currency_code=None, foreign_currency_decimal_places=None,
               source_account_name="Main checking", source_account_iban="NL02 ABNA 0123 4567 89",
               source_account_type="Asset account", destination_account_name="Albert Heijn",
               destination_account_iban=None, destination_account_type="Expense account", category_name="Groceries",
               budget_name="Food", bill_name=None, tag_id=None, tag_name=None, notes=None,
               date_tz="America/Los_Angeles")
BREAD = dict(JOURNAL, transaction_group_id=10, transaction_journal_id=101, description="Bread",
             date=dt.datetime(2026, 11, 20, 12, 0), amount="-12.345000000000", pc_amount="-13.990000000000",
             notes="line 1\r\nline 2  ")
SALARY = dict(JOURNAL, transaction_group_id=11, transaction_journal_id=103, transaction_group_title=None,
              transaction_type_type="Deposit", description="Salary", date=dt.datetime(2026, 11, 19, 9, 0),
              date_tz="Europe/Amsterdam", amount="-1000.000000000000", source_account_name="Employer",
              source_account_iban=None, source_account_type="Revenue account", destination_account_name="Main checking",
              destination_account_iban="NL02 ABNA 0123 4567 89", destination_account_type="Asset account",
              category_name=None, budget_name=None, reconciled=False)
MILK = dict(JOURNAL, transaction_group_id=10, transaction_journal_id=102, description="Milk",
            date=dt.datetime(2026, 11, 18, 8, 0), amount="-5.000000000000", category_name=None, budget_name=None)
JOURNAL_ROWS = [{**BREAD, "tag_id": 1, "tag_name": "home"}, {**BREAD, "tag_id": 2, "tag_name": "food"}, SALARY, MILK]
JOURNAL_META = [{"transaction_journal_id": 101, "name": "internal_reference", "data": '"INV-1"'},
                {"transaction_journal_id": 101, "name": "interest_date", "data": '"2026-11-20"'},
                {"transaction_journal_id": 101, "name": "recurrence_date", "data": '"2026-11-20"'},
                {"transaction_journal_id": 103, "name": "external_id", "data": "12345"},
                {"transaction_journal_id": 103, "name": "sepa_cc", "data": '"-AB"'}]
JOURNAL_ANSWERS = [("FROM public.transaction_journals tj", JOURNAL_ROWS), ("FROM public.journal_meta", JOURNAL_META),
                   ("FROM public.transaction_currency_user_group g", [EUR])]


def meta(**values):
    """The 24 journal meta fields a record holds, in order, with the given values."""
    return [values.get(name, "") for name in ED.WRITTEN_META]


class Transactions(unittest.TestCase):
    def test_journals_gathered_by_group_with_signed_rounded_amounts(self):
        text = export("transactions", JOURNAL_ANSWERS)
        header, *rows = records(text)
        self.assertEqual(header, list(ED.HEADERS["transactions"]))
        self.assertEqual(len(header), 53)
        self.assertEqual([len(r) for r in rows], [52, 52, 52])  # recurrence_date is in the header, never in a record
        # journals come by date DESC (101, 103, 102), then gathered by group in the order the groups first appear
        self.assertEqual([r[2] for r in rows], ["101", "102", "103"])
        # a withdrawal is negative and rounded half away from zero (-12.345 to -12.35), then escaped by EscapeFormula;
        # created_at is the group's; the source IBAN is the column as stored; CR in the notes is a space
        self.assertEqual(rows[0], ["1", "10", "101", "2026-11-20T12:05:00-08:00", "2026-11-20T12:05:00-08:00",
                                   "Weekly shop", "Withdrawal", "EUR", "'-12.35", "", "", "EUR", "'-13.99", "",
                                   "Bread", "2026-11-20T12:00:00-08:00", "Main checking", "NL02 ABNA 0123 4567 89",
                                   "Asset account", "Albert Heijn", "", "Expense account", "1", "Groceries", "Food",
                                   "", "home,food", "line 1 \nline 2",
                                   *meta(interest_date="2026-11-20", internal_reference="INV-1")])
        self.assertEqual(rows[1][8], "'-5.00")
        self.assertEqual(rows[1][26:28], ["", ""])  # no tags, no notes
        # a deposit is positive; its date stored in Amsterdam is shown in the app's zone; a JSON integer is not escaped
        self.assertEqual(rows[2][:16], ["1", "11", "103", "2026-11-20T12:05:00-08:00", "2026-11-20T12:05:00-08:00",
                                        "", "Deposit", "EUR", "1000.00", "", "", "EUR", "", "", "Salary",
                                        "2026-11-19T00:00:00-08:00"])
        self.assertEqual(rows[2][22], "")  # not reconciled
        self.assertEqual(rows[2][28:], meta(sepa_cc="'-AB", external_id="12345"))
        self.assertIn('"line 1 \nline 2"', text)  # fputcsv encloses the note for its newline and space

    def test_the_date_range_and_the_account_filter_follow_the_request(self):
        accounts = [{"id": 3, "type": "Asset account"}, {"id": 7, "type": "Expense account"}]
        db = FakeDb([("a.id = ANY(%s)", accounts), ("FROM public.transaction_currency_user_group g", [EUR])])
        ED.run({"id": 9, "created_at": NOW, "user_id": 1, "kind": "transactions", "start": dt.date(2026, 11, 30),
                "end": dt.date(2026, 11, 1), "account_ids": [7, 3, 99, 0, "3"]}, db)
        sql, params = db.sql("FROM public.transaction_journals tj")
        # TimeCollection#setRange: the swapped days, from 00:00:00 to 23:59:59; ExportRequest#getAll keeps only the
        # user's asset accounts (7 is an expense account, 99 is not the user's)
        self.assertEqual(params, [ED.NOTE_OF_JOURNAL, 1, dt.datetime(2026, 11, 1, 0, 0, 0),
                                  dt.datetime(2026, 11, 30, 23, 59, 59), [3, 3], [3, 3]])
        self.assertIn("AND (src.account_id = ANY(%s) OR dst.account_id = ANY(%s))", sql)
        self.assertIn('ORDER BY tj.date DESC, tj."order" ASC, tj.id DESC, tj.description DESC, src.amount DESC', sql)
        db = FakeDb([("a.id = ANY(%s)", accounts[1:]), ("FROM public.transaction_currency_user_group g", [EUR])])
        ED.run({"id": 9, "created_at": NOW, "user_id": 1, "kind": "transactions", "account_ids": [7]}, db)
        sql, params = db.sql("FROM public.transaction_journals tj")
        self.assertNotIn("src.account_id = ANY", sql)  # no asset account left: every account's journals
        self.assertEqual(params[2:], [dt.datetime(2025, 11, 24), dt.datetime(2026, 11, 24, 23, 59, 59)])

    def test_default_days_come_from_the_day_the_export_was_asked(self):
        leap = {"created_at": dt.datetime(2028, 2, 29, 10, 0), "start": None, "end": None}
        self.assertEqual(ED.export_range(FakeDb([]), leap), (dt.date(2027, 3, 1), dt.date(2028, 2, 29)))  # subYear()
        self.assertEqual(ED.export_range(FakeDb([]), {"created_at": None}), (dt.date(2025, 11, 24), NOW.date()))

    def test_the_primary_currency_falls_back_to_eur(self):
        db = FakeDb([("FROM public.transaction_currency_user_group g", []), ("AND code = %s", [EUR])])
        self.assertEqual(ED.primary_currency(db, USER), EUR)
        with self.assertRaises(server_worker.Permanent):
            ED.primary_currency(FakeDb([]), USER)

    def test_a_journal_without_a_source_amount_fails_as_parse_sums_does(self):
        rows = [dict(MILK, amount=None)]
        fails(self, "transactions", [("FROM public.transaction_journals tj", rows),
                                     ("FROM public.transaction_currency_user_group g", [EUR])],
              "FireflyException: Amount is NULL for a transaction in group #10, please investigate.")


class Failures(unittest.TestCase):
    def test_an_unknown_kind_and_a_user_without_an_administration_fail_without_retries(self):
        self.assertIs(ED.Permanent, server_worker.Permanent)  # the worker writes failed() at once, without retrying
        with self.assertRaises(server_worker.Permanent) as caught:
            ED.run({"id": 1, "user_id": 1, "kind": "subscriptions"}, FakeDb([]))
        self.assertTrue(str(caught.exception).startswith("NotFoundHttpException: the app has no export of kind "
                                                         "'subscriptions'"), caught.exception)
        fails(self, "tags", [("FROM public.users", [{**USER, "user_group_id": None}])],
              "AuthorizationException: The user has no access to this administration.")
        self.assertEqual(ED.failed("x" * 3000, {}), {"error": "x" * 2000})

    def test_the_worker_loads_the_body_and_hands_it_the_database(self):
        body = server_worker.load_bodies(SERVER)["export_data"]
        self.assertEqual(body.PENDING, "t.finished_at IS NULL AND t.error IS NULL")
        self.assertTrue(server_worker._takes_db(body.run))
        self.assertTrue(callable(body.failed))


if __name__ == "__main__":
    unittest.main()
