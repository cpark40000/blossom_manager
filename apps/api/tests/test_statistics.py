from datetime import date

from app.models import AttendanceStatus, EventStatus
from app.statistics import calculate_attendance_rate


def test_attendance_rate_excludes_cancelled_unofficial_and_pre_join_events() -> None:
    result = calculate_attendance_rate(date(2026, 8, 10), False, [("old", date(2026, 8, 1), True, EventStatus.COMPLETED), ("official", date(2026, 8, 12), True, EventStatus.COMPLETED), ("cancelled", date(2026, 8, 15), True, EventStatus.CANCELLED), ("friendly", date(2026, 8, 16), False, EventStatus.COMPLETED)], {"official": AttendanceStatus.PRESENT})
    assert (result.eligible_events, result.attended_events, result.rate) == (1, 1, 1.0)
