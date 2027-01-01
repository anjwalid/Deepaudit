"""Calcul des prochaines dates, dans le fuseau de la personne."""

from calendar import monthrange
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo


def zone(name: str) -> ZoneInfo:
    """Lève ValueError si le fuseau n'existe pas."""
    try:
        return ZoneInfo(name)
    except (KeyError, OSError, ValueError) as exc:
        raise ValueError("Fuseau horaire inconnu") from exc


def moment(day: date, hour: str, timezone: str) -> datetime:
    """L'heure choisie, ce jour-là, en UTC."""
    return datetime.combine(day, time.fromisoformat(hour), zone(timezone)).astimezone(UTC)


def local_day(at: datetime, timezone: str) -> date:
    at = at if at.tzinfo else at.replace(tzinfo=UTC)
    return at.astimezone(zone(timezone)).date()


def _days(schedule: Any, first: date) -> Iterator[date]:
    start = date.fromisoformat(schedule.start_date)
    if schedule.repeat == "none":
        yield start
        return
    day = max(start, first)
    if schedule.repeat == "monthly":
        year, month = day.year, day.month
        while year < 2200:
            # Le 31 devient le dernier jour des mois plus courts.
            found = date(year, month, min(start.day, monthrange(year, month)[1]))
            if found >= day:
                yield found
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        return
    wanted = set(schedule.weekdays or [start.weekday()]) if schedule.repeat == "weekly" else set(range(7))
    while day.year < 2200:
        if day.weekday() in wanted:
            yield day
        day += timedelta(days=1)


def occurrences(schedule: Any, after: datetime, until: datetime, *, limit: int = 400) -> Iterator[datetime]:
    """Les lancements prévus dans ]after, until]."""
    excluded = set(schedule.excluded or ())
    count = 0
    for day in _days(schedule, local_day(after, schedule.timezone) - timedelta(days=1)):
        at = moment(day, schedule.time, schedule.timezone)
        if at > until or count >= limit or (schedule.end_date and day.isoformat() > schedule.end_date):
            return
        if at > after and day.isoformat() not in excluded:
            count += 1
            yield at


def next_run(schedule: Any, after: datetime) -> datetime | None:
    return next(occurrences(schedule, after, after + timedelta(days=800), limit=1), None)


def last_due(schedule: Any, first: datetime, now: datetime) -> datetime:
    """Après une longue coupure, seule la dernière heure passée compte : pas dix audits d'un coup."""
    latest = first
    for at in occurrences(schedule, first, now):
        latest = at
    return latest
