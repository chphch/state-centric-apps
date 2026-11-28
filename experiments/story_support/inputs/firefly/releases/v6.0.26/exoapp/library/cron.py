"""Cron gating of Firefly III v6.0.26.

Standard library only.
"""

TIME_BETWEEN_RUNS = 43200  # seconds; app/Support/Cronjobs/AbstractCronjob.php#timeBetweenRuns


def cron_job_due(last_run: int, now: int, force: bool = False) -> bool:
    """Whether a cron job runs: it never ran (0), or ran more than 43200 s ago, or it is forced.

    Basis: ``app/Support/Cronjobs/RecurringCronjob.php#fire``; ``AutoBudgetCronjob.php#fire``;
    ``BillWarningCronjob.php#fire``; ``ExchangeRatesCronjob.php#fire``.
    """
    last = int(last_run or 0)
    if last == 0:
        return True
    if now - last > TIME_BETWEEN_RUNS:
        return True
    return bool(force)


def cron_jobs(external_rates_enabled: bool) -> list:
    """Jobs in the order the cron command runs them; exchange rates only when ``ENABLE_EXTERNAL_RATES``.

    Basis: ``app/Console/Commands/Tools/Cron.php#handle``; ``config/cer.php#download_enabled``.
    """
    jobs = ["exchange_rates"] if external_rates_enabled else []
    return jobs + ["recurring", "auto_budget", "bill_warning"]


CONFIG_KEYS = {"recurring": "last_rt_job", "auto_budget": "last_ab_job", "bill_warning": "last_bw_job", "exchange_rates": "last_cer_job"}
