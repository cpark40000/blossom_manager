"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import BottomNav from "../components/BottomNav";
import { ApiError, apiFetch, apiFetchBlob, Member } from "../lib/api";

type LabelStatus = "UNLABELED" | "LABELED" | "UNKNOWN" | "IGNORE";
type Annotation = {
  id: string;
  face_index: number;
  x: number;
  y: number;
  width: number;
  height: number;
  confidence: number;
  member_id: string | null;
  label_status: LabelStatus;
};
type DatasetPhoto = {
  id: string;
  source_filename: string;
  width: number;
  height: number;
  detection_completed_at: string | null;
  detection_error: string | null;
  annotations: Annotation[];
};

export default function FaceLabelingPage() {
  const router = useRouter();
  const [photos, setPhotos] = useState<DatasetPhoto[]>([]);
  const [members, setMembers] = useState<Member[]>([]);
  const [photoIndex, setPhotoIndex] = useState(0);
  const [selectedFaceId, setSelectedFaceId] = useState<string | null>(null);
  const [imageUrl, setImageUrl] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      const session = await apiFetch<{ member: Member }>("/auth/me");
      if (session.member.system_role !== "ADMIN") { router.replace("/members"); return; }
      const [loadedPhotos, loadedMembers] = await Promise.all([
        apiFetch<DatasetPhoto[]>("/face-labeling/photos"),
        apiFetch<Member[]>("/members"),
      ]);
      setPhotos(loadedPhotos);
      setMembers(loadedMembers.filter(member => member.status === "ACTIVE" || member.status === "RESTING"));
      setPhotoIndex(current => Math.min(current, Math.max(0, loadedPhotos.length - 1)));
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) router.replace("/login");
      else setMessage(cause instanceof Error ? cause.message : "라벨링 자료를 불러오지 못했습니다.");
    }
  }

  useEffect(() => { load(); }, []);
  const currentPhoto = photos[photoIndex];
  useEffect(() => {
    let objectUrl = "";
    if (!currentPhoto) { setImageUrl(""); return; }
    apiFetchBlob(`/face-labeling/photos/${currentPhoto.id}/content`).then(blob => {
      objectUrl = URL.createObjectURL(blob);
      setImageUrl(objectUrl);
    }).catch(cause => setMessage(cause instanceof Error ? cause.message : "사진을 불러오지 못했습니다."));
    return () => { if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [currentPhoto?.id]);

  const progress = useMemo(() => {
    const all = photos.flatMap(photo => photo.annotations);
    return { labeled: all.filter(face => face.label_status !== "UNLABELED").length, total: all.length };
  }, [photos]);

  async function preparePhotos() {
    if (busy) return;
    setBusy(true); setMessage("사진을 확인하고 얼굴을 찾는 중입니다. 잠시 기다려주세요.");
    try {
      const imported = await apiFetch<{ found: number; imported: number; failed: number }>("/face-labeling/import", { method: "POST" });
      const detected = await apiFetch<{ processed: number; skipped: number; failed: number; detected: number }>("/face-labeling/detect-all", { method: "POST" });
      await load();
      setMessage(`${imported.found}장 확인 · 얼굴 ${detected.detected}개 새로 발견 · 실패 ${imported.failed + detected.failed}장`);
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "사진 준비에 실패했습니다."); }
    finally { setBusy(false); }
  }

  async function updateLabel(annotation: Annotation, value: string) {
    if (!currentPhoto) return;
    const memberId = value.startsWith("member:") ? value.slice(7) : null;
    const labelStatus: LabelStatus = memberId ? "LABELED" : value === "UNKNOWN" ? "UNKNOWN" : value === "IGNORE" ? "IGNORE" : "UNLABELED";
    try {
      const updated = await apiFetch<Annotation>(`/face-labeling/photos/${currentPhoto.id}/annotations/${annotation.id}`, {
        method: "PUT",
        body: JSON.stringify({ member_id: memberId, label_status: labelStatus }),
      });
      setPhotos(current => current.map(photo => photo.id === currentPhoto.id ? {
        ...photo,
        annotations: photo.annotations.map(face => face.id === updated.id ? updated : face),
      } : photo));
      setSelectedFaceId(updated.id);
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "라벨을 저장하지 못했습니다."); }
  }

  function move(offset: number) {
    setPhotoIndex(current => Math.min(Math.max(0, current + offset), photos.length - 1));
    setSelectedFaceId(null); setMessage("");
  }

  return <main><header><p>개발 단계 · 관리자 전용</p><h1>얼굴 라벨링</h1></header>
    <section className="card face-labeling-summary">
      <strong>사진 {photos.length}장 · 라벨 {progress.labeled}/{progress.total}개</strong>
      <p>빨간 얼굴 상자를 누른 뒤 회원 이름을 선택하세요. 외부인이나 식별하기 어려운 얼굴은 미확인 또는 제외로 표시합니다.</p>
      <button className="button" type="button" disabled={busy} onClick={preparePhotos}>{busy ? "얼굴 찾는 중…" : photos.length ? "새 사진 확인" : "41장 사진 준비"}</button>
    </section>
    {message && <p className="notice">{message}</p>}
    {currentPhoto && <>
      <div className="labeling-navigation"><button type="button" disabled={photoIndex === 0} onClick={() => move(-1)}>이전</button><b>{photoIndex + 1} / {photos.length}</b><button type="button" disabled={photoIndex === photos.length - 1} onClick={() => move(1)}>다음</button></div>
      <p className="labeling-filename">{currentPhoto.source_filename}</p>
      {currentPhoto.detection_error && <p className="error">{currentPhoto.detection_error}</p>}
      <div className="labeling-image-wrap" style={{ aspectRatio: `${currentPhoto.width}/${currentPhoto.height}` }}>
        {imageUrl && <img src={imageUrl} alt="라벨링할 단체 사진" />}
        {currentPhoto.annotations.map((face, index) => <button
          type="button"
          key={face.id}
          aria-label={`${index + 1}번 얼굴`}
          className={`face-box ${face.label_status.toLowerCase()}${selectedFaceId === face.id ? " selected" : ""}`}
          style={{ left: `${face.x / currentPhoto.width * 100}%`, top: `${face.y / currentPhoto.height * 100}%`, width: `${face.width / currentPhoto.width * 100}%`, height: `${face.height / currentPhoto.height * 100}%` }}
          onClick={() => setSelectedFaceId(face.id)}
        ><span>{index + 1}</span></button>)}
      </div>
      <div className="face-label-list">{currentPhoto.annotations.map((face, index) => {
        const value = face.member_id ? `member:${face.member_id}` : face.label_status;
        return <label className={selectedFaceId === face.id ? "selected" : ""} key={face.id} onClick={() => setSelectedFaceId(face.id)}><span>얼굴 {index + 1}</span><select value={value} onChange={event => updateLabel(face, event.target.value)}><option value="UNLABELED">이름 선택</option>{members.map(member => <option value={`member:${member.id}`} key={member.id}>{member.name}</option>)}<option value="UNKNOWN">미확인</option><option value="IGNORE">제외</option></select></label>;
      })}</div>
      {currentPhoto.detection_completed_at && currentPhoto.annotations.length === 0 && <p className="empty">이 사진에서는 얼굴을 찾지 못했습니다.</p>}
    </>}
    <BottomNav />
  </main>;
}
