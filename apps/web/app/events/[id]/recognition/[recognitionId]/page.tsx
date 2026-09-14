"use client";

import Link from "next/link";
import { useEffect, useMemo, useState, type PointerEvent as ReactPointerEvent } from "react";
import { useParams, useRouter } from "next/navigation";
import { ApiError, apiFetch, apiFetchBlob, Event, formatEventDate, Member } from "../../../../lib/api";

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
type DraftBox = { startX: number; startY: number; endX: number; endY: number };
type ManualBox = { x: number; y: number; width: number; height: number };

const AMBIGUOUS_MEMBER_NAMES = new Set(["김나연", "김나정"]);

function candidateMemberId(candidate: Candidate): string | null {
  if (candidate.review_status === "REJECTED") return null;
  return candidate.reviewed_member_id || candidate.predicted_member_id;
}

function FaceCrop({ candidate, imageUrl, imageWidth, imageHeight }: {
  candidate: Pick<Candidate, "x" | "y" | "width" | "height">;
  imageUrl: string;
  imageWidth: number;
  imageHeight: number;
}) {
  if (!imageUrl || candidate.width <= 0 || candidate.height <= 0) return <div className="recognition-face-crop empty">직접<br />추가</div>;
  return <div className="recognition-face-crop"><img src={imageUrl} alt="감지된 얼굴" style={{
    width: `${imageWidth / candidate.width * 100}%`,
    height: `${imageHeight / candidate.height * 100}%`,
    left: `${-candidate.x / candidate.width * 100}%`,
    top: `${-candidate.y / candidate.height * 100}%`,
  }} /></div>;
}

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
  const [selectedCandidateId, setSelectedCandidateId] = useState<string | null>(null);
  const [drawingMode, setDrawingMode] = useState(false);
  const [draftBox, setDraftBox] = useState<DraftBox | null>(null);
  const [pendingManualBox, setPendingManualBox] = useState<ManualBox | null>(null);
  const [manualMemberId, setManualMemberId] = useState("");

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
      const eligibleMembers = loadedMembers.filter(member => member.status === "ACTIVE" || member.status === "RESTING").sort((a, b) => a.name.localeCompare(b.name, "ko"));
      const eligibleMemberIds = new Set(eligibleMembers.map(member => member.id));
      setEvent(loadedEvent); setRecognition(loaded);
      setMembers(eligibleMembers);
      setSelectedMemberIds(Array.from(new Set(loaded.candidates.flatMap(candidate => {
        if (candidate.review_status === "REJECTED") return [];
        const memberId = candidate.reviewed_member_id || candidate.predicted_member_id;
        return memberId && eligibleMemberIds.has(memberId) ? [memberId] : [];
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
  const availableMembers = members.filter(member => !selectedMemberIds.includes(member.id));

  function focusCandidate(candidateId: string) {
    setSelectedCandidateId(candidateId);
  }

  function imagePoint(event: ReactPointerEvent<HTMLDivElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    return {
      x: Math.round(Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)) * (recognition?.image_width || 1)),
      y: Math.round(Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height)) * (recognition?.image_height || 1)),
    };
  }

  function beginManualBox(event: ReactPointerEvent<HTMLDivElement>) {
    if (!drawingMode) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    const point = imagePoint(event);
    setDraftBox({ startX: point.x, startY: point.y, endX: point.x, endY: point.y });
  }

  function moveManualBox(event: ReactPointerEvent<HTMLDivElement>) {
    if (!drawingMode || !draftBox) return;
    const point = imagePoint(event);
    setDraftBox(current => current && ({ ...current, endX: point.x, endY: point.y }));
  }

  function finishManualBox(event: ReactPointerEvent<HTMLDivElement>) {
    if (!drawingMode || !draftBox) return;
    const point = imagePoint(event);
    const x = Math.min(draftBox.startX, point.x);
    const y = Math.min(draftBox.startY, point.y);
    const width = Math.abs(point.x - draftBox.startX);
    const height = Math.abs(point.y - draftBox.startY);
    setDraftBox(null);
    if (width < 12 || height < 12) { setMessage("얼굴을 포함하도록 조금 더 크게 드래그해주세요."); return; }
    setPendingManualBox({ x, y, width, height });
    setManualMemberId("");
    setDrawingMode(false);
  }

  async function createManualCandidate() {
    if (!recognition || !pendingManualBox || !manualMemberId || savingSelection) return;
    setSavingSelection(true); setMessage("");
    try {
      const created = await apiFetch<Candidate>(`/recognitions/${recognition.id}/candidates`, {
        method: "POST",
        body: JSON.stringify({ ...pendingManualBox, member_id: manualMemberId }),
      });
      setRecognition(current => current && ({ ...current, candidates: [...current.candidates, created] }));
      setSelectedMemberIds(current => current.includes(manualMemberId) ? current : [...current, manualMemberId]);
      setSelectedCandidateId(created.id);
      setPendingManualBox(null);
      setManualMemberId("");
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "수동 얼굴을 추가하지 못했습니다."); }
    finally { setSavingSelection(false); }
  }

  async function reviewCandidate(candidate: Candidate, memberId: string | null) {
    if (!recognition || savingSelection) return;
    const previousMemberId = candidateMemberId(candidate);
    if (memberId && memberId !== previousMemberId && selectedMemberIds.includes(memberId)) {
      setMessage("이미 참석 후보에 포함된 회원입니다.");
      return;
    }
    setSavingSelection(true); setMessage("");
    try {
      const updated = await apiFetch<Candidate>(`/recognitions/${recognitionId}/candidates/${candidate.id}`, {
        method: "PUT",
        body: JSON.stringify({ review_status: memberId ? "CONFIRMED" : "REJECTED", member_id: memberId }),
      });
      setRecognition(current => current && ({ ...current, candidates: current.candidates.map(item => item.id === updated.id ? updated : item) }));
      setSelectedMemberIds(current => {
        const next = previousMemberId ? current.filter(id => id !== previousMemberId) : [...current];
        if (memberId && !next.includes(memberId)) next.push(memberId);
        return next;
      });
      setSelectedCandidateId(null);
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "얼굴의 회원 정보를 저장하지 못했습니다."); }
    finally { setSavingSelection(false); }
  }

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

  async function confirmPhotoAttendance() {
    if (!recognition) return;
    setStaging(true); setMessage("");
    try {
      await apiFetch<Recognition>(`/recognitions/${recognition.id}/selection`, {
        method: "PUT", body: JSON.stringify({ member_ids: selectedMemberIds }),
      });
      await apiFetch(`/recognitions/${recognition.id}/confirm-attendance`, { method: "POST" });
      router.replace(`/events/${id}`);
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "사진 출석을 확정하지 못했습니다."); }
    finally { setStaging(false); }
  }

  if (!event || !recognition) return <main><p>{message || "얼굴 후보를 불러오는 중…"}</p><Link href={`/events/${id}`}>일정 상세로</Link></main>;
  const imageWidth = recognition.image_width || 1;
  const imageHeight = recognition.image_height || 1;
  const detectedCandidates = recognition.candidates.filter(candidate => !candidate.is_manual);
  const manualFaceCandidates = recognition.candidates.filter(candidate => candidate.is_manual && candidate.width > 0 && candidate.height > 0);
  const boxedCandidates = recognition.candidates.filter(candidate => !candidate.is_manual || (candidate.width > 0 && candidate.height > 0));
  const detectedMemberNames = new Set(detectedCandidates.flatMap(candidate => {
    const member = memberById[candidateMemberId(candidate) ?? ""];
    return member ? [member.name] : [];
  }));
  const twinsBothRecognized = ["김나연", "김나정"].every(name => detectedMemberNames.has(name));
  const requiresIdentityReview = (member: Member | undefined) =>
    !member || (AMBIGUOUS_MEMBER_NAMES.has(member.name) && !twinsBothRecognized);
  const recognizedCandidates = detectedCandidates.filter(candidate => {
    const member = memberById[candidateMemberId(candidate) ?? ""];
    return member && !requiresIdentityReview(member);
  });
  const needsReviewCandidates = detectedCandidates.filter(candidate => {
    const member = memberById[candidateMemberId(candidate) ?? ""];
    return requiresIdentityReview(member);
  });
  const manualCandidates = recognition.candidates.filter(candidate => candidate.is_manual && candidateMemberId(candidate));
  const automaticallyRecognizedCount = detectedCandidates.filter(candidate => candidate.predicted_member_id).length;
  const faceNumberById = Object.fromEntries(boxedCandidates.map((candidate, index) => [candidate.id, index + 1]));
  return <main><header><h1>참석 후보 검토</h1></header>
    <section className="card recognition-summary"><strong>{formatEventDate(event.start_at)} · {event.title}</strong><p>감지된 얼굴 {detectedCandidates.length}명 · 자동 인식 {automaticallyRecognizedCount}명{manualFaceCandidates.length > 0 ? ` · 수동 선택 ${manualFaceCandidates.length}명` : ""}</p><p>이름 확인 필요 {needsReviewCandidates.length}명 · 최종 참석 후보 {selectedMemberIds.length}명</p><p>참석 인원을 확인하고 확정 해주세요.</p></section>
    <div className="manual-face-tools"><button type="button" className={drawingMode ? "active" : ""} disabled={savingSelection || Boolean(pendingManualBox)} onClick={() => { setDrawingMode(current => !current); setDraftBox(null); setMessage(""); }}>{drawingMode ? "선택 취소" : "+ 미인식 얼굴 직접 선택"}</button>{drawingMode && <small>사진에서 누락된 얼굴을 네모로 드래그해주세요.</small>}</div>
    <div className="recognition-legend"><span>● 이름 인식</span><span>● 이름 확인 필요</span></div>
    <div className="recognition-image-wrap" style={{ aspectRatio: `${imageWidth}/${imageHeight}` }}>
      {imageUrl && <img src={imageUrl} alt="출석 후보 검토 사진" />}
      {boxedCandidates.map(candidate => {
        const member = memberById[candidateMemberId(candidate) ?? ""];
        const needsReview = !candidate.is_manual && requiresIdentityReview(member);
        const faceNumber = faceNumberById[candidate.id];
        return <button className={`recognition-face-box ${candidate.is_manual ? "manual" : needsReview ? "needs-review" : "recognized"} ${selectedCandidateId === candidate.id ? "selected" : ""}`} type="button" key={candidate.id} aria-label={`${faceNumber}번 ${member?.name ?? "이름 확인 필요"} 얼굴`} onClick={() => focusCandidate(candidate.id)} style={{
          left: `${candidate.x / imageWidth * 100}%`,
          top: `${candidate.y / imageHeight * 100}%`,
          width: `${candidate.width / imageWidth * 100}%`,
          height: `${candidate.height / imageHeight * 100}%`,
        }}><span>{faceNumber}</span>{selectedCandidateId === candidate.id && <em>{member?.name ?? "이름 확인 필요"}</em>}</button>;
      })}
      {drawingMode && <div className="recognition-drawing-layer" onPointerDown={beginManualBox} onPointerMove={moveManualBox} onPointerUp={finishManualBox} />}
      {draftBox && <div className="recognition-manual-draft" style={{ left: `${Math.min(draftBox.startX, draftBox.endX) / imageWidth * 100}%`, top: `${Math.min(draftBox.startY, draftBox.endY) / imageHeight * 100}%`, width: `${Math.abs(draftBox.endX - draftBox.startX) / imageWidth * 100}%`, height: `${Math.abs(draftBox.endY - draftBox.startY) / imageHeight * 100}%` }} />}
    </div>

    {pendingManualBox && <section className="card manual-face-confirm"><FaceCrop candidate={pendingManualBox} imageUrl={imageUrl} imageWidth={imageWidth} imageHeight={imageHeight} /><div><strong>선택한 얼굴의 회원</strong><select aria-label="수동 선택 얼굴 회원" value={manualMemberId} disabled={savingSelection} onChange={change => setManualMemberId(change.target.value)}><option value="">회원 선택</option>{availableMembers.map(member => <option value={member.id} key={member.id}>{member.name}</option>)}</select></div><button type="button" disabled={!manualMemberId || savingSelection} onClick={createManualCandidate}>{savingSelection ? "저장 중…" : "추가"}</button><button type="button" className="secondary" disabled={savingSelection} onClick={() => { setPendingManualBox(null); setManualMemberId(""); }}>취소</button></section>}

    <section className="recognition-result-section"><h2>인식된 회원 <small>{recognizedCandidates.length}명</small></h2><div className="recognition-face-grid">{recognizedCandidates.map(candidate => {
      const member = memberById[candidateMemberId(candidate) ?? ""];
      return <article id={`face-candidate-${candidate.id}`} className={selectedCandidateId === candidate.id ? "selected" : ""} key={candidate.id} onClick={() => setSelectedCandidateId(candidate.id)}><FaceCrop candidate={candidate} imageUrl={imageUrl} imageWidth={imageWidth} imageHeight={imageHeight} /><strong>{faceNumberById[candidate.id]}. {member?.name}</strong><button type="button" aria-label={`${member?.name} 후보 제외`} disabled={savingSelection} onClick={click => { click.stopPropagation(); reviewCandidate(candidate, null); }}>×</button></article>;
    })}</div></section>

    {needsReviewCandidates.length > 0 && <section className="recognition-result-section needs-review"><h2>이름 확인 필요 <small>{needsReviewCandidates.length}명</small></h2><p className="muted">얼굴을 확인하고 회원 이름을 지정해주세요.</p><div className="recognition-review-grid">{needsReviewCandidates.map(candidate => {
      const currentMember = memberById[candidateMemberId(candidate) ?? ""];
      return <article id={`face-candidate-${candidate.id}`} className={selectedCandidateId === candidate.id ? "selected" : ""} key={candidate.id} onClick={() => setSelectedCandidateId(candidate.id)}><FaceCrop candidate={candidate} imageUrl={imageUrl} imageWidth={imageWidth} imageHeight={imageHeight} /><div><span>{faceNumberById[candidate.id]}. {currentMember && AMBIGUOUS_MEMBER_NAMES.has(currentMember.name) ? "쌍둥이 확인 필요" : "이름 미확인"}</span><select aria-label="얼굴 회원 지정" value={currentMember?.id ?? ""} disabled={savingSelection} onClick={click => click.stopPropagation()} onChange={change => reviewCandidate(candidate, change.target.value || null)}><option value="">회원 선택</option>{members.map(member => <option value={member.id} key={member.id} disabled={selectedMemberIds.includes(member.id) && member.id !== currentMember?.id}>{member.name}</option>)}</select></div></article>;
    })}</div></section>}

    {manualCandidates.length > 0 && <section className="recognition-result-section"><h2>직접 추가한 회원 <small>{manualCandidates.length}명</small></h2><div className="candidate-member-grid">{manualCandidates.map(candidate => {
      const memberId = candidateMemberId(candidate)!;
      return <div className="candidate-member-button" key={candidate.id}><span>{faceNumberById[candidate.id] ? `${faceNumberById[candidate.id]}. ` : ""}{memberById[memberId]?.name ?? "알 수 없는 회원"}</span><button type="button" aria-label={`${memberById[memberId]?.name ?? "회원"} 삭제`} disabled={savingSelection} onClick={() => updateSelection(selectedMemberIds.filter(id => id !== memberId))}>×</button></div>;
    })}</div></section>}

    <section className="candidate-member-section"><h2>최종 참석자 <small>{selectedMemberIds.length}명</small></h2><div className="candidate-member-grid">{selectedMemberIds.map(memberId => <div className="candidate-member-button" key={memberId}><span>{memberById[memberId]?.name ?? "알 수 없는 회원"}</span><button type="button" aria-label={`${memberById[memberId]?.name ?? "회원"} 삭제`} disabled={savingSelection} onClick={() => updateSelection(selectedMemberIds.filter(id => id !== memberId))}>×</button></div>)}<button className="candidate-member-add" type="button" disabled={savingSelection || availableMembers.length === 0} onClick={() => setAddingMember(current => !current)}>+ 회원 추가</button></div>
      {addingMember && <div className="candidate-member-picker"><select aria-label="추가할 회원" defaultValue="" disabled={savingSelection} onChange={change => { if (change.target.value) updateSelection([...selectedMemberIds, change.target.value]); }}><option value="">회원 선택</option>{availableMembers.map(member => <option value={member.id} key={member.id}>{member.name}</option>)}</select><button type="button" onClick={() => setAddingMember(false)}>취소</button></div>}
    </section>
    {message && <p className="notice">{message}</p>}
    <div className="recognition-confirm-bar"><button className="full-button" type="button" disabled={staging || savingSelection} onClick={confirmPhotoAttendance}>{staging ? "확정 중…" : `사진 출석 확정 (${selectedMemberIds.length}명)`}</button></div>
    <Link className="secondary-button" href={`/events/${id}`}>일정 상세로</Link>
  </main>;
}
