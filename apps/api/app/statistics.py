from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from app.models import AttendanceStatus, EventStatus


@dataclass(frozen=True)
class AttendanceRate:
    eligible_events: int
    attended_events: int

    @property
    def rate(self) -> float:
        return self.attended_events / self.eligible_events if self.eligible_events else 0.0


def calculate_attendance_rate(excluded: bool, events: list[tuple[str, date, bool, EventStatus]], records: dict[str, AttendanceStatus]) -> AttendanceRate:
    if excluded:
        return AttendanceRate(0, 0)
    eligible_events = {
        event_id: event_date
        for event_id, event_date, official, status in events
        if official and status != EventStatus.CANCELLED
    }
    eligible_dates = set(eligible_events.values())
    attended_dates = {
        event_date
        for event_id, event_date in eligible_events.items()
        if records.get(event_id) == AttendanceStatus.PRESENT
    }
    return AttendanceRate(len(eligible_dates), len(attended_dates))
