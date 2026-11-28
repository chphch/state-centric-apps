"""`download_exchange_rates` · server: follows fireflyiii.exchange_rate_downloads (Firefly III 6.7.9), a queue the port
adds: a cron run (cron_runs.T4) queues a row when the configuration enable_external_rates is true (off in a new install),
and the app's job (app/Jobs/DownloadExchangeRates.php#handle, #downloadRates, #saveRate) runs inside that cron request.

For each currency the row's administration has enabled (transaction_currency_user_group), by code, it GETs
`<config/cer.php url>/<calendar year of date>/<ISO week of date, unpadded>/<CODE>.json` (the app mixes the calendar
year with the ISO week, so 2027-01-01 asks for 2027/53) and expects {"date": "Y-m-d", "rates": {"<code>": <rate>}}.
For each rate it adds a fireflyiii.currency_exchange_rates row (the row's user and administration, from the file's
currency to the code, dated with the file's date, date_tz the app's time zone, user_rate NULL) when the code is a
currency the administration has enabled, differs from the file's, and that user has no row of that pair on that date
(app/Repositories/Currency/CurrencyRepository.php). A file that cannot be fetched or does not answer 200 is skipped and
named in error, one line each; finished_at is set when every currency is handled.

Known differences. A file that is not JSON, or lacks date or rates, throws in the app and ends the whole cron run
without its last_cer_job time; this body names it in error, stops the download there and sets finished_at, so the row
ends. The app's client follows redirects and has no timeout; this body follows redirects and waits 30 s per file.
"""
from __future__ import annotations

import datetime as dt
import json
import urllib.error
import urllib.request
from typing import Any

from _common import APP_TZ, now_local

PENDING = "t.finished_at IS NULL AND t.error IS NULL"
URL = "https://ff3exchangerates.z6.web.core.windows.net"  # config/cer.php url (no override in the app)
TIMEOUT = 30


def file_url(day: dt.date, code: str) -> str:
    return f"{URL}/{day.year}/{day.isocalendar()[1]}/{code}.json"


def fetch(url: str) -> tuple[dict[str, Any] | None, str | None, bool]:
    """(the file, None, False), or (None, why it was skipped, whether the app would have stopped there)."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url), timeout=TIMEOUT) as r:
            if r.status != 200:
                return None, f"{url}: status {r.status}", False
            text = r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return None, f"{url}: status {e.code}", False
    except (urllib.error.URLError, OSError) as e:
        return None, f"{url}: {getattr(e, 'reason', e)}", False
    try:
        data = json.loads(text)
        dt.date.fromisoformat(data["date"])
        if not isinstance(data["rates"], dict):
            raise ValueError("rates is not an object")
    except (ValueError, KeyError, TypeError) as e:
        return None, f"{url}: not a rate file ({type(e).__name__}: {e}); the download stopped here", True
    return data, None, False


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    base, now = db.base, now_local(db)
    day = row["date"] if isinstance(row["date"], dt.date) else dt.date.fromisoformat(str(row["date"])[:10])
    enabled = db.query(f"SELECT c.id, c.code FROM {base}.transaction_currencies c JOIN {base}."
                       "transaction_currency_user_group g ON g.transaction_currency_id = c.id WHERE g.user_group_id = "
                       "%s AND c.enabled AND c.deleted_at IS NULL ORDER BY c.code", [row["user_group_id"]])
    ids = {r["code"]: r["id"] for r in enabled}
    have = {(r["from_currency_id"], r["to_currency_id"], r["date"]) for r in db.query(
        f"SELECT from_currency_id, to_currency_id, date FROM {base}.currency_exchange_rates WHERE user_id = %s "
        "AND deleted_at IS NULL", [row["user_id"]])}
    inserts, errors = [], []
    for code in sorted(ids):
        data, error, stop = fetch(file_url(day, code))
        if error:
            errors.append(error)
            if stop:
                break
            continue
        on = dt.date.fromisoformat(data["date"])
        for to_code, rate in data["rates"].items():
            pair = (ids[code], ids.get(to_code), on)
            if to_code not in ids or to_code == code or pair in have:
                continue
            have.add(pair)
            inserts.append((f"INSERT INTO {base}.currency_exchange_rates (created_at, updated_at, user_id, user_group_id, "
                            "from_currency_id, to_currency_id, date, date_tz, rate, user_rate) VALUES (%s, %s, %s, %s, "
                            "%s, %s, %s, %s, %s, NULL)",
                            [now, now, row["user_id"], row["user_group_id"], ids[code], ids[to_code], on, APP_TZ,
                             str(rate)]))
    return {"columns": {"finished_at": now, "error": "\n".join(errors) or None}, "also": inserts}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return {"error": reason[:2000]}
