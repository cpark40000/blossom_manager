"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import BottomNav from "./components/BottomNav";
import { ApiError, apiFetch, Event, formatEventDate } from "./lib/api";

type Dashboard = { attendance_unconfirmed: number; duty_unassigned: number; photo_count: number; award_winner_count: number; upcoming_events: Event[] };

export default function HomePage() {
  const router = useRouter();
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    apiFetch<Dashboard>("/dashboard")
      .then(setDashboard)
      .catch(reason => reason instanceof ApiError && reason.status === 401 ? router.replace("/login") : setError("일정을 불러오지 못했습니다."));
  }, [router]);
  const events = dashboard?.upcoming_events ?? [];
  const next = events[0];
  return <main>
    <header><p>블라썸 풋살</p><h1>다가오는 일정</h1></header>
    {next ? <section className="card"><strong>{next.title} · {formatEventDate(next.start_at)}</strong><p>{next.venue_text || "구장 미정"} · {next.is_official_attendance ? "공식 일정" : "출석 제외"}{next.lesson_enabled ? " · 강습" : ""}</p><Link className="button" href={`/events/${next.id}`}>일정 보기</Link></section> : <section className="card"><strong>예정된 일정이 없습니다.</strong><p>캘린더에서 첫 일정을 등록해주세요.</p><Link className="button" href="/events/new">일정 등록</Link></section>}
    {error && <p className="error">{error}</p>}
    <section><h2>운영 현황</h2><div className="grid"><Link href="/attendance"><span>출석 미확정</span><strong>{dashboard?.attendance_unconfirmed ?? 0}건</strong></Link><Link href={next ? `/events/${next.id}` : "/calendar"}><span>당번 미지정</span><strong>{dashboard?.duty_unassigned ?? 0}건</strong></Link><Link href={next ? `/events/${next.id}` : "/calendar"}><span>업로드 사진</span><strong>{dashboard?.photo_count ?? 0}장</strong></Link><Link href="/statistics"><span>이달 출석왕</span><strong>{dashboard?.award_winner_count ? `${dashboard.award_winner_count}명` : "미정"}</strong></Link></div></section>
    <section><h2>다가오는 일정</h2>{events.map(event => <Link className="event event-link" href={`/events/${event.id}`} key={event.id}><span>{event.title}</span><small>{formatEventDate(event.start_at)}</small></Link>)}</section>
    <BottomNav />
  </main>;
}
