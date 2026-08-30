from datetime import date, timedelta

import holidays


def korean_public_holidays(years: list[int]) -> dict[date, str]:
    return dict(holidays.country_holidays("KR", years=years, language="ko"))


def family_day_for_month(year: int, month: int, public_holiday_dates: set[date]) -> date:
    twenty_first = date(year, month, 21)
    sunday = twenty_first - timedelta(days=(twenty_first.weekday() + 1) % 7)
    candidate = sunday + timedelta(days=5)
    while candidate in public_holiday_dates:
        candidate -= timedelta(days=7)
    return candidate


def calendar_special_days(year: int) -> list[dict[str, str]]:
    related_years = [year - 1, year, year + 1]
    public_holidays = korean_public_holidays(related_years)
    public_dates = set(public_holidays)
    result = [
        {"date": day.isoformat(), "label": label, "kind": "HOLIDAY"}
        for day, label in public_holidays.items()
        if day.year == year
    ]
    family_dates = {
        family_day_for_month(source_year, month, public_dates)
        for source_year in related_years
        for month in range(1, 13)
    }
    result.extend(
        {"date": day.isoformat(), "label": "패밀리 데이", "kind": "FAMILY_DAY"}
        for day in family_dates
        if day.year == year
    )
    return sorted(result, key=lambda item: (item["date"], item["kind"]))
