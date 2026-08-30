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


def calculate_attendance_rate(joined_at: date, excluded: bool, events: list[tuple[str, date, bool, EventStatus]], records: dict[str, AttendanceStatus]) -> AttendanceRate:
    if excluded:
        return AttendanceRate(0, 0)
    eligible = [event_id for event_id, event_date, official, status in events if event_date >= joined_at and official and status != EventStatus.CANCELLED]
    attended = sum(records.get(event_id) == AttendanceStatus.PRESENT for event_id in eligible)
    return AttendanceRate(len(eligible), attended)
