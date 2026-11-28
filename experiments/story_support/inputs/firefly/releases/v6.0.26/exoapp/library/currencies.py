"""Currency checks and exchange rates of Firefly III v6.0.26.

Standard library only.
"""

import datetime as _dt
import json
import urllib.error
import urllib.request

# config/cer.php#rates (EUR to currency), date config/cer.php#date
DEFAULT_RATES = {
    "EUR": "1", "HUF": "387.9629", "GBP": "0.85420754", "UAH": "31.659752", "PLN": "4.581788",
    "TRY": "17.801397", "DKK": "7.4389753", "USD": "1.0722281", "BRL": "5.0973173", "CAD": "1.3459969",
    "MXN": "20.899824", "IDR": "15466.299", "AUD": "1.4838549", "NZD": "1.6425829", "EGP": "19.99735",
    "MAD": "10.573307", "ZAR": "16.413167", "JPY": "140.15257", "RMB": "7.1194265", "CNY": "1",
    "RUB": "66.000895", "INR": "83.220481", "ILS": "3.5712508", "CHF": "1.0323891", "HRK": "7.5220845",
}
DEFAULT_RATES_DATE = "2022-06-06"
CER_URL = "https://ff3exchangerates.z6.web.core.windows.net"


def currency_in_use_at(currency: dict, counts: dict, all_count: int, default_code: str):
    """Why a currency is in use, or None, as ``CurrencyRepository::currencyInUseAt``.

    ``counts`` holds: ``journals`` (live transactions + live journals with this
    currency + transactions with it as foreign currency), ``account_meta``
    (account meta ``currency_id`` equal to it), ``bills``, ``recurring`` (recurrence
    transactions with it as currency or foreign currency), ``available_budgets``,
    ``budget_limits``. ``all_count``: number of currencies. Checked in that order:
    'journals', 'last_left' (only currency), 'account_meta', 'bills', 'recurring',
    'available_budgets', 'budget_limits', 'current_default' (the user's
    ``currencyPreference``). Basis: ``app/Repositories/Currency/CurrencyRepository.php#currencyInUseAt``; ``#countJournals``.
    """
    if counts.get("journals", 0) > 0:
        return "journals"
    if all_count == 1:
        return "last_left"
    if counts.get("account_meta", 0) > 0:
        return "account_meta"
    if counts.get("bills", 0) > 0:
        return "bills"
    if counts.get("recurring", 0) > 0:
        return "recurring"
    if counts.get("available_budgets", 0) > 0:
        return "available_budgets"
    if counts.get("budget_limits", 0) > 0:
        return "budget_limits"
    if currency["code"] == default_code:
        return "current_default"
    return None


def default_exchange_rates() -> dict:
    """Rates stored for each user at registration: ``{code: rate from EUR}`` dated ``2022-06-06``.

    Basis: ``database/seeders/ExchangeRateSeeder.php#run``; ``config/cer.php``.
    """
    return dict(DEFAULT_RATES)


def download_exchange_rates(base_url: str, currency_code: str, date: str) -> dict:
    """Fetch one week's rates for a currency (effect outside the app).

    GET ``<base_url>/<year>/<ISO week>/<CODE>.json``; the JSON has ``date`` and
    ``rates`` ``{code: rate}``. Returns ``{'date': 'YYYY-MM-DD', 'rates': {...}}`` or
    ``{}`` on any HTTP/JSON error (the app logs and skips). The app then stores, for
    every user and each target currency that exists and is enabled, the rate when
    the user has none for that pair and date.
    Basis: ``app/Jobs/DownloadExchangeRates.php#downloadRates``; ``#saveRates``; ``#saveRate``.
    """
    d = _dt.date.fromisoformat(date[:10])
    url = f"{base_url}/{d.year}/{d.isocalendar()[1]}/{currency_code}.json"
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            if response.status != 200:
                return {}
            data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return {}
    if not isinstance(data, dict) or "date" not in data or "rates" not in data:
        return {}
    return {"date": data["date"], "rates": data["rates"]}
