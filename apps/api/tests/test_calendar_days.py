from datetime import date

from app.calendar_days import calendar_special_days, family_day_for_month


def test_family_day_is_friday_in_week_containing_twenty_first() -> None:
    assert family_day_for_month(2026, 8, set()) == date(2026, 8, 21)
    assert family_day_for_month(2026, 11, set()) == date(2026, 11, 20)
    assert family_day_for_month(2026, 6, set()) == date(2026, 6, 26)


def test_family_day_moves_to_previous_non_holiday_friday() -> None:
    public_holidays = {date(2026, 9, 25), date(2026, 9, 18)}
    assert family_day_for_month(2026, 9, public_holidays) == date(2026, 9, 11)


def test_calendar_days_include_korean_holidays_and_shifted_family_days() -> None:
    days = calendar_special_days(2026)
    by_key = {(item["date"], item["kind"]): item["label"] for item in days}
    assert by_key[("2026-09-25", "HOLIDAY")] == "추석"
    assert by_key[("2026-09-18", "FAMILY_DAY")] == "패밀리 데이"
    assert by_key[("2026-12-25", "HOLIDAY")] == "기독탄신일"
    assert by_key[("2026-12-18", "FAMILY_DAY")] == "패밀리 데이"
