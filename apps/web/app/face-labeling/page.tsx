"use client";

import { ChangeEvent, PointerEvent as ReactPointerEvent, useEffect, useMemo, useRef, useState } from "react";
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
  is_manual: boolean;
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
type FaceModel = { id: string; algorithm: string; member_count: number; training_face_count: number; distance_threshold: number; metrics_json: string; is_active: boolean };
type LabelSuggestion = { predicted_member_id: string | null; distance: number };
type LabelSuggestionBatch = {
  algorithm: string;
  distance_threshold: number;
  suggestions: { annotation_id: string; predicted_member_id: string | null; distance: number }[];
};
type ModelValidation = {
  validation_samples: number;
  known_validation_samples?: number;
  unknown_validation_samples?: number;
  top1_accuracy: number | null;
  precision: number | null;
  recall: number | null;
  accepted_samples?: number;
  rejected_samples?: number;
  per_member_top1_accuracy?: Record<string, number>;
  confusions?: { actual_member_id: string; predicted_member_id: string; count: number }[];
  accepted_confusions?: { actual_member_id: string; predicted_member_id: string; count: number }[];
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
  const [uploadingPhotos, setUploadingPhotos] = useState(false);
  const [training, setTraining] = useState(false);
  const [model, setModel] = useState<FaceModel | null>(null);
  const [drawingMode, setDrawingMode] = useState(false);
  const [draftBox, setDraftBox] = useState<{ startX: number; startY: number; endX: number; endY: number } | null>(null);
  const [recentMemberIds, setRecentMemberIds] = useState<string[]>([]);
  const [suggestions, setSuggestions] = useState<Record<string, LabelSuggestion>>({});
  const [suggestionsLoaded, setSuggestionsLoaded] = useState(false);
  const [suggesting, setSuggesting] = useState(false);
  const suggestionRequest = useRef<Promise<void> | null>(null);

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
      apiFetch<FaceModel>("/face-models/active").then(setModel).catch(cause => {
        if (!(cause instanceof ApiError && cause.status === 404)) setMessage(cause instanceof Error ? cause.message : "모델 상태를 불러오지 못했습니다.");
      });
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) router.replace("/login");
      else setMessage(cause instanceof Error ? cause.message : "라벨링 자료를 불러오지 못했습니다.");
    }
  }

  useEffect(() => { load(); }, []);
  useEffect(() => {
    try { setRecentMemberIds(JSON.parse(localStorage.getItem("blossom_recent_face_labels") || "[]")); }
    catch { setRecentMemberIds([]); }
  }, []);
  const currentPhoto = photos[photoIndex];
  const currentPhotoDone = Boolean(currentPhoto?.detection_completed_at)
    && Boolean(currentPhoto?.annotations.every(face => face.label_status !== "UNLABELED"));
  const incompletePhotoCount = photos.filter(photo =>
    !photo.detection_completed_at || photo.annotations.some(face => face.label_status === "UNLABELED")
  ).length;
  useEffect(() => {
    let objectUrl = "";
    if (!currentPhoto) { setImageUrl(""); return; }
    apiFetchBlob(`/face-labeling/photos/${currentPhoto.id}/content`).then(blob => {
      objectUrl = URL.createObjectURL(blob);
      setImageUrl(objectUrl);
    }).catch(cause => setMessage(cause instanceof Error ? cause.message : "사진을 불러오지 못했습니다."));
    return () => { if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [currentPhoto?.id]);
  useEffect(() => {
    if (!currentPhoto) return;
    setSelectedFaceId(currentPhoto.annotations.find(face => face.label_status === "UNLABELED")?.id ?? null);
  }, [currentPhoto?.id]);

  const progress = useMemo(() => {
    const all = photos.flatMap(photo => photo.annotations);
    return { labeled: all.filter(face => face.label_status !== "UNLABELED").length, named: all.filter(face => face.label_status === "LABELED").length, total: all.length };
  }, [photos]);
  const coverage = useMemo(() => {
    const counts = Object.fromEntries(members.map(member => [member.id, 0])) as Record<string, number>;
    for (const face of photos.flatMap(photo => photo.annotations)) {
      if (face.label_status === "LABELED" && face.member_id) counts[face.member_id] = (counts[face.member_id] || 0) + 1;
    }
    return members.map(member => ({ member, count: counts[member.id] || 0 })).sort((a, b) => a.count - b.count || a.member.name.localeCompare(b.member.name, "ko"));
  }, [members, photos]);
  const trainingReadyCount = coverage.filter(item => item.count >= 3).length;
  const validationReadyCount = coverage.filter(item => item.count >= 4).length;
  const quickMemberIds = useMemo(() => Array.from(new Set([
    ...recentMemberIds,
    ...[...coverage].sort((a, b) => b.count - a.count || a.member.name.localeCompare(b.member.name, "ko")).map(item => item.member.id),
  ])).slice(0, 8), [coverage, recentMemberIds]);
  const selectedFace = currentPhoto?.annotations.find(face => face.id === selectedFaceId);
  const selectedQuickMembers = useMemo(() => {
    if (!currentPhoto || !selectedFace) return [];
    const usedMemberIds = new Set(currentPhoto.annotations
      .filter(face => face.id !== selectedFace.id && face.label_status === "LABELED" && face.member_id)
      .map(face => face.member_id));
    return quickMemberIds
      .map(id => members.find(member => member.id === id))
      .filter((member): member is Member => member !== undefined)
      .filter(member => !usedMemberIds.has(member.id));
  }, [currentPhoto, members, quickMemberIds, selectedFace]);
  const selectedSuggestion = selectedFace ? suggestions[selectedFace.id] : undefined;
  const suggestedMember = selectedSuggestion?.predicted_member_id
    ? members.find(member => member.id === selectedSuggestion.predicted_member_id)
    : undefined;
  const suggestedMemberAlreadyUsed = Boolean(
    currentPhoto && suggestedMember && currentPhoto.annotations.some(face =>
      face.id !== selectedFace?.id
      && face.label_status === "LABELED"
      && face.member_id === suggestedMember.id
    )
  );
  const modelQuality = useMemo(() => {
    if (!model) return null;
    try { return JSON.parse(model.metrics_json).validation as ModelValidation; }
    catch { return null; }
  }, [model]);
  const modelAlgorithmLabel = model ? ({
    SFACE_CENTROID: "회원별 평균 얼굴",
    SFACE_NEAREST_SAMPLE: "가장 가까운 개별 얼굴",
    SFACE_TOP3_SAMPLE_MEAN: "가까운 3개 얼굴 평균",
  }[model.algorithm] ?? model.algorithm) : "";
  const modelDiagnostics = useMemo(() => {
    if (!modelQuality) return null;
    const names = Object.fromEntries(members.map(member => [member.id, member.name]));
    const weakest = Object.entries(modelQuality.per_member_top1_accuracy ?? {})
      .sort((left, right) => left[1] - right[1] || (names[left[0]] ?? left[0]).localeCompare(names[right[0]] ?? right[0], "ko"))
      .slice(0, 5)
      .map(([memberId, accuracy]) => `${names[memberId] ?? memberId} ${Math.round(accuracy * 100)}%`);
    const confusions = (modelQuality.confusions ?? []).slice(0, 5).map(item =>
      `${names[item.actual_member_id] ?? item.actual_member_id} → ${names[item.predicted_member_id] ?? item.predicted_member_id} ${item.count}회`
    );
    const acceptedConfusions = (modelQuality.accepted_confusions ?? []).map(item =>
      `${names[item.actual_member_id] ?? item.actual_member_id} → ${names[item.predicted_member_id] ?? item.predicted_member_id} ${item.count}회`
    );
    return { weakest, confusions, acceptedConfusions };
  }, [members, modelQuality]);
  const modelQualityIsGood = Boolean(
    modelQuality?.validation_samples
    && (modelQuality.precision ?? 0) >= 0.95
    && (modelQuality.top1_accuracy ?? 0) >= 0.9
  );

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

  async function uploadTrainingPhotos(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
    event.target.value = "";
    if (!files.length || uploadingPhotos) return;
    setUploadingPhotos(true);
    setMessage(`${files.length}장의 학습 사진을 추가하고 얼굴을 찾는 중입니다.`);
    try {
      const uploaded: DatasetPhoto[] = [];
      for (const file of files) {
        const body = new FormData();
        body.append("file", file);
        uploaded.push(await apiFetch<DatasetPhoto>("/face-labeling/photos", { method: "POST", body }));
      }
      const loadedPhotos = await apiFetch<DatasetPhoto[]>("/face-labeling/photos");
      setPhotos(loadedPhotos);
      const firstUploadedIndex = loadedPhotos.findIndex(photo => photo.id === uploaded[0]?.id);
      if (firstUploadedIndex >= 0) setPhotoIndex(firstUploadedIndex);
      setSelectedFaceId(null);
      setSuggestions({});
      setSuggestionsLoaded(false);
      setModel(null);
      const detectedFaceCount = uploaded.reduce((total, photo) => total + photo.annotations.length, 0);
      setMessage(`${uploaded.length}장 추가 · 얼굴 ${detectedFaceCount}개를 찾았습니다. 이름 지정 후 다시 학습해주세요.`);
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "학습 사진을 추가하지 못했습니다.");
    } finally {
      setUploadingPhotos(false);
    }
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
      setModel(null);
      setSuggestions(current => {
        const next = { ...current };
        delete next[updated.id];
        return next;
      });
      if (memberId) {
        setRecentMemberIds(current => {
          const next = [memberId, ...current.filter(id => id !== memberId)].slice(0, 8);
          localStorage.setItem("blossom_recent_face_labels", JSON.stringify(next));
          return next;
        });
      }
      setSelectedFaceId(currentPhoto.annotations.find(face => face.id !== updated.id && face.label_status === "UNLABELED")?.id ?? updated.id);
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "라벨을 저장하지 못했습니다."); }
  }

  async function loadSuggestions(force = false) {
    if (suggestionRequest.current || (!force && suggestionsLoaded) || trainingReadyCount < 2) return;
    setSuggesting(true);
    setMessage("");
    const request = apiFetch<LabelSuggestionBatch>("/face-labeling/suggestions", { method: "POST" })
      .then(batch => {
        setSuggestions(Object.fromEntries(batch.suggestions.map(item => [item.annotation_id, {
          predicted_member_id: item.predicted_member_id,
          distance: item.distance,
        }])));
        setSuggestionsLoaded(true);
      })
      .catch(cause => setMessage(cause instanceof Error ? cause.message : "예상 이름을 계산하지 못했습니다."))
      .finally(() => {
        setSuggesting(false);
        suggestionRequest.current = null;
      });
    suggestionRequest.current = request;
    await request;
  }

  function selectFace(faceId: string) {
    setSelectedFaceId(faceId);
    if (!suggestionsLoaded && !suggesting) void loadSuggestions();
  }

  function move(offset: number) {
    setPhotoIndex(current => Math.min(Math.max(0, current + offset), photos.length - 1));
    setSelectedFaceId(null); setMessage("");
  }

  function moveToNextIncomplete() {
    if (!photos.length) return;
    for (let offset = 1; offset <= photos.length; offset += 1) {
      const candidateIndex = (photoIndex + offset) % photos.length;
      const candidate = photos[candidateIndex];
      if (!candidate.detection_completed_at || candidate.annotations.some(face => face.label_status === "UNLABELED")) {
        setPhotoIndex(candidateIndex); setSelectedFaceId(null); setMessage(""); return;
      }
    }
  }

  async function trainModel() {
    if (training) return;
    setTraining(true); setMessage("라벨된 얼굴로 인식 모델을 학습하는 중입니다.");
    try {
      const trained = await apiFetch<FaceModel>("/face-models/train", { method: "POST" });
      setModel(trained);
      setMessage(`${trained.member_count}명 · 얼굴 ${trained.training_face_count}개로 모델 학습을 완료했습니다.`);
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "얼굴 모델을 학습하지 못했습니다."); }
    finally { setTraining(false); }
  }

  async function downloadBackup() {
    try {
      const blob = await apiFetchBlob("/face-labeling/export");
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `blossom-face-labels-${new Date().toISOString().slice(0, 10)}.json`;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "라벨 백업을 내려받지 못했습니다."); }
  }

  function imagePoint(event: ReactPointerEvent<HTMLDivElement>) {
    if (!currentPhoto) return { x: 0, y: 0 };
    const rect = event.currentTarget.getBoundingClientRect();
    return {
      x: Math.round(Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)) * currentPhoto.width),
      y: Math.round(Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height)) * currentPhoto.height),
    };
  }

  function beginBox(event: ReactPointerEvent<HTMLDivElement>) {
    if (!drawingMode) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    const point = imagePoint(event);
    setDraftBox({ startX: point.x, startY: point.y, endX: point.x, endY: point.y });
  }

  function moveBox(event: ReactPointerEvent<HTMLDivElement>) {
    if (!drawingMode || !draftBox) return;
    const point = imagePoint(event);
    setDraftBox(current => current && ({ ...current, endX: point.x, endY: point.y }));
  }

  async function finishBox(event: ReactPointerEvent<HTMLDivElement>) {
    if (!currentPhoto || !drawingMode || !draftBox) return;
    const point = imagePoint(event);
    const x = Math.min(draftBox.startX, point.x);
    const y = Math.min(draftBox.startY, point.y);
    const width = Math.abs(point.x - draftBox.startX);
    const height = Math.abs(point.y - draftBox.startY);
    setDraftBox(null);
    if (width < 12 || height < 12) { setMessage("얼굴을 포함하도록 조금 더 크게 드래그해주세요."); return; }
    try {
      const created = await apiFetch<Annotation>(`/face-labeling/photos/${currentPhoto.id}/annotations`, {
        method: "POST", body: JSON.stringify({ x, y, width, height }),
      });
      setPhotos(current => current.map(photo => photo.id === currentPhoto.id ? ({ ...photo, annotations: [...photo.annotations, created] }) : photo));
      setSelectedFaceId(created.id); setDrawingMode(false); setModel(null); setMessage("누락된 얼굴 영역을 추가했습니다. 이름을 선택해주세요.");
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "얼굴 영역을 추가하지 못했습니다."); }
  }

  async function deleteManualFace(annotation: Annotation) {
    if (!currentPhoto || !annotation.is_manual) return;
    try {
      await apiFetch(`/face-labeling/photos/${currentPhoto.id}/annotations/${annotation.id}`, { method: "DELETE" });
      setPhotos(current => current.map(photo => photo.id === currentPhoto.id ? ({ ...photo, annotations: photo.annotations.filter(face => face.id !== annotation.id) }) : photo));
      setSelectedFaceId(null); setModel(null); setMessage("수동으로 추가한 얼굴 영역을 삭제했습니다.");
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "얼굴 영역을 삭제하지 못했습니다."); }
  }

  useEffect(() => {
    function handleShortcut(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (!selectedFace || target?.matches("input, select, textarea")) return;
      const memberIndex = Number(event.key) - 1;
      if (memberIndex >= 0 && memberIndex < selectedQuickMembers.length) {
        event.preventDefault();
        updateLabel(selectedFace, `member:${selectedQuickMembers[memberIndex].id}`);
      } else if (event.key.toLowerCase() === "u") {
        event.preventDefault();
        updateLabel(selectedFace, "UNKNOWN");
      } else if (event.key.toLowerCase() === "x") {
        event.preventDefault();
        updateLabel(selectedFace, "IGNORE");
      }
    }
    window.addEventListener("keydown", handleShortcut);
    return () => window.removeEventListener("keydown", handleShortcut);
  }, [selectedFace, selectedQuickMembers]);

  return <main><header><p>개발 단계 · 관리자 전용</p><h1>얼굴 라벨링</h1></header>
    <section className="card face-labeling-summary">
      <strong>사진 {photos.length}장 · 처리 {progress.labeled}/{progress.total}개 · 남음 {progress.total - progress.labeled}개</strong>
      <p>빨간 얼굴 상자를 누른 뒤 회원 이름을 선택하세요. 외부인이나 식별하기 어려운 얼굴은 미확인 또는 제외로 표시합니다.</p>
      <div className="face-photo-actions">
        <label className={`button upload-button${uploadingPhotos || busy ? " disabled" : ""}`}>
          {uploadingPhotos ? "사진 추가 중…" : "학습 사진 추가"}
          <input type="file" accept=".jpg,.jpeg,.png,image/jpeg,image/png" multiple disabled={uploadingPhotos || busy} onChange={uploadTrainingPhotos} />
        </label>
        <button className="small-button" type="button" disabled={busy || uploadingPhotos} onClick={preparePhotos}>{busy ? "얼굴 찾는 중…" : photos.length ? "폴더 새 사진 확인" : "기존 사진 준비"}</button>
      </div>
      <div className="face-model-status"><span>{model ? `활성 모델: ${modelAlgorithmLabel} · ${model.member_count}명 · 얼굴 ${model.training_face_count}개` : `이름 라벨 ${progress.named}개 · 학습 가능 ${trainingReadyCount}명`}</span><button className="small-button" type="button" disabled={training || trainingReadyCount < 2} onClick={trainModel}>{training ? "학습 중…" : model ? "다시 학습" : progress.labeled < progress.total ? "중간 모델 학습" : "최종 모델 학습"}</button></div>
      {!model && progress.labeled < progress.total && <p className="training-hint">미지정 얼굴이 남아 있습니다. 중간 모델은 시험할 수 있지만 최종 사용 전에는 모든 얼굴을 처리하고 다시 학습해주세요.</p>}
      {modelQuality && <p className={`model-quality${modelQualityIsGood ? "" : " warning"}`}>{modelQuality.validation_samples ? `분리 검증 ${modelQuality.validation_samples}건 · 1순위 정확도 ${Math.round((modelQuality.top1_accuracy ?? 0) * 100)}% · 추천 정밀도 ${Math.round((modelQuality.precision ?? 0) * 100)}% · 재현율 ${Math.round((modelQuality.recall ?? 0) * 100)}%${modelQualityIsGood ? " · 사용 권장" : " · 라벨 재점검 권장"}` : "검증 가능 표본이 부족해 보수적인 추천 기준을 적용했습니다. 회원별 얼굴을 4개 이상 확보해주세요."}</p>}
      {modelDiagnostics && (modelDiagnostics.weakest.length > 0 || modelDiagnostics.confusions.length > 0) && <details className="model-diagnostics"><summary>회원별 인식 점검</summary>{modelDiagnostics.acceptedConfusions.length > 0 && <p><b>신뢰 기준을 통과한 오추천</b> · {modelDiagnostics.acceptedConfusions.join(", ")}</p>}{modelDiagnostics.weakest.length > 0 && <p><b>낮은 정확도</b> · {modelDiagnostics.weakest.join(", ")}</p>}{modelDiagnostics.confusions.length > 0 && <p><b>전체 1순위 혼동</b> · {modelDiagnostics.confusions.join(", ")}</p>}</details>}
      <details className="label-coverage"><summary>회원별 표본 · 학습 가능 {trainingReadyCount}명 · 검증 가능 {validationReadyCount}명</summary><div>{coverage.map(({ member, count }) => <span className={count >= 4 ? "validated" : count >= 3 ? "ready" : ""} key={member.id}>{member.name} {count}개</span>)}</div></details>
      <button className="label-backup-button" type="button" onClick={downloadBackup}>라벨 백업 내려받기</button>
    </section>
    {message && <p className="notice">{message}</p>}
    {currentPhoto && <>
      <div className="labeling-navigation"><button type="button" disabled={photoIndex === 0} onClick={() => move(-1)}>이전</button><b>{photoIndex + 1} / {photos.length}{currentPhotoDone ? " · 완료" : ""}</b><button type="button" disabled={photoIndex === photos.length - 1} onClick={() => move(1)}>다음</button></div>
      {incompletePhotoCount > 0 && <button className="next-incomplete-button" type="button" onClick={moveToNextIncomplete}>다음 미완료 사진 · {incompletePhotoCount}장 남음</button>}
      <div className="labeling-photo-tools"><p className="labeling-filename">{currentPhoto.source_filename}</p><button className={drawingMode ? "active" : ""} type="button" onClick={() => { setDrawingMode(current => !current); setDraftBox(null); }}>{drawingMode ? "추가 취소" : "누락 얼굴 추가"}</button></div>
      {currentPhoto.detection_error && <p className="error">{currentPhoto.detection_error}</p>}
      <div className="labeling-image-wrap" style={{ aspectRatio: `${currentPhoto.width}/${currentPhoto.height}` }}>
        {imageUrl && <img src={imageUrl} alt="라벨링할 단체 사진" />}
        {currentPhoto.annotations.map((face, index) => <button
          type="button"
          key={face.id}
          aria-label={`${index + 1}번 얼굴`}
          className={`face-box ${face.label_status.toLowerCase()}${selectedFaceId === face.id ? " selected" : ""}`}
          style={{ left: `${face.x / currentPhoto.width * 100}%`, top: `${face.y / currentPhoto.height * 100}%`, width: `${face.width / currentPhoto.width * 100}%`, height: `${face.height / currentPhoto.height * 100}%` }}
          onClick={() => selectFace(face.id)}
        ><span>{index + 1}</span></button>)}
        {drawingMode && <div className="face-drawing-layer" onPointerDown={beginBox} onPointerMove={moveBox} onPointerUp={finishBox} />}
        {draftBox && <div className="face-box draft" style={{ left: `${Math.min(draftBox.startX, draftBox.endX) / currentPhoto.width * 100}%`, top: `${Math.min(draftBox.startY, draftBox.endY) / currentPhoto.height * 100}%`, width: `${Math.abs(draftBox.endX - draftBox.startX) / currentPhoto.width * 100}%`, height: `${Math.abs(draftBox.endY - draftBox.startY) / currentPhoto.height * 100}%` }} />}
      </div>
      {selectedFace && <div className="quick-face-labels"><b>선택한 얼굴 빠른 지정 · 숫자키 1~8</b>{suggesting && <small>현재 라벨로 예상 이름을 계산하는 중…</small>}{!suggesting && suggestedMember && !suggestedMemberAlreadyUsed && <button className="predicted-label-button" type="button" onClick={() => updateLabel(selectedFace, `member:${suggestedMember.id}`)}>★ 예상 이름: {suggestedMember.name}</button>}{!suggesting && suggestionsLoaded && selectedSuggestion?.predicted_member_id === null && <small>신뢰 기준을 통과한 예상 이름이 없습니다.</small>}{!suggesting && suggestedMemberAlreadyUsed && <small>예상 회원이 이 사진의 다른 얼굴에 이미 지정되어 있습니다.</small>}<div>{selectedQuickMembers.map((member, index) => <button type="button" key={member.id} onClick={() => updateLabel(selectedFace, `member:${member.id}`)}><kbd>{index + 1}</kbd>{member.name}</button>)}<button type="button" onClick={() => updateLabel(selectedFace, "UNKNOWN")}><kbd>U</kbd>미확인</button><button type="button" onClick={() => updateLabel(selectedFace, "IGNORE")}><kbd>X</kbd>제외</button></div>{suggestionsLoaded && <button className="refresh-label-suggestions" type="button" disabled={suggesting} onClick={() => loadSuggestions(true)}>현재 라벨로 예상 이름 다시 계산</button>}</div>}
      <div className="face-label-list">{currentPhoto.annotations.map((face, index) => {
        const value = face.member_id ? `member:${face.member_id}` : face.label_status;
        const usedMemberIds = new Set(currentPhoto.annotations.filter(item => item.id !== face.id && item.label_status === "LABELED" && item.member_id).map(item => item.member_id));
        return <div className={selectedFaceId === face.id ? "selected" : ""} key={face.id} onClick={() => selectFace(face.id)}><span>얼굴 {index + 1}{face.is_manual ? " · 수동" : ""}</span><select value={value} onChange={event => updateLabel(face, event.target.value)}><option value="UNLABELED">이름 선택</option>{members.map(member => <option disabled={usedMemberIds.has(member.id)} value={`member:${member.id}`} key={member.id}>{member.name}</option>)}<option value="UNKNOWN">미확인</option><option value="IGNORE">제외</option></select>{face.is_manual && <button className="manual-face-delete" type="button" onClick={() => deleteManualFace(face)}>삭제</button>}</div>;
      })}</div>
      {currentPhoto.detection_completed_at && currentPhoto.annotations.length === 0 && <p className="empty">이 사진에서는 얼굴을 찾지 못했습니다.</p>}
    </>}
    <BottomNav />
  </main>;
}
