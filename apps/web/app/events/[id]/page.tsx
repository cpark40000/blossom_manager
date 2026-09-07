"use client";

import Link from "next/link";
import { ChangeEvent, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { ApiError, apiFetch, AttendanceRecord, Event, formatEventDate, isFutureEventDate, Member } from "../../lib/api";
import DutyManager from "./DutyManager";

type Photo = { id: string; storage_key: string; created_at: string };

export default function EventDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [event, setEvent] = useState<Event | null>(null);
  const [me, setMe] = useState<Member | null>(null);
  const [photos, setPhotos] = useState<Photo[]>([]);
  const [members, setMembers] = useState<Member[]>([]);
  const [attendance, setAttendance] = useState<AttendanceRecord[]>([]);
  const [message, setMessage] = useState("");
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    Promise.all([
      apiFetch<Event>(`/events/${id}`),
      apiFetch<{ member: Member }>("/auth/me"),
      apiFetch<Photo[]>(`/events/${id}/photos`),
      apiFetch<Member[]>("/members"),
      apiFetch<AttendanceRecord[]>(`/events/${id}/attendance`),
    ]).then(([loadedEvent, session, loadedPhotos, loadedMembers, loadedAttendance]) => {
      setEvent(loadedEvent); setMe(session.member); setPhotos(loadedPhotos); setMembers(loadedMembers); setAttendance(loadedAttendance);
    }).catch(reason => {
      if (reason instanceof ApiError && reason.status === 401) router.replace("/login");
      else setMessage("일정 정보를 불러오지 못했습니다.");
    });
  }, [id, router]);

  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    const body = new FormData(); body.append("file", file);
    setMessage("사진 업로드 중…");
    try {
      const photo = await apiFetch<Photo>(`/events/${id}/photos`, { method: "POST", body });
      setPhotos(current => [photo, ...current]); setMessage("사진을 업로드했습니다.");
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "업로드하지 못했습니다."); }
    event.target.value = "";
  }

  async function deleteEvent() {
    if (!window.confirm(`'${event?.title ?? "이 일정"}'을 삭제할까요? 출석·당번·사진 기록도 함께 삭제됩니다.`)) return;
    setDeleting(true); setMessage("");
    try {
      await apiFetch(`/events/${id}`, { method: "DELETE" });
      router.replace("/calendar");
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "일정을 삭제하지 못했습니다.");
      setDeleting(false);
    }
  }

  if (!event) return <main><p>{message || "일정을 불러오는 중…"}</p></main>;
  const canConfirm = me?.system_role === "ADMIN" || me?.system_role === "OPERATOR";
  const isFutureEvent = isFutureEventDate(event.start_at);
  const canDelete = me?.id === event.created_by || canConfirm;
  const attendanceConfirmed = attendance.some(record => record.confirmed_at !== null);
  const attendeeIds = new Set(attendance.filter(record => record.confirmed_at !== null && record.status === "PRESENT").map(record => record.member_id));
  const attendeeNames = members.filter(member => attendeeIds.has(member.id)).sort((left, right) => left.name.localeCompare(right.name, "ko")).map(member => member.name);
  return <main>
    <header><p>{formatEventDate(event.start_at)}</p><h1>{event.title}</h1></header>
    <section className="card detail-list">
      <p><b>구장</b><span>{event.venue_text || "미정"}</span></p>
      <p><b>출석 반영</b><span>{event.is_official_attendance ? "공식 일정" : "출석 제외"}</span></p>
      <p><b>강습</b><span>{event.lesson_enabled ? "0.5점 보너스" : "해당 없음"}</span></p>
      {event.description && <p><b>메모</b><span>{event.description}</span></p>}
    </section>
    <section><h2>출석</h2>{attendanceConfirmed ? <div className="card detail-list attendance-summary">
      <p><b>참석 인원</b><span>{attendeeNames.length}명</span></p>
      <p><b>참석자</b><span>{attendeeNames.length ? attendeeNames.join(", ") : "없음"}</span></p>
      {canConfirm && !isFutureEvent && <Link className="button" href={`/events/${id}/attendance`}>출석 수정</Link>}
    </div> : canConfirm && !isFutureEvent ? <Link className="button" href={`/events/${id}/attendance`}>수동 출석 입력·확정</Link> : <p className="muted">{isFutureEvent ? "미래 일정은 당일부터 출석을 입력할 수 있습니다." : "아직 출석이 확정되지 않았습니다."}</p>}</section>
    <section><h2>사진</h2><label className="upload-button">사진 업로드<input type="file" accept="image/*" onChange={upload} /></label><p className="muted">업로드 {photos.length}장 · 사진은 출석을 자동 확정하지 않습니다.</p></section>
    {me && <DutyManager eventId={id} members={members.filter(member => member.status === "ACTIVE")} role={me.system_role} canRecordFulfillment={!isFutureEvent} />}
    {message && <p className="notice">{message}</p>}
    <div className="event-actions"><Link className="secondary-button" href="/calendar">캘린더로</Link>{canDelete && <button className="danger-button" onClick={deleteEvent} disabled={deleting}>{deleting ? "삭제 중…" : "일정 삭제"}</button>}</div>
  </main>;
}
