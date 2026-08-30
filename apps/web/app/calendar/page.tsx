"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import BottomNav from "../components/BottomNav";
import { ApiError, apiFetch, Event } from "../lib/api";

export default function CalendarPage() {
  const router = useRouter();
  const [cursor, setCursor] = useState(() => new Date());
  const [events, setEvents] = useState<Event[]>([]);
  const [error, setError] = useState("");
  const year = cursor.getFullYear();
  const month = cursor.getMonth();

  function registrationDate(day: number): string {
    return `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
  }

  useEffect(() => {
    const from = new Date(year, month, 1).toISOString();
    const to = new Date(year, month + 1, 1).toISOString();
    apiFetch<Event[]>(`/events?from_at=${encodeURIComponent(from)}&to_at=${encodeURIComponent(to)}`)
      .then(setEvents)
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

  return <main>
    <header className="page-heading"><div><p>{year}년 {month + 1}월</p><h1>캘린더</h1></div></header>
    <p className="calendar-guide">일정을 등록할 날짜를 눌러주세요.</p>
    <div className="month-controls"><button onClick={() => setCursor(new Date(year, month - 1, 1))}>이전</button><button onClick={() => setCursor(new Date())}>오늘</button><button onClick={() => setCursor(new Date(year, month + 1, 1))}>다음</button></div>
    {error && <p className="error">{error}</p>}
    <div className="calendar">
      {cells.map((day, index) => {
        if (day === null) return <span key={`blank-${index}`} />;
        const dayEvents = events.filter(item => new Date(item.start_at).getDate() === day);
        return <div className={dayEvents.length ? "scheduled" : ""} key={day}>
          <button className="calendar-day-button" aria-label={`${registrationDate(day)} 일정 등록`} onClick={() => router.push(`/events/new?date=${registrationDate(day)}`)} />
          <b>{day}</b>
          {dayEvents.map(item => <Link className="calendar-event" href={`/events/${item.id}`} key={item.id}>{item.title}</Link>)}
        </div>;
      })}
    </div>
    {!error && events.length === 0 && <p className="empty">이 달에 등록된 일정이 없습니다.</p>}
    <BottomNav />
  </main>;
}
