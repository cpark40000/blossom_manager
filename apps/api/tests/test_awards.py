from datetime import date

from app.awards import AwardAttendance, AwardEvent, AwardMember, award_period_bounds, calculate_award_scores, rank_award_candidates
from app.models import AttendanceStatus, EventStatus


def test_award_period_runs_from_previous_month_21_to_current_month_20() -> None:
    period_start, period_end = award_period_bounds(2026, 9)
    assert period_start == date(2026, 8, 21)
    assert period_end == date(2026, 9, 20)

    events = [
        AwardEvent("before", date(2026, 8, 20), True, False, EventStatus.COMPLETED),
        AwardEvent("start", date(2026, 8, 21), True, False, EventStatus.COMPLETED),
        AwardEvent("end", date(2026, 9, 20), True, False, EventStatus.COMPLETED),
        AwardEvent("after", date(2026, 9, 21), True, False, EventStatus.COMPLETED),
    ]
    records = [AwardAttendance("member", event.id, AttendanceStatus.PRESENT) for event in events]
    scores = calculate_award_scores(
        [AwardMember("member", date(2026, 1, 1))],
        events,
        records,
        period_start,
        period_end,
        set(),
        {},
    )
    assert scores[0].score == 2.0


def test_award_excludes_unofficial_and_selects_previous_month_tiebreak() -> None:
    members = [AwardMember("a", date(2026, 8, 20)), AwardMember("b", date(2026, 1, 1)), AwardMember("coach", date(2026, 1, 1), is_director_or_coach=True)]
    events = [AwardEvent("official", date(2026, 8, 22), True, True, EventStatus.COMPLETED), AwardEvent("friendly", date(2026, 8, 23), False, False, EventStatus.COMPLETED)]
    records = [AwardAttendance("a", "official", AttendanceStatus.PRESENT), AwardAttendance("a", "friendly", AttendanceStatus.PRESENT), AwardAttendance("b", "official", AttendanceStatus.PRESENT), AwardAttendance("coach", "official", AttendanceStatus.PRESENT)]
    scores = calculate_award_scores(members, events, records, date(2026, 8, 1), date(2026, 8, 31), set(), {"a": 2.0, "b": 3.0})
    ranked = rank_award_candidates(scores)
    assert [item.member_id for item in ranked] == ["b", "a"]
    assert ranked[0].score == 1.5


def test_member_joining_after_award_month_is_not_eligible() -> None:
    scores = calculate_award_scores(
        [AwardMember("future", date(2026, 9, 1))],
        [],
        [],
        date(2026, 8, 1),
        date(2026, 8, 31),
        set(),
        {},
    )
    assert scores[0].eligible is False
    assert scores[0].exclusion_reason == "NOT_JOINED"


def test_recent_winner_is_excluded_during_cooldown() -> None:
    scores = calculate_award_scores(
        [AwardMember("winner", date(2026, 1, 1))],
        [],
        [],
        date(2026, 8, 1),
        date(2026, 8, 31),
        {"winner"},
        {},
    )
    assert scores[0].eligible is False
    assert scores[0].exclusion_reason == "COOLDOWN"
