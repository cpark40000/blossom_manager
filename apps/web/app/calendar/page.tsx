"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import BottomNav from "../components/BottomNav";
import { ApiError, apiFetch, clubDateKey, clubMonthUtcRange, Event } from "../lib/api";

type SpecialDay = { date: string; label: string; kind: "HOLIDAY" | "FAMILY_DAY" };
const weekdays = ["일", "월", "화", "수", "목", "금", "토"];

export default function CalendarPage() {
  const router = useRouter();
  const [cursor, setCursor] = useState(() => new Date(`${clubDateKey(new Date())}T12:00:00`));
  const [events, setEvents] = useState<Event[]>([]);
  const [specialDays, setSpecialDays] = useState<SpecialDay[]>([]);
  const [error, setError] = useState("");
  const year = cursor.getFullYear();
  const month = cursor.getMonth();
  const todayKey = clubDateKey(new Date());

  function registrationDate(day: number): string {
    return `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
  }

  useEffect(() => {
    const { from, to } = clubMonthUtcRange(year, month + 1);
    Promise.all([
      apiFetch<Event[]>(`/events?from_at=${encodeURIComponent(from)}&to_at=${encodeURIComponent(to)}`),
      apiFetch<SpecialDay[]>(`/calendar/special-days?year=${year}`),
    ])
      .then(([loadedEvents, loadedSpecialDays]) => { setEvents(loadedEvents); setSpecialDays(loadedSpecialDays); })
      .catch(reason => {
        if (reason instanceof ApiError && reason.status === 401) router.replace("/login");
        else setError("일정을 불러오지 못했습니다. API 서버를 확인해주세요.");
      });
  }, [month, router, year]);

  const cells = useMemo(() => {
    const firstWeekday = new Date(year, month, 1).getDay();
    const lastDate = new Date(year, month + 1, 0).getDate();
    return [...Array(firstWeekday).fill(null), ...Array.from({ length: lastDate }, (_, i) => i + 1)];
  }, [month, year]);

  return <main className="calendar-page">
    <header className="page-heading calendar-heading"><div><p>{year}년 {month + 1}월</p><h1>블라썸 캘린더</h1><span>날짜를 눌러 일정을 등록하거나 확인하세요</span></div><img className="calendar-logo" src="/blossom-logo.png" alt="블라썸 풋살 로고" /></header>
    <div className="month-controls"><button type="button" aria-label={`${month === 0 ? year - 1 : year}년 ${month === 0 ? 12 : month}월로 이동`} onClick={() => setCursor(new Date(year, month - 1, 1))}><span aria-hidden="true">‹</span>이전</button><input
      className="month-input"
      type="month"
      aria-label="이동할 연도와 월 선택"
      value={`${year}-${String(month + 1).padStart(2, "0")}`}
      onChange={event => {
        const [selectedYear, selectedMonth] = event.target.value.split("-").map(Number);
        if (selectedYear && selectedMonth) setCursor(new Date(selectedYear, selectedMonth - 1, 1));
      }}
    /><button type="button" aria-label={`${month === 11 ? year + 1 : year}년 ${month === 11 ? 1 : month + 2}월로 이동`} onClick={() => setCursor(new Date(year, month + 1, 1))}>다음<span aria-hidden="true">›</span></button></div>
    <div className="calendar-legend" aria-label="일정 색상 안내"><span className="official">공식 일정</span><span className="unofficial">기타 일정</span><span className="family">패밀리 데이</span></div>
    {error && <p className="error">{error}</p>}
    <div className="calendar-weekdays">{weekdays.map(day => <span key={day}>{day}</span>)}</div>
    <div className="calendar">
      {cells.map((day, index) => {
        if (day === null) return <span key={`blank-${index}`} />;
        const dateKey = registrationDate(day);
        const dayEvents = events.filter(item => clubDateKey(new Date(item.start_at)) === dateKey);
        const daySpecials = specialDays.filter(item => item.date === dateKey);
        const weekday = new Date(year, month, day).getDay();
        const hasOfficialEvent = dayEvents.some(item => item.is_official_attendance);
        const scheduleClass = hasOfficialEvent
          ? "scheduled"
          : dayEvents.length
            ? "unofficial-scheduled"
            : "";
        const classes = [scheduleClass, dateKey === todayKey ? "today" : "", weekday === 0 ? "sunday" : "", weekday === 6 ? "saturday" : "", daySpecials.some(item => item.kind === "HOLIDAY") ? "holiday" : ""].filter(Boolean).join(" ");
        const dateDestination = dayEvents.length ? `/events/${dayEvents[0].id}` : `/events/new?date=${registrationDate(day)}`;
        const dateActionLabel = dayEvents.length ? "일정 상세" : "일정 등록";
        return <div className={classes} key={day}>
          <button className="calendar-day-button" aria-label={`${registrationDate(day)} ${dateActionLabel}`} aria-current={dateKey === todayKey ? "date" : undefined} onClick={() => router.push(dateDestination)} />
          <b>{day}</b>
          {daySpecials.map(item => <span className={item.kind === "HOLIDAY" ? "holiday-label" : "family-label"} key={item.kind}>{item.label}</span>)}
          {dayEvents.map(item => <Link className="calendar-event" href={`/events/${item.id}`} key={item.id}>{item.title}</Link>)}
        </div>;
      })}
    </div>
    {!error && events.length === 0 && <p className="empty">이 달에 등록된 일정이 없습니다.</p>}
    <BottomNav />
  </main>;
}
