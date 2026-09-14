from datetime import date

from app.models import AttendanceStatus, EventStatus
from app.statistics import calculate_attendance_rate


def test_attendance_rate_uses_official_dates_regardless_of_join_date() -> None:
    result = calculate_attendance_rate(
        False,
        [
            ("first", date(2026, 8, 1), True, EventStatus.COMPLETED),
            ("same-day", date(2026, 8, 1), True, EventStatus.COMPLETED),
            ("official", date(2026, 8, 12), True, EventStatus.COMPLETED),
            ("cancelled", date(2026, 8, 15), True, EventStatus.CANCELLED),
            ("friendly", date(2026, 8, 16), False, EventStatus.COMPLETED),
        ],
        {"same-day": AttendanceStatus.PRESENT, "official": AttendanceStatus.PRESENT},
    )
    assert (result.eligible_events, result.attended_events, result.rate) == (2, 2, 1.0)
