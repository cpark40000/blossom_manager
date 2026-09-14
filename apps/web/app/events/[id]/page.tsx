"use client";

import Link from "next/link";
import { ChangeEvent, FormEvent, useEffect, useRef, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { ApiError, apiFetch, AttendanceRecord, clubDateKey, clubDateTimeLocalValue, clubDateTimeToIso, Event, formatEventDate, isFutureEventDate, Member } from "../../lib/api";
import DutyManager from "./DutyManager";

type Photo = { id: string; storage_key: string; created_at: string };
type Recognition = { id: string; event_photo_id: string; status: "PROCESSING" | "READY" | "FAILED"; error: string | null; candidates: unknown[] };
const venueOptions = ["나노파크", "H1정문", "H1도로", "H3옥상", "중동", "기타"] as const;
type VenueOption = (typeof venueOptions)[number];
type EditForm = {
  title: string;
  event_type: string;
  start_at: string;
  venue: VenueOption;
  custom_venue: string;
  description: string;
  is_official_attendance: boolean;
  lesson_enabled: boolean;
};

export default function EventDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [event, setEvent] = useState<Event | null>(null);
  const [me, setMe] = useState<Member | null>(null);
  const [photos, setPhotos] = useState<Photo[]>([]);
  const [members, setMembers] = useState<Member[]>([]);
  const [attendance, setAttendance] = useState<AttendanceRecord[]>([]);
  const [recognitions, setRecognitions] = useState<Recognition[]>([]);
  const [recognitionsLoaded, setRecognitionsLoaded] = useState(false);
  const [recognizingPhotoId, setRecognizingPhotoId] = useState<string | null>(null);
  const [failedRecognitionPhotoIds, setFailedRecognitionPhotoIds] = useState<string[]>([]);
  const automaticRecognitionAttempts = useRef(new Set<string>());
  const [deletingPhotoId, setDeletingPhotoId] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [editing, setEditing] = useState(false);
  const [savingEdit, setSavingEdit] = useState(false);
  const [editForm, setEditForm] = useState<EditForm | null>(null);

  useEffect(() => {
    Promise.all([
      apiFetch<Event>(`/events/${id}`),
      apiFetch<{ member: Member }>("/auth/me"),
      apiFetch<Photo[]>(`/events/${id}/photos`),
      apiFetch<Member[]>("/members"),
      apiFetch<AttendanceRecord[]>(`/events/${id}/attendance`),
    ]).then(([loadedEvent, session, loadedPhotos, loadedMembers, loadedAttendance]) => {
      setEvent(loadedEvent); setMe(session.member); setPhotos(loadedPhotos); setMembers(loadedMembers); setAttendance(loadedAttendance);
      if (session.member.system_role === "ADMIN" || session.member.system_role === "OPERATOR") {
        apiFetch<Recognition[]>(`/events/${id}/recognitions`).then(setRecognitions).catch(() => setRecognitions([])).finally(() => setRecognitionsLoaded(true));
      } else setRecognitionsLoaded(true);
    }).catch(reason => {
      if (reason instanceof ApiError && reason.status === 401) router.replace("/login");
      else setMessage("일정 정보를 불러오지 못했습니다.");
    });
  }, [id, router]);

  useEffect(() => {
    if (!recognitionsLoaded || recognizingPhotoId || (me?.system_role !== "ADMIN" && me?.system_role !== "OPERATOR")) return;
    const photo = photos.find(item =>
      !recognitions.some(recognition => recognition.event_photo_id === item.id)
      && !automaticRecognitionAttempts.current.has(item.id)
      && !failedRecognitionPhotoIds.includes(item.id)
    );
    if (!photo) return;
    automaticRecognitionAttempts.current.add(photo.id);
    recognizePhoto(photo.id);
  }, [failedRecognitionPhotoIds, me, photos, recognizingPhotoId, recognitions, recognitionsLoaded]);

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

  async function recognizePhoto(photoId: string) {
    if (recognizingPhotoId) return;
    setRecognizingPhotoId(photoId); setMessage("");
    setFailedRecognitionPhotoIds(current => current.filter(id => id !== photoId));
    try {
      const recognition = await apiFetch<Recognition>(`/photos/${photoId}/recognitions`, { method: "POST" });
      setRecognitions(current => [recognition, ...current.filter(item => item.id !== recognition.id)]);
      setMessage(recognition.status === "READY" ? `얼굴 후보 ${recognition.candidates.length}개를 만들었습니다.` : recognition.error || "얼굴 후보 생성에 실패했습니다.");
    } catch (reason) {
      setFailedRecognitionPhotoIds(current => current.includes(photoId) ? current : [...current, photoId]);
      setMessage(reason instanceof Error ? reason.message : "얼굴 후보를 만들지 못했습니다.");
    }
    finally { setRecognizingPhotoId(null); }
  }

  async function deletePhoto(photo: Photo) {
    if (deletingPhotoId || !window.confirm("이 사진과 생성된 얼굴 후보를 삭제할까요? 이미 확정한 공식 출석은 유지됩니다.")) return;
    setDeletingPhotoId(photo.id); setMessage("");
    try {
      await apiFetch(`/events/${id}/photos/${photo.id}`, { method: "DELETE" });
      setPhotos(current => current.filter(item => item.id !== photo.id));
      setRecognitions(current => current.filter(item => item.event_photo_id !== photo.id));
      setMessage("사진을 삭제했습니다.");
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "사진을 삭제하지 못했습니다."); }
    finally { setDeletingPhotoId(null); }
  }

  function beginEdit() {
    if (!event) return;
    const venue = venueOptions.includes(event.venue_text as VenueOption) && event.venue_text !== "기타" ? event.venue_text as VenueOption : "기타";
    setEditForm({
      title: event.title,
      event_type: event.event_type,
      start_at: clubDateTimeLocalValue(event.start_at),
      venue,
      custom_venue: venue === "기타" ? event.venue_text ?? "" : "",
      description: event.description ?? "",
      is_official_attendance: event.is_official_attendance,
      lesson_enabled: event.lesson_enabled,
    });
    setMessage("");
    setEditing(true);
  }

  async function saveEdit(formEvent: FormEvent) {
    formEvent.preventDefault();
    if (!event || !editForm) return;
    setSavingEdit(true); setMessage("");
    try {
      const startAt = new Date(clubDateTimeToIso(editForm.start_at));
      const duration = Math.max(new Date(event.end_at).getTime() - new Date(event.start_at).getTime(), 60 * 60 * 1000);
      const updated = await apiFetch<Event>(`/events/${id}`, {
        method: "PATCH",
        body: JSON.stringify({
          title: editForm.title,
          event_type: editForm.event_type,
          start_at: startAt.toISOString(),
          end_at: new Date(startAt.getTime() + duration).toISOString(),
          venue_text: editForm.venue === "기타" ? editForm.custom_venue.trim() || null : editForm.venue,
          description: editForm.description.trim() || null,
          is_official_attendance: editForm.is_official_attendance,
          lesson_enabled: editForm.lesson_enabled,
        }),
      });
      setEvent(updated); setEditing(false); setEditForm(null);
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "일정을 수정하지 못했습니다."); }
    finally { setSavingEdit(false); }
  }

  if (!event) return <main><p>{message || "일정을 불러오는 중…"}</p></main>;
  const canConfirm = me?.system_role === "ADMIN" || me?.system_role === "OPERATOR";
  const isFutureEvent = isFutureEventDate(event.start_at);
  const canEdit = me?.id === event.created_by || canConfirm;
  const canDelete = canEdit;
  const eventDate = clubDateKey(new Date(event.start_at));
  const expectedMemberIds = members
    .filter(member => member.status === "ACTIVE" && member.joined_at <= eventDate)
    .map(member => member.id);
  const confirmedMemberIds = new Set(
    attendance.filter(record => record.confirmed_at !== null).map(record => record.member_id),
  );
  const attendanceConfirmed = expectedMemberIds.length > 0
    && expectedMemberIds.every(memberId => confirmedMemberIds.has(memberId));
  const attendeeIds = new Set(attendance.filter(record => record.confirmed_at !== null && record.status === "PRESENT").map(record => record.member_id));
  const attendeeNames = members.filter(member => attendeeIds.has(member.id)).sort((left, right) => left.name.localeCompare(right.name, "ko")).map(member => member.name);
  return <main>
    <header><p>{formatEventDate(event.start_at)}</p><h1>{event.title}</h1></header>
    <section className="card detail-list">
      <p><b>구장</b><span>{event.venue_text || "미정"}</span></p>
      <p><b>출석 반영</b><span>{event.is_official_attendance ? "공식 일정" : "출석 제외"}</span></p>
      <p><b>강습</b><span>{event.lesson_enabled ? "0.5점 보너스" : "해당 없음"}</span></p>
      {event.description && <p><b>메모</b><span>{event.description}</span></p>}
      {canEdit && !editing && <button className="button event-detail-action" onClick={beginEdit}>일정 수정</button>}
    </section>
    {canEdit && editing && editForm && <form className="card form event-edit-form" onSubmit={saveEdit}>
      <label>일정명<input required value={editForm.title} onChange={change => setEditForm(current => current && ({ ...current, title: change.target.value }))} /></label>
      <label>유형<select value={editForm.event_type} onChange={change => setEditForm(current => current && ({
        ...current,
        event_type: change.target.value,
        lesson_enabled: change.target.value === "LESSON",
        is_official_attendance: change.target.value === "TRAINING" || change.target.value === "LESSON",
      }))}><option value="TRAINING">훈련</option><option value="LESSON">강습</option><option value="FRIENDLY_MATCH">친선 경기</option><option value="TOURNAMENT">대회</option><option value="ETC">기타</option></select></label>
      <label>시작 일시<input type="datetime-local" required value={editForm.start_at} onChange={change => setEditForm(current => current && ({ ...current, start_at: change.target.value }))} /></label>
      <label>구장<select value={editForm.venue} onChange={change => setEditForm(current => current && ({ ...current, venue: change.target.value as VenueOption }))}>{venueOptions.map(venue => <option value={venue} key={venue}>{venue}</option>)}</select></label>
      {editForm.venue === "기타" && <label>기타 구장<input required value={editForm.custom_venue} onChange={change => setEditForm(current => current && ({ ...current, custom_venue: change.target.value }))} /></label>}
      <label>메모<textarea value={editForm.description} onChange={change => setEditForm(current => current && ({ ...current, description: change.target.value }))} /></label>
      <label className="check"><input type="checkbox" checked={editForm.is_official_attendance} onChange={change => setEditForm(current => current && ({ ...current, is_official_attendance: change.target.checked }))} /> 공식 출석 일정</label>
      <label className="check"><input type="checkbox" checked={editForm.lesson_enabled} onChange={change => setEditForm(current => current && ({ ...current, lesson_enabled: change.target.checked }))} /> 강습 보너스 적용</label>
      <div className="edit-form-actions"><button type="button" className="edit-cancel-button" onClick={() => { setEditing(false); setEditForm(null); }}>취소</button><button disabled={savingEdit}>{savingEdit ? "저장 중…" : "수정 저장"}</button></div>
    </form>}
    <div className="attendance-methods"><section className="attendance-method-card"><h2>수동 출석 확정</h2>{attendanceConfirmed ? <div className="card detail-list attendance-summary">
      <p><b>참석 인원</b><span>{attendeeNames.length}명</span></p>
      <p><b>참석자</b><span>{attendeeNames.length ? attendeeNames.join(", ") : "없음"}</span></p>
      {canConfirm && !isFutureEvent && <Link className="button event-detail-action" href={`/events/${id}/attendance`}>출석 수정</Link>}
    </div> : canConfirm && !isFutureEvent ? <Link className="button" href={`/events/${id}/attendance`}>수동 출석 입력·확정</Link> : <p className="muted">{isFutureEvent ? "미래 일정은 당일부터 출석을 입력할 수 있습니다." : "아직 출석이 확정되지 않았습니다."}</p>}</section>
    <section className="attendance-method-card photo-attendance-card"><h2>사진 얼굴인식 출석 인정</h2><label className="upload-button event-detail-action">사진 업로드<input type="file" accept="image/*" onChange={upload} /></label><p className="muted">업로드 {photos.length}장 · 사진은 출석을 자동 확정하지 않습니다.</p>
      {canConfirm && photos.length > 0 && <div className="photo-recognition-list">{photos.map((photo, index) => {
        const recognition = recognitions.find(item => item.event_photo_id === photo.id);
        const failed = recognition?.status === "FAILED" || failedRecognitionPhotoIds.includes(photo.id);
        return <div key={photo.id}><span>사진 {photos.length - index}</span><div className="photo-recognition-actions">{recognition?.status === "READY" ? <Link href={`/events/${id}/recognition/${recognition.id}`}>사진 출석 확정</Link> : failed ? <button type="button" disabled={recognizingPhotoId !== null || deletingPhotoId !== null} onClick={() => recognizePhoto(photo.id)}>다시 확인</button> : <span className="photo-recognition-status">{recognizingPhotoId === photo.id ? "분석 중…" : "분석 준비 중…"}</span>}<button className="photo-delete-button" type="button" disabled={recognizingPhotoId !== null || deletingPhotoId !== null} onClick={() => deletePhoto(photo)}>{deletingPhotoId === photo.id ? "삭제 중…" : "삭제"}</button></div></div>;
      })}</div>}
    </section></div>
    {me && <DutyManager eventId={id} members={members.filter(member => member.status === "ACTIVE")} canRecordFulfillment={!isFutureEvent} />}
    {message && <p className="notice">{message}</p>}
    <div className="event-actions"><Link className="secondary-button" href="/calendar">캘린더로</Link>{canDelete && <button className="danger-button" onClick={deleteEvent} disabled={deleting}>{deleting ? "삭제 중…" : "일정 삭제"}</button>}</div>
  </main>;
}
