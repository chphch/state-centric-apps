"""Runtime check of the four Firefly III fixes against one app at base URL (argv[1]) with token file (argv[2]);
database checks through `docker exec <db container> psql` (argv[3]). Prints one JSON object of observations."""
import json
import subprocess
import sys
import urllib.error
import urllib.request

BASE, TOKEN, DB = sys.argv[1].rstrip("/"), open(sys.argv[2]).read().strip(), sys.argv[3]
out = {}


def api(method, path, body=None):
    req = urllib.request.Request(BASE + "/api/v1" + path, method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + TOKEN, "Accept": "application/vnd.api+json",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            text = r.read().decode()
            return r.status, (json.loads(text) if text else None)
    except urllib.error.HTTPError as e:
        text = e.read().decode()
        try:
            return e.code, json.loads(text)
        except ValueError:
            return e.code, text[:300]


def sql(q):
    return subprocess.run(["docker", "exec", DB, "psql", "-U", "firefly", "-d", "firefly", "-tA", "-F", "|", "-c", q],
                          capture_output=True, text=True, check=True).stdout.strip()


def must(status, body, what):
    if status >= 300:
        raise SystemExit(f"{what}: {status} {json.dumps(body)[:400]}")
    return body


def account(name, opening=None):
    b = {"name": name, "type": "asset", "account_role": "defaultAsset", "currency_code": "EUR"}
    if opening:
        b.update(opening_balance=opening, opening_balance_date="2026-11-01")
    return int(must(*api("POST", "/accounts", b), "account " + name)["data"]["id"])


def withdrawal(desc, src, amount, **extra):
    body = {"transactions": [{"type": "withdrawal", "date": "2026-11-20", "amount": amount, "description": desc,
                              "source_id": str(src), "destination_name": "Shop"}], **extra}
    d = must(*api("POST", "/transactions", body), "withdrawal " + desc)["data"]
    return int(d["id"]), int(d["attributes"]["transactions"][0]["transaction_journal_id"])


must(*api("POST", "/currencies/USD/enable"), "enable USD") if False else api("POST", "/currencies/USD/enable")
A = account("A", "100")
Z = account("Z")

# 1. batch finish
g1, j1 = withdrawal("batch one", A, "10", batch_submission=True, apply_rules=True)
q1 = (f"SELECT j.completed, t.amount, t.balance_before, t.balance_after, t.balance_dirty FROM transaction_journals j "
      f"JOIN transactions t ON t.transaction_journal_id = j.id WHERE j.id = {j1} AND t.account_id = {A}")
out["1_before_finish"] = sql(q1)
out["1_finish_status"] = api("POST", "/batch/finish", {"apply_rules": "true"})[0]
out["1_after_finish"] = sql(q1)

# 2. transaction-link update with only notes
_, j2a = withdrawal("link in", A, "1")
_, j2b = withdrawal("link out", A, "2")
link = int(must(*api("POST", "/transaction-links", {"link_type_id": "1", "inward_id": str(j2a),
                                                       "outward_id": str(j2b)}), "link")["data"]["id"])
s, b = api("PUT", f"/transaction-links/{link}", {"notes": "only the notes"})
out["2_update_status"] = s
out["2_update_body"] = b if s >= 300 else b["data"]["attributes"]
out["2_row"] = sql(f"SELECT link_type_id, source_id, destination_id FROM journal_links WHERE id = {link}")
out["2_expected_ids"] = f"1|{j2a}|{j2b}"
s, b = api("PUT", f"/transaction-links/{link}", {"link_type_name": "Paid", "notes": "type by name"})
out["2b_by_name_status"] = s
out["2b_body"] = b if s >= 300 else "ok"
out["2b_row"] = sql(f"SELECT l.link_type_id, t.name, l.source_id, l.destination_id FROM journal_links l JOIN link_types t ON t.id = l.link_type_id WHERE l.id = {link}")

# 3. first foreign amount on a journal that had none
g3, j3 = withdrawal("foreign", A, "20")
s, b = api("PUT", f"/transactions/{g3}", {"transactions": [{"transaction_journal_id": str(j3), "foreign_amount": "21.50",
                                                             "foreign_currency_code": "USD"}]})
out["3_update_status"] = s
out["3_update_body"] = b if s >= 300 else "ok"
out["3_rows"] = sql(f"SELECT amount, foreign_amount, foreign_currency_id FROM transactions WHERE transaction_journal_id = {j3} ORDER BY amount")
out["3_audit"] = sql(f"SELECT action, before, after FROM audit_log_entries WHERE auditable_id = {j3} AND action = 'update_foreign_amount'")

# 4. piggy bank amounts
pb = {"target_amount": "500.00", "start_date": "2026-03-01", "transaction_currency_code": "EUR"}
s, b = api("POST", "/piggy-banks", {"name": "P empty account", "accounts": [{"account_id": str(Z), "current_amount": "25.00"}], **pb})
out["4a_empty_account_status"], out["4a_body"] = s, (b if s >= 300 else b["data"]["attributes"]["accounts"])
s, b = api("POST", "/piggy-banks", {"name": "P funded account", "accounts": [{"account_id": str(A), "current_amount": "25.00"}], **pb})
out["4b_funded_account_status"], out["4b_body"] = s, (b if s >= 300 else b["data"]["attributes"]["accounts"])
s, b = api("POST", "/piggy-banks", {"name": "P mixed", "accounts": [{"account_id": str(A), "current_amount": "5"},
                                                                    {"account_id": str(Z), "current_amount": "5"}], **pb})
out["4c_mixed_status"], out["4c_body"] = s, (b if s >= 300 else b["data"]["attributes"]["accounts"])
out["4_piggy_rows"] = sql("SELECT p.name, string_agg(ap.account_id || ':' || coalesce(ap.current_amount::text,'-'), ',') "
                          "FROM piggy_banks p LEFT JOIN account_piggy_bank ap ON ap.piggy_bank_id = p.id GROUP BY p.id, p.name ORDER BY p.id")
print(json.dumps(out, indent=1, default=str))
