"""The break rule. Checkout completion is the only trigger; payout is an effect.

Baseline: mean of days 3 to 9, frozen before launch. The alert turns on the
first day completion is at least 15% below it, and turns off on the second day
in a row it's back within 10%. In the data that's on for days 13 to 22.
"""

from functools import lru_cache

from app.metrics.series import BASELINE_DAYS, LAST_DAY, baseline, check_day, series

METRIC = "completion"
FIRES_AT_DROP = 0.15
CLEARS_WITHIN = 0.10
CLEARS_AFTER_DAYS = 2


@lru_cache(maxsize=None)
def _states() -> tuple[bool, ...]:
    """Alert state for days 1 to 30. Each day uses only that day and earlier."""
    base = baseline(METRIC)
    values = series(METRIC, LAST_DAY)
    on, within_run, states = False, 0, []
    for day, rate in enumerate(values, start=1):
        if day <= BASELINE_DAYS[1]:
            # The baseline isn't frozen until day 9 ends.
            states.append(False)
            continue
        within_run = within_run + 1 if rate >= (1 - CLEARS_WITHIN) * base else 0
        if not on and rate <= (1 - FIRES_AT_DROP) * base:
            on = True
        elif on and within_run >= CLEARS_AFTER_DAYS:
            on = False
        states.append(on)
    return tuple(states)


def alert_on(day: int) -> bool:
    return _states()[check_day(day) - 1]


def has_fired(day: int) -> bool:
    """True if the alert was on on any day up to and including `day`."""
    return any(_states()[:check_day(day)])


def drop_pct(day: int) -> float:
    """How far completion is below baseline on `day`, in percent (positive = below)."""
    return 100.0 * (1 - series(METRIC, day)[-1] / baseline(METRIC))


def banner(day: int) -> str | None:
    if not alert_on(day):
        return None
    return f"Checkout completion is {drop_pct(day):.1f}% below baseline"


def first_alert_day(day: int) -> bool:
    """True on the day the alert first turns on (the first day past the 15% line)."""
    d = check_day(day)
    return _states()[d - 1] and not any(_states()[:d - 1])


def break_start(day: int) -> int | None:
    """The day the break that's on on `day` started, or None when the alert is off."""
    d = check_day(day)
    if not _states()[d - 1]:
        return None
    while d > 1 and _states()[d - 2]:
        d -= 1
    return d
