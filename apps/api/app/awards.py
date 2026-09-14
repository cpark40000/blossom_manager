from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from app.models import AttendanceStatus, EventStatus


@dataclass(frozen=True)
class AwardMember:
    id: str
    joined_at: date
    active: bool = True
    excluded: bool = False
    is_director_or_coach: bool = False


@dataclass(frozen=True)
class AwardEvent:
    id: str
    occurred_on: date
    official: bool
    lesson_enabled: bool
    status: EventStatus


@dataclass(frozen=True)
class AwardAttendance:
    member_id: str
    event_id: str
    status: AttendanceStatus


@dataclass(frozen=True)
class AwardScore:
    member_id: str
    score: float
    previous_month_score: float
    eligible: bool
    exclusion_reason: str | None


def award_period_bounds(year: int, month: int) -> tuple[date, date]:
    award_month = date(year, month, 1)
    previous_month = award_month - timedelta(days=1)
    return previous_month.replace(day=21), award_month.replace(day=20)


def calculate_award_scores(members: list[AwardMember], events: list[AwardEvent], records: list[AwardAttendance], period_start: date, period_end: date, prior_winner_ids: set[str], previous_scores: dict[str, float]) -> list[AwardScore]:
    event_by_id = {event.id: event for event in events}
    result: list[AwardScore] = []
    for member in members:
        reason = None
        if not member.active:
            reason = "INACTIVE"
        elif member.joined_at > period_end:
            reason = "NOT_JOINED"
        elif member.excluded or member.is_director_or_coach:
            reason = "EXCLUDED_POSITION"
        elif member.id in prior_winner_ids:
            reason = "COOLDOWN"
        score = 0.0
        for record in records:
            event = event_by_id.get(record.event_id)
            if record.member_id != member.id or event is None or record.status != AttendanceStatus.PRESENT:
                continue
            if not (period_start <= event.occurred_on <= period_end) or not event.official or event.status == EventStatus.CANCELLED:
                continue
            score += 1.0 + (0.5 if event.lesson_enabled else 0.0)
        result.append(AwardScore(member.id, score, previous_scores.get(member.id, 0.0), reason is None, reason))
    return result


def rank_award_candidates(scores: list[AwardScore]) -> list[AwardScore]:
    return sorted((score for score in scores if score.eligible), key=lambda score: (score.score, score.previous_month_score), reverse=True)
