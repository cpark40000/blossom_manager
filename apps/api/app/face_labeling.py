from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json

import cv2
import numpy as np

SUPPORTED_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


@dataclass(frozen=True)
class DetectedFace:
    x: int
    y: int
    width: int
    height: int
    confidence: float


@dataclass(frozen=True)
class TrainingFaceExample:
    member_id: str
    photo_id: str
    image: np.ndarray


def list_source_photos(dataset_path: Path) -> list[Path]:
    if not dataset_path.is_dir():
        raise FileNotFoundError(f"face dataset directory not found: {dataset_path}")
    return sorted(
        (
            path
            for path in dataset_path.iterdir()
            if path.is_file() and path.suffix.lower() in SUPPORTED_IMAGE_SUFFIXES
        ),
        key=lambda path: path.name,
    )


def resolve_source_photo(dataset_path: Path, source_filename: str) -> Path:
    dataset_root = dataset_path.resolve()
    candidate = (dataset_root / source_filename).resolve()
    if candidate.parent != dataset_root or candidate.suffix.lower() not in SUPPORTED_IMAGE_SUFFIXES:
        raise ValueError("invalid face dataset photo path")
    if not candidate.is_file():
        raise FileNotFoundError(source_filename)
    return candidate


def image_dimensions(path: Path) -> tuple[int, int]:
    image = cv2.imread(str(path))
    if image is None:
        raise ValueError(f"image could not be read: {path.name}")
    height, width = image.shape[:2]
    return width, height


def detect_faces(path: Path, model_path: Path, score_threshold: float = 0.72) -> list[DetectedFace]:
    if not model_path.is_file():
        raise FileNotFoundError(
            "YuNet detector model is missing. Run scripts/setup_face_detector.sh from apps/api."
        )
    image = cv2.imread(str(path))
    if image is None:
        raise ValueError(f"image could not be read: {path.name}")
    return detect_faces_in_image(image, model_path, score_threshold)


def decode_image(content: bytes) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(content, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("image content could not be decoded")
    return image


def detect_faces_in_image(
    image: np.ndarray, model_path: Path, score_threshold: float = 0.72
) -> list[DetectedFace]:
    if not model_path.is_file():
        raise FileNotFoundError(
            "YuNet detector model is missing. Run scripts/setup_face_detector.sh from apps/api."
        )
    image_height, image_width = image.shape[:2]
    detector = cv2.FaceDetectorYN.create(
        str(model_path), "", (image_width, image_height), score_threshold, 0.3, 5000
    )
    _, rows = detector.detect(image)
    if rows is None:
        return []
    faces: list[DetectedFace] = []
    for row in rows:
        raw_x, raw_y, raw_width, raw_height = row[:4]
        x = max(0, int(round(float(raw_x))))
        y = max(0, int(round(float(raw_y))))
        width = min(image_width - x, max(1, int(round(float(raw_width)))))
        height = min(image_height - y, max(1, int(round(float(raw_height)))))
        faces.append(
            DetectedFace(
                x=x,
                y=y,
                width=width,
                height=height,
                confidence=float(row[-1]),
            )
        )
    return sorted(faces, key=lambda face: (face.y, face.x))


def normalized_face_crop(image: np.ndarray, face: DetectedFace, size: int = 128) -> np.ndarray:
    image_height, image_width = image.shape[:2]
    padding_x = int(face.width * 0.18)
    padding_y = int(face.height * 0.18)
    left = max(0, face.x - padding_x)
    top = max(0, face.y - padding_y)
    right = min(image_width, face.x + face.width + padding_x)
    bottom = min(image_height, face.y + face.height + padding_y)
    crop = image[top:bottom, left:right]
    if crop.size == 0:
        raise ValueError("face crop is empty")
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    resized = cv2.resize(gray, (size, size), interpolation=cv2.INTER_AREA)
    return cv2.equalizeHist(resized)


def _new_lbph_recognizer():
    return cv2.face.LBPHFaceRecognizer_create(radius=2, neighbors=12, grid_x=8, grid_y=8)


def _fit_lbph(examples: list[TrainingFaceExample]):
    member_ids = sorted({example.member_id for example in examples})
    member_to_label = {member_id: index for index, member_id in enumerate(member_ids)}
    recognizer = _new_lbph_recognizer()
    recognizer.train(
        [example.image for example in examples],
        np.asarray([member_to_label[example.member_id] for example in examples], dtype=np.int32),
    )
    return recognizer, member_to_label


def _calibrate_lbph(examples: list[TrainingFaceExample]) -> dict[str, object]:
    by_member: dict[str, list[TrainingFaceExample]] = {}
    for example in examples:
        by_member.setdefault(example.member_id, []).append(example)
    validation_members = sorted(member_id for member_id, items in by_member.items() if len(items) >= 4)
    if len(validation_members) < 2:
        return {
            "validation_samples": 0,
            "top1_accuracy": None,
            "precision": None,
            "recall": None,
            "recommended_threshold": 60.0,
            "note": "회원별 4개 이상 라벨이 2명 이상 필요해 보수적 기본 임계값을 사용했습니다.",
        }
    fold_count = min(5, max(len(by_member[member_id]) for member_id in validation_members))
    results: list[tuple[bool, float]] = []
    for fold in range(fold_count):
        holdouts: list[TrainingFaceExample] = []
        training: list[TrainingFaceExample] = []
        for member_id, items in by_member.items():
            ordered = sorted(items, key=lambda item: item.photo_id)
            if member_id in validation_members:
                holdout = ordered[fold % len(ordered)]
                holdouts.append(holdout)
                training.extend(item for item in ordered if item is not holdout)
            else:
                training.extend(ordered)
        recognizer, member_to_label = _fit_lbph(training)
        label_to_member = {label: member_id for member_id, label in member_to_label.items()}
        for holdout in holdouts:
            label, distance = recognizer.predict(holdout.image)
            results.append((label_to_member.get(label) == holdout.member_id, float(distance)))
    best = None
    thresholds = sorted({distance for _, distance in results})
    for threshold in thresholds:
        true_positive = sum(correct and distance <= threshold for correct, distance in results)
        false_positive = sum((not correct) and distance <= threshold for correct, distance in results)
        precision = true_positive / (true_positive + false_positive) if true_positive + false_positive else 1.0
        recall = true_positive / len(results)
        beta_squared = 0.25
        score = (
            (1 + beta_squared) * precision * recall / (beta_squared * precision + recall)
            if precision + recall else 0.0
        )
        candidate = (score, precision, recall, -threshold)
        if best is None or candidate > best[0]:
            best = (candidate, threshold, precision, recall)
    assert best is not None
    _, threshold, precision, recall = best
    return {
        "validation_samples": len(results),
        "top1_accuracy": sum(correct for correct, _ in results) / len(results),
        "precision": precision,
        "recall": recall,
        "recommended_threshold": round(float(threshold), 4),
        "evaluation": "repeated per-member holdout, F0.5 precision-weighted threshold",
    }


def train_lbph_model(
    examples: list[TrainingFaceExample], artifact_directory: Path, model_id: str
) -> tuple[str, dict[str, object]]:
    counts: dict[str, int] = {}
    for example in examples:
        counts[example.member_id] = counts.get(example.member_id, 0) + 1
    eligible_members = sorted(member_id for member_id, count in counts.items() if count >= 3)
    if len(eligible_members) < 2:
        raise ValueError("최소 2명, 회원별 3개 이상의 얼굴 라벨이 필요합니다.")
    training_examples = [example for example in examples if example.member_id in eligible_members]
    validation = _calibrate_lbph(training_examples)
    recognizer, member_to_label = _fit_lbph(training_examples)
    artifact_directory.mkdir(parents=True, exist_ok=True)
    artifact_filename = f"{model_id}.yml"
    recognizer.write(str(artifact_directory / artifact_filename))
    metadata = {
        "algorithm": "LBPH",
        "label_to_member": {str(label): member_id for member_id, label in member_to_label.items()},
        "member_face_counts": {member_id: counts[member_id] for member_id in eligible_members},
        "training_face_count": len(training_examples),
        "validation": validation,
    }
    (artifact_directory / f"{model_id}.json").write_text(
        json.dumps(metadata, ensure_ascii=False, sort_keys=True), encoding="utf-8"
    )
    return artifact_filename, metadata


def predict_lbph_faces(
    image: np.ndarray,
    faces: list[DetectedFace],
    artifact_directory: Path,
    artifact_filename: str,
    distance_threshold: float,
) -> list[tuple[DetectedFace, str | None, float]]:
    model_path = artifact_directory / artifact_filename
    metadata_path = artifact_directory / f"{model_path.stem}.json"
    if not model_path.is_file() or not metadata_path.is_file():
        raise FileNotFoundError("face recognition model artifact is missing")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    label_to_member: dict[str, str] = metadata["label_to_member"]
    recognizer = cv2.face.LBPHFaceRecognizer_create()
    recognizer.read(str(model_path))
    predictions: list[tuple[DetectedFace, str | None, float]] = []
    for face in faces:
        label, distance = recognizer.predict(normalized_face_crop(image, face))
        member_id = label_to_member.get(str(label)) if distance <= distance_threshold else None
        predictions.append((face, member_id, float(distance)))
    return predictions
