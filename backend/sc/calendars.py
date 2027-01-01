"""Release timing. Rules are estimates; an archived official schedule overrides them."""
import json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo('America/New_York')


def _nth(y, m, weekday, n):
    d = date(y, m, 1)
    return d + timedelta((weekday - d.weekday()) % 7 + 7 * (n - 1))


def us_federal_holidays(y):
    last_may = date(y, 5, 31)
    fixed = [date(y, 1, 1), date(y, 6, 19), date(y, 7, 4), date(y, 11, 11), date(y, 12, 25), date(y + 1, 1, 1)]
    # Saturday holidays are observed on Friday, Sunday holidays on Monday.
    days = {d + timedelta({5: -1, 6: 1}.get(d.weekday(), 0)) for d in fixed}
    return days | {_nth(y, 1, 0, 3), _nth(y, 2, 0, 3), last_may - timedelta(last_may.weekday()),
                   _nth(y, 9, 0, 1), _nth(y, 10, 0, 2), _nth(y, 11, 3, 4)}


def archived_schedule(path=None):
    """EIA's own list of holiday exceptions, as saved in seed/. -> {week_ending: aware datetime}"""
    d = json.loads(Path(path or Path(__file__).parents[1] / 'seed/eia_release_schedule.json').read_text())
    return {date.fromisoformat(r['week_ending']): datetime.fromisoformat(r['release']).replace(tzinfo=ZoneInfo(d['timezone'])) for r in d['exceptions']}


def petroleum_release(week_ending, official=None):
    """When the weekly stocks for a Friday week-ending date became public.

    official: {week_ending: aware datetime} archived from the published schedule.
    The rule is Wednesday 10:30 ET, one day later at 12:00 when a federal holiday
    falls on Monday to Wednesday. -> (aware datetime, 'official' | 'rule')."""
    if official and week_ending in official:
        return official[week_ending], 'official'
    if week_ending.weekday() != 4:
        raise ValueError('Week-ending date must be a Friday')
    mon = week_ending + timedelta(3)
    off = us_federal_holidays(mon.year)
    delayed = any(mon + timedelta(i) in off for i in range(3))
    return datetime.combine(mon + timedelta(3 if delayed else 2), time(12) if delayed else time(10, 30), ET), 'rule'


def end_of_day(day):
    """Conservative availability for a release known only by its day."""
    return datetime.combine(day + timedelta(1), time(0), ET).astimezone(timezone.utc)
