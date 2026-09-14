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
  is_manual: boolean;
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
  const [selectedMemberIds, setSelectedMemberIds] = useState<string[]>([]);
  const [addingMember, setAddingMember] = useState(false);
  const [imageUrl, setImageUrl] = useState("");
  const [message, setMessage] = useState("");
  const [savingSelection, setSavingSelection] = useState(false);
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
      const activeMembers = loadedMembers.filter(member => member.status === "ACTIVE").sort((a, b) => a.name.localeCompare(b.name, "ko"));
      const activeMemberIds = new Set(activeMembers.map(member => member.id));
      setEvent(loadedEvent); setRecognition(loaded);
      setMembers(activeMembers);
      setSelectedMemberIds(Array.from(new Set(loaded.candidates.flatMap(candidate => {
        if (candidate.review_status === "REJECTED") return [];
        const memberId = candidate.reviewed_member_id || candidate.predicted_member_id;
        return memberId && activeMemberIds.has(memberId) ? [memberId] : [];
      }))));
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
  const unknownFaceCount = recognition?.candidates.filter(candidate => !candidate.is_manual && !candidate.predicted_member_id).length ?? 0;
  const restingFaceCount = recognition?.candidates.filter(candidate => !candidate.is_manual && candidate.predicted_member_id && !memberById[candidate.predicted_member_id]).length ?? 0;
  const excludedFaceCount = unknownFaceCount + restingFaceCount;
  const availableMembers = members.filter(member => !selectedMemberIds.includes(member.id));

  async function updateSelection(memberIds: string[]) {
    if (!recognition || savingSelection) return;
    setSavingSelection(true); setMessage("");
    try {
      const updated = await apiFetch<Recognition>(`/recognitions/${recognitionId}/selection`, {
        method: "PUT", body: JSON.stringify({ member_ids: memberIds }),
      });
      setRecognition(updated);
      setSelectedMemberIds(memberIds);
      setAddingMember(false);
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "참석 후보를 저장하지 못했습니다."); }
    finally { setSavingSelection(false); }
  }

  async function stageAttendance() {
    if (!recognition) return;
    setStaging(true); setMessage("");
    try {
      await apiFetch<Recognition>(`/recognitions/${recognition.id}/selection`, {
        method: "PUT", body: JSON.stringify({ member_ids: selectedMemberIds }),
      });
      await apiFetch(`/recognitions/${recognition.id}/stage-attendance`, { method: "POST" });
      router.push(`/events/${id}/attendance`);
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "출석 후보를 전달하지 못했습니다."); }
    finally { setStaging(false); }
  }

  if (!event || !recognition) return <main><p>{message || "얼굴 후보를 불러오는 중…"}</p><Link href={`/events/${id}`}>일정 상세로</Link></main>;
  const imageWidth = recognition.image_width || 1;
  const imageHeight = recognition.image_height || 1;
  return <main><header><p>AI 후보 · 관리자 검토 필수</p><h1>참석 후보 검토</h1></header>
    <section className="card"><strong>{event.title}</strong><p>참석 후보 {selectedMemberIds.length}명{excludedFaceCount > 0 ? ` · 후보에서 제외된 얼굴 ${excludedFaceCount}명` : ""}</p><p>잘못 포함된 사람은 ×로 제외하고, 빠진 사람은 + 회원 추가로 선택해주세요. 이 화면의 선택은 공식 출석이 아니며 수동 출석 화면에서 다시 확정합니다.</p></section>
    <div className="recognition-image-wrap" style={{ aspectRatio: `${imageWidth}/${imageHeight}` }}>
      {imageUrl && <img src={imageUrl} alt="출석 후보 검토 사진" />}
    </div>
    <section className="candidate-member-section"><h2>참석 후보</h2><div className="candidate-member-grid">{selectedMemberIds.map(memberId => <div className="candidate-member-button" key={memberId}><span>{memberById[memberId]?.name ?? "알 수 없는 회원"}</span><button type="button" aria-label={`${memberById[memberId]?.name ?? "회원"} 삭제`} disabled={savingSelection} onClick={() => updateSelection(selectedMemberIds.filter(id => id !== memberId))}>×</button></div>)}<button className="candidate-member-add" type="button" disabled={savingSelection || availableMembers.length === 0} onClick={() => setAddingMember(current => !current)}>+ 회원 추가</button></div>
      {addingMember && <div className="candidate-member-picker"><select aria-label="추가할 회원" defaultValue="" disabled={savingSelection} onChange={change => { if (change.target.value) updateSelection([...selectedMemberIds, change.target.value]); }}><option value="">회원 선택</option>{availableMembers.map(member => <option value={member.id} key={member.id}>{member.name}</option>)}</select><button type="button" onClick={() => setAddingMember(false)}>취소</button></div>}
      {excludedFaceCount > 0 && <p className="muted">AI가 이름을 찾지 못했거나 현재 휴식 중인 얼굴 {excludedFaceCount}명은 후보에 포함하지 않았습니다. 사진에서 참석자를 확인한 뒤 필요한 회원을 추가해주세요.</p>}
    </section>
    {message && <p className="notice">{message}</p>}
    <button className="full-button" type="button" disabled={staging || savingSelection} onClick={stageAttendance}>{staging ? "전달 중…" : `출석 화면에서 ${selectedMemberIds.length}명 최종 확인`}</button>
    <Link className="secondary-button" href={`/events/${id}`}>일정 상세로</Link>
  </main>;
}
