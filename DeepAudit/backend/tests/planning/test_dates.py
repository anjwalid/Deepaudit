from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.services.planning.dates import last_due, local_day, moment, next_run, occurrences


def plan(**values):
    return SimpleNamespace(**{"start_date": "2030-01-31", "time": "22:00", "timezone": "UTC", "repeat": "none", "weekdays": None, "excluded": None, "end_date": None, **values})


def days(schedule, after, until):
    return [at.date().isoformat() for at in occurrences(schedule, after, until)]


def test_once():
    once = plan()
    assert next_run(once, datetime(2030, 1, 1, tzinfo=UTC)) == datetime(2030, 1, 31, 22, tzinfo=UTC)
    assert next_run(once, datetime(2030, 1, 31, 22, tzinfo=UTC)) is None


def test_the_31st_falls_on_the_last_day_of_short_months():
    assert days(plan(repeat="monthly"), datetime(2030, 1, 1, tzinfo=UTC), datetime(2030, 5, 1, tzinfo=UTC)) == ["2030-01-31", "2030-02-28", "2030-03-31", "2030-04-30"]


def test_chosen_week_days_and_removed_dates():
    week = plan(start_date="2030-03-05", repeat="weekly", weekdays=[0, 3], excluded=["2030-03-11"])
    assert days(week, datetime(2030, 3, 1, tzinfo=UTC), datetime(2030, 3, 19, tzinfo=UTC)) == ["2030-03-07", "2030-03-14", "2030-03-18"]


def test_ten_at_night_stays_ten_at_night_when_the_clock_changes():
    daily = plan(start_date="2030-03-30", repeat="daily", timezone="Europe/Paris")
    found = list(occurrences(daily, datetime(2030, 3, 30, tzinfo=UTC), datetime(2030, 4, 1, tzinfo=UTC)))
    assert [at.hour for at in found] == [21, 20]  # heure d'hiver puis heure d'été
    # 2h30 n'existe pas cette nuit-là : l'audit part quand même, une seule fois.
    lost = plan(start_date="2030-03-31", time="02:30", timezone="Europe/Paris")
    assert len(list(occurrences(lost, datetime(2030, 3, 30, tzinfo=UTC), datetime(2030, 4, 2, tzinfo=UTC)))) == 1
    twice = plan(start_date="2030-10-27", time="02:30", timezone="Europe/Paris")
    assert len(list(occurrences(twice, datetime(2030, 10, 26, tzinfo=UTC), datetime(2030, 10, 29, tzinfo=UTC)))) == 1


@pytest.mark.parametrize("zone", ["Pacific/Auckland", "Pacific/Honolulu", "Africa/Casablanca"])
def test_far_time_zones_keep_the_local_day(zone):
    at = moment(date(2030, 6, 10), "00:30", zone)
    assert local_day(at, zone) == date(2030, 6, 10)
    daily = plan(start_date="2030-06-10", time="00:30", timezone=zone, repeat="daily")
    assert next_run(daily, at - timedelta(seconds=1)) == at and next_run(daily, at) == at + timedelta(days=1)


def test_only_the_last_hour_counts_after_a_long_stop():
    daily = plan(start_date="2030-03-01", repeat="daily")
    first = datetime(2030, 3, 1, 22, tzinfo=UTC)
    assert last_due(daily, first, datetime(2030, 3, 9, 12, tzinfo=UTC)) == datetime(2030, 3, 8, 22, tzinfo=UTC)


def test_every_date_removed_or_unknown_zone():
    with pytest.raises(ValueError):
        moment(date(2030, 1, 1), "10:00", "Mars/Base")
    assert next_run(plan(excluded=["2030-01-31"]), datetime(2030, 1, 1, tzinfo=UTC)) is None
