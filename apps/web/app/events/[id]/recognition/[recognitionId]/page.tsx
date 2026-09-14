"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { ApiError, apiFetch, apiFetchBlob, Event, Member } from "../../../../lib/api";

type ReviewStatus = "PENDING" | "CONFIRMED" | "REJECTED";
type Candidate = {
  id: string;
  face_index: number;
  x: number;
  y: number;
  width: number;
  height: number;
  predicted_member_id: string | null;
  distance: number | null;
  review_status: ReviewStatus;
  reviewed_member_id: string | null;
};
type Recognition = {
  id: string;
  event_photo_id: string;
  status: "PROCESSING" | "READY" | "FAILED";
  image_width: number | null;
  image_height: number | null;
  error: string | null;
  candidates: Candidate[];
};

export default function RecognitionReviewPage() {
  const { id, recognitionId } = useParams<{ id: string; recognitionId: string }>();
  const router = useRouter();
  const [event, setEvent] = useState<Event | null>(null);
  const [recognition, setRecognition] = useState<Recognition | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [imageUrl, setImageUrl] = useState("");
  const [message, setMessage] = useState("");
  const [savingId, setSavingId] = useState<string | null>(null);
  const [staging, setStaging] = useState(false);

  useEffect(() => {
    Promise.all([
      apiFetch<Event>(`/events/${id}`),
      apiFetch<Recognition[]>(`/events/${id}/recognitions`),
      apiFetch<Member[]>("/members"),
      apiFetch<{ member: Member }>("/auth/me"),
    ]).then(([loadedEvent, recognitions, loadedMembers, session]) => {
      if (session.member.system_role !== "ADMIN" && session.member.system_role !== "OPERATOR") { router.replace(`/events/${id}`); return; }
      const loaded = recognitions.find(item => item.id === recognitionId);
      if (!loaded) { setMessage("얼굴 인식 결과를 찾지 못했습니다."); return; }
      setEvent(loadedEvent); setRecognition(loaded);
      setMembers(loadedMembers.filter(member => member.status === "ACTIVE").sort((a, b) => a.name.localeCompare(b.name, "ko")));
      setDrafts(Object.fromEntries(loaded.candidates.map(candidate => [candidate.id, candidate.reviewed_member_id || candidate.predicted_member_id || ""])));
    }).catch(cause => {
      if (cause instanceof ApiError && cause.status === 401) router.replace("/login");
      else setMessage(cause instanceof Error ? cause.message : "얼굴 후보를 불러오지 못했습니다.");
    });
  }, [id, recognitionId, router]);

  useEffect(() => {
    let objectUrl = "";
    if (!recognition) return;
    apiFetchBlob(`/photos/${recognition.event_photo_id}/content`).then(blob => {
      objectUrl = URL.createObjectURL(blob); setImageUrl(objectUrl);
    }).catch(cause => setMessage(cause instanceof Error ? cause.message : "사진을 불러오지 못했습니다."));
    return () => { if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [recognition?.event_photo_id]);

  const memberById = useMemo(() => Object.fromEntries(members.map(member => [member.id, member])), [members]);
  const pendingCount = recognition?.candidates.filter(candidate => candidate.review_status === "PENDING").length ?? 0;
  const confirmedCount = recognition?.candidates.filter(candidate => candidate.review_status === "CONFIRMED").length ?? 0;

  async function review(candidate: Candidate, status: "CONFIRMED" | "REJECTED") {
    const memberId = status === "CONFIRMED" ? drafts[candidate.id] : null;
    if (status === "CONFIRMED" && !memberId) { setMessage("확인할 회원 이름을 선택해주세요."); return; }
    setSavingId(candidate.id); setMessage("");
    try {
      const updated = await apiFetch<Candidate>(`/recognitions/${recognitionId}/candidates/${candidate.id}`, {
        method: "PUT", body: JSON.stringify({ review_status: status, member_id: memberId }),
      });
      setRecognition(current => current && ({ ...current, candidates: current.candidates.map(item => item.id === updated.id ? updated : item) }));
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "검토 결과를 저장하지 못했습니다."); }
    finally { setSavingId(null); }
  }

  async function stageAttendance() {
    if (!recognition || pendingCount > 0 || confirmedCount === 0) return;
    setStaging(true); setMessage("");
    try {
      await apiFetch(`/recognitions/${recognition.id}/stage-attendance`, { method: "POST" });
      router.push(`/events/${id}/attendance`);
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "출석 후보를 전달하지 못했습니다."); }
    finally { setStaging(false); }
  }

  if (!event || !recognition) return <main><p>{message || "얼굴 후보를 불러오는 중…"}</p><Link href={`/events/${id}`}>일정 상세로</Link></main>;
  const imageWidth = recognition.image_width || 1;
  const imageHeight = recognition.image_height || 1;
  return <main><header><p>AI 후보 · 관리자 검토 필수</p><h1>참석 후보 검토</h1></header>
    <section className="card"><strong>{event.title}</strong><p>후보 {recognition.candidates.length}명 · 확인 {confirmedCount}명 · 남음 {pendingCount}명</p><p>이 화면의 선택은 공식 출석이 아닙니다. 모든 얼굴을 검토한 뒤 수동 출석 화면에서 다시 확정합니다.</p></section>
    <div className="recognition-image-wrap" style={{ aspectRatio: `${imageWidth}/${imageHeight}` }}>
      {imageUrl && <img src={imageUrl} alt="출석 후보 검토 사진" />}
      {recognition.candidates.map((candidate, index) => <button type="button" key={candidate.id} className={`face-box ${candidate.review_status.toLowerCase()}${selectedId === candidate.id ? " selected" : ""}`} aria-label={`${index + 1}번 얼굴`} style={{ left: `${candidate.x / imageWidth * 100}%`, top: `${candidate.y / imageHeight * 100}%`, width: `${candidate.width / imageWidth * 100}%`, height: `${candidate.height / imageHeight * 100}%` }} onClick={() => setSelectedId(candidate.id)}><span>{index + 1}</span></button>)}
    </div>
    <div className="candidate-review-list">{recognition.candidates.map((candidate, index) => {
      const suggested = candidate.predicted_member_id ? memberById[candidate.predicted_member_id]?.name : null;
      const confirmedElsewhere = new Set(recognition.candidates.filter(item => item.id !== candidate.id && item.review_status === "CONFIRMED" && item.reviewed_member_id).map(item => item.reviewed_member_id));
      return <article className={selectedId === candidate.id ? "selected" : ""} key={candidate.id} onClick={() => setSelectedId(candidate.id)}><div><b>얼굴 {index + 1}</b><small>{suggested ? `추천: ${suggested}` : "추천 없음"}</small></div><select aria-label={`${index + 1}번 회원`} value={drafts[candidate.id] || ""} onChange={change => setDrafts(current => ({ ...current, [candidate.id]: change.target.value }))}><option value="">회원 선택</option>{members.map(member => <option disabled={confirmedElsewhere.has(member.id)} value={member.id} key={member.id}>{member.name}</option>)}</select><div className="candidate-review-actions"><button type="button" className={candidate.review_status === "REJECTED" ? "active reject" : ""} disabled={savingId !== null} onClick={() => review(candidate, "REJECTED")}>제외</button><button type="button" className={candidate.review_status === "CONFIRMED" ? "active" : ""} disabled={savingId !== null || !drafts[candidate.id]} onClick={() => review(candidate, "CONFIRMED")}>{savingId === candidate.id ? "저장 중…" : candidate.review_status === "CONFIRMED" ? "확인 완료" : "회원 확인"}</button></div></article>;
    })}</div>
    {message && <p className="notice">{message}</p>}
    <button className="full-button" type="button" disabled={pendingCount > 0 || confirmedCount === 0 || staging} onClick={stageAttendance}>{staging ? "전달 중…" : pendingCount > 0 ? `남은 후보 ${pendingCount}명 검토 필요` : `출석 화면에서 ${confirmedCount}명 최종 확인`}</button>
    <Link className="secondary-button" href={`/events/${id}`}>일정 상세로</Link>
  </main>;
}
