"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { ApiError, apiFetch, Event } from "../../lib/api";

function localInputValue(date: Date): string {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}

export default function NewEventPage() {
  const router = useRouter();
  const initialStart = new Date(Date.now() + 24 * 60 * 60 * 1000);
  initialStart.setHours(20, 0, 0, 0);
  const [title, setTitle] = useState("훈련");
  const [eventType, setEventType] = useState("TRAINING");
  const [startAt, setStartAt] = useState(localInputValue(initialStart));
  const [endAt, setEndAt] = useState(localInputValue(new Date(initialStart.getTime() + 2 * 60 * 60 * 1000)));
  const [venueText, setVenueText] = useState("");
  const [description, setDescription] = useState("");
  const [official, setOfficial] = useState(true);
  const [lesson, setLesson] = useState(false);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault(); setSaving(true); setError("");
    try {
      const created = await apiFetch<Event>("/events", {
        method: "POST",
        body: JSON.stringify({
          title, event_type: eventType,
          start_at: new Date(startAt).toISOString(), end_at: new Date(endAt).toISOString(),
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

  return <main><header><p>새 일정</p><h1>일정 등록</h1></header>
    <form className="card form" onSubmit={submit}>
      <label>일정명<input value={title} onChange={e => setTitle(e.target.value)} required /></label>
      <label>유형<select value={eventType} onChange={e => setEventType(e.target.value)}><option value="TRAINING">훈련</option><option value="LESSON">강습</option><option value="FRIENDLY_MATCH">친선 경기</option><option value="TOURNAMENT">대회</option><option value="ETC">기타</option></select></label>
      <label>시작<input type="datetime-local" value={startAt} onChange={e => setStartAt(e.target.value)} required /></label>
      <label>종료<input type="datetime-local" value={endAt} onChange={e => setEndAt(e.target.value)} required /></label>
      <label>구장<input value={venueText} onChange={e => setVenueText(e.target.value)} placeholder="구장명 또는 주소" /></label>
      <label>설명<textarea value={description} onChange={e => setDescription(e.target.value)} /></label>
      <label className="check"><input type="checkbox" checked={official} onChange={e => setOfficial(e.target.checked)} /> 공식 출석 일정</label>
      <label className="check"><input type="checkbox" checked={lesson} onChange={e => setLesson(e.target.checked)} /> 강습 보너스 적용</label>
      {error && <p className="error">{error}</p>}
      <button disabled={saving}>{saving ? "저장 중…" : "일정 저장"}</button>
      <Link className="secondary-button" href="/calendar">취소</Link>
    </form>
  </main>;
}
