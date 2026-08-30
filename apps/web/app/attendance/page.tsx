"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import BottomNav from "../components/BottomNav";
import { ApiError, apiFetch, Event, formatEventDate } from "../lib/api";

export default function AttendancePage() {
  const router = useRouter();
  const [events, setEvents] = useState<Event[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    apiFetch<Event[]>("/events").then(items => setEvents(items.filter(item => item.is_official_attendance && item.status !== "CANCELLED").reverse()))
      .catch(reason => reason instanceof ApiError && reason.status === 401 ? router.replace("/login") : setError("일정을 불러오지 못했습니다."));
  }, [router]);
  return <main><header><p>공식 기록</p><h1>수동 출석</h1></header>
    {error && <p className="error">{error}</p>}
    {events.map(event => <Link className="event event-link" href={`/events/${event.id}/attendance`} key={event.id}><span>{event.title}</span><small>{formatEventDate(event.start_at)}</small></Link>)}
    {!error && events.length === 0 && <p className="empty">출석을 기록할 공식 일정이 없습니다.</p>}
    <BottomNav />
  </main>;
}
