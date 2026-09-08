"use client";

import { FormEvent, Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { ApiError, apiFetch, Event } from "../../lib/api";

const venues = ["나노파크", "H1정문", "H1도로", "H3옥상", "중동", "기타"] as const;

function localDateValue(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function NewEventForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  const requestedDate = searchParams.get("date");
  const eventDate = requestedDate && /^\d{4}-\d{2}-\d{2}$/.test(requestedDate) ? requestedDate : localDateValue(tomorrow);
  const [title, setTitle] = useState("훈련");
  const [eventType, setEventType] = useState("TRAINING");
  const [startAt, setStartAt] = useState(`${eventDate}T19:00`);
  const [venue, setVenue] = useState<(typeof venues)[number]>("나노파크");
  const [customVenue, setCustomVenue] = useState("");
  const [description, setDescription] = useState("");
  const [official, setOfficial] = useState(true);
  const [lesson, setLesson] = useState(false);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault(); setSaving(true); setError("");
    try {
      const venueText = venue === "기타" ? customVenue.trim() : venue;
      const startDate = new Date(startAt);
      const created = await apiFetch<Event>("/events", {
        method: "POST",
        body: JSON.stringify({
          title, event_type: eventType,
          start_at: startDate.toISOString(), end_at: new Date(startDate.getTime() + 2 * 60 * 60 * 1000).toISOString(),
          venue_text: venueText || null, description: description || null,
          is_official_attendance: official, lesson_enabled: lesson,
        }),
      });
      router.replace(`/events/${created.id}`);
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) router.replace("/login");
      else setError(reason instanceof Error ? reason.message : "일정을 저장하지 못했습니다.");
    } finally { setSaving(false); }
  }

  function changeEventType(value: string) {
    setEventType(value);
    setLesson(value === "LESSON");
    setOfficial(value === "TRAINING" || value === "LESSON");
  }

  return <main><header><p>새 일정</p><h1>일정 등록</h1></header>
    <form className="card form" onSubmit={submit}>
      <label>일정명<input value={title} onChange={e => setTitle(e.target.value)} required /></label>
      <label>유형<select value={eventType} onChange={e => changeEventType(e.target.value)}><option value="TRAINING">훈련</option><option value="LESSON">강습</option><option value="FRIENDLY_MATCH">친선 경기</option><option value="TOURNAMENT">대회</option><option value="ETC">기타</option></select></label>
      <label>시작 일시<input type="datetime-local" value={startAt} onChange={e => setStartAt(e.target.value)} required /></label>
      <label>구장<select value={venue} onChange={e => setVenue(e.target.value as (typeof venues)[number])}>{venues.map(item => <option value={item} key={item}>{item}</option>)}</select></label>
      {venue === "기타" && <label>기타 구장<input value={customVenue} onChange={e => setCustomVenue(e.target.value)} placeholder="구장명 또는 주소를 입력해주세요" required /></label>}
      <label>설명<textarea value={description} onChange={e => setDescription(e.target.value)} /></label>
      <label className="check"><input type="checkbox" checked={official} onChange={e => setOfficial(e.target.checked)} /> 공식 출석 일정</label>
      <label className="check"><input type="checkbox" checked={lesson} onChange={e => setLesson(e.target.checked)} /> 강습 보너스 적용</label>
      {error && <p className="error">{error}</p>}
      <button disabled={saving}>{saving ? "저장 중…" : "일정 저장"}</button>
      <Link className="secondary-button" href="/calendar">취소</Link>
    </form>
  </main>;
}

export default function NewEventPage() {
  return <Suspense fallback={<main><p>일정 등록 화면을 불러오는 중…</p></main>}><NewEventForm /></Suspense>;
}
