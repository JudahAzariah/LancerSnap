"""Administrator report trends (LS-23; US-12, RC-01, SDD §5.3, §6.3).

`GET /admin/analytics` returns counts of reports grouped by status, category,
location, and time period, plus basic resolution-time figures, for the
reports matching the filters. Administrators only; everyone else gets 403.

Everything is computed from the persisted reports and their status history
on each request; there are no separately maintained counters, so the figures
always match the data. Descriptive only: no predictions or forecasts (§2.4).

Definitions:

* A report belongs to the period in which it was **submitted**. Dates and
  periods are in UTC; `from` and `to` are inclusive days.
* **Category** is the report's current category (staff-confirmed or applied
  by routing). Reports without one are counted as "No category yet".
* **Resolution time** (project-owner decision, 2026-11-29) is the time from
  submission to the **first** time the report was marked Resolved. Reopening
  does not change it. Reports reopened at least once are counted separately.
"""

from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from app.authz import AdminProfile
from app.db import Db
from app.workflow import STATUSES

router = APIRouter(prefix="/admin", tags=["administration"])

Period = Literal["day", "week", "month"]


class Count(BaseModel):
    # Status value, category id, or location id; null for "No category yet".
    key: str | None
    label: str
    count: int


class PeriodCount(BaseModel):
    # First day of the period (Monday for weeks), in UTC.
    period_start: date
    count: int


class ResolutionTimes(BaseModel):
    # Reports (matching the filters) that have been resolved at least once.
    resolved_count: int
    # Hours from submission to the first Resolved; null when nothing is resolved.
    average_hours: float | None
    median_hours: float | None
    fastest_hours: float | None
    slowest_hours: float | None


class Analytics(BaseModel):
    total: int
    by_status: list[Count]
    by_category: list[Count]
    by_location: list[Count]
    period: Period
    by_period: list[PeriodCount]
    resolution: ResolutionTimes
    # Reports the student reopened at least once.
    reopened_count: int


STATUS_LABELS = {
    "submitted": "Submitted",
    "assigned": "Assigned",
    "in_progress": "In progress",
    "resolved": "Resolved",
    "reopened": "Reopened",
    "closed": "Closed",
}

# The reports the figures are about, as a CTE.
_MATCHING = """
    with matching as (
        select r.id, r.status::text as status, r.category_id, r.location_id, r.created_at
        from public.reports r
        where (%(from)s::timestamptz is null or r.created_at >= %(from)s::timestamptz)
          and (%(to)s::timestamptz is null or r.created_at < %(to)s::timestamptz)
          and (%(category)s::uuid is null or r.category_id = %(category)s::uuid)
          and (%(location)s::uuid is null or r.location_id = %(location)s::uuid)
    )
"""


def _round(value: object) -> float | None:
    return None if value is None else round(float(value), 1)  # type: ignore[arg-type]


@router.get("/analytics")
def report_analytics(
    profile: AdminProfile,
    db: Db,
    from_date: Annotated[date | None, Query(alias="from")] = None,
    to_date: Annotated[date | None, Query(alias="to")] = None,
    category_id: UUID | None = None,
    location_id: UUID | None = None,
    period: Period = "week",
) -> Analytics:
    if from_date and to_date and from_date > to_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The start date must be on or before the end date.",
        )
    params = {
        "from": datetime.combine(from_date, time.min).isoformat() + "+00:00" if from_date else None,
        # Inclusive end day: everything before the next midnight.
        "to": datetime.combine(to_date + timedelta(days=1), time.min).isoformat() + "+00:00"
        if to_date
        else None,
        "category": category_id,
        "location": location_id,
        "period": period,
    }

    statuses = {
        row["status"]: row["count"]
        for row in db.execute(
            _MATCHING + "select status, count(*) as count from matching group by status", params
        ).fetchall()
    }
    by_status = [
        Count(key=value, label=STATUS_LABELS[value], count=statuses.get(value, 0))
        for value in STATUSES
    ]

    by_category = [
        Count(key=str(row["id"]) if row["id"] else None, label=row["name"], count=row["count"])
        for row in db.execute(
            _MATCHING
            + """
            select c.id, coalesce(c.name, 'No category yet') as name, count(*) as count
            from matching m left join public.categories c on c.id = m.category_id
            group by c.id, c.name
            order by count(*) desc, (c.id is null), c.name
            """,
            params,
        ).fetchall()
    ]

    by_location = [
        Count(key=str(row["id"]), label=row["name"], count=row["count"])
        for row in db.execute(
            _MATCHING
            + """
            select l.id, l.name, count(*) as count
            from matching m join public.locations l on l.id = m.location_id
            group by l.id, l.name
            order by count(*) desc, l.name
            """,
            params,
        ).fetchall()
    ]

    by_period = [
        PeriodCount(period_start=row["period_start"], count=row["count"])
        for row in db.execute(
            _MATCHING
            + """
            select (date_trunc(%(period)s, m.created_at at time zone 'UTC'))::date as period_start,
                   count(*) as count
            from matching m
            group by 1
            order by 1
            """,
            params,
        ).fetchall()
    ]

    times = db.execute(
        _MATCHING
        + """
        , first_resolved as (
            select m.id, extract(epoch from (min(h.created_at) - m.created_at)) / 3600 as hours
            from matching m
            join public.status_history h on h.report_id = m.id and h.to_status = 'resolved'
            group by m.id, m.created_at
        )
        select count(*) as resolved_count,
               avg(hours) as average_hours,
               percentile_cont(0.5) within group (order by hours) as median_hours,
               min(hours) as fastest_hours,
               max(hours) as slowest_hours
        from first_resolved
        """,
        params,
    ).fetchone()
    assert times is not None

    reopened = db.execute(
        _MATCHING
        + """
        select count(distinct m.id) as count
        from matching m
        join public.status_history h on h.report_id = m.id and h.to_status = 'reopened'
        """,
        params,
    ).fetchone()
    assert reopened is not None

    return Analytics(
        total=sum(statuses.values()),
        by_status=by_status,
        by_category=by_category,
        by_location=by_location,
        period=period,
        by_period=by_period,
        resolution=ResolutionTimes(
            resolved_count=times["resolved_count"],
            average_hours=_round(times["average_hours"]),
            median_hours=_round(times["median_hours"]),
            fastest_hours=_round(times["fastest_hours"]),
            slowest_hours=_round(times["slowest_hours"]),
        ),
        reopened_count=reopened["count"],
    )
