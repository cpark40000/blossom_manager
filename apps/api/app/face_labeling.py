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
    landmarks: tuple[float, ...] | None = None


@dataclass(frozen=True)
class TrainingFaceExample:
    member_id: str
    photo_id: str
    image: np.ndarray


@dataclass(frozen=True)
class FaceEmbeddingExample:
    member_id: str
    photo_id: str
    embedding: np.ndarray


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
                landmarks=tuple(float(value) for value in row[4:14]),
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


def _color_face_crop(image: np.ndarray, face: DetectedFace, size: int = 112) -> np.ndarray:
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
    return cv2.resize(crop, (size, size), interpolation=cv2.INTER_AREA)


def create_sface_recognizer(model_path: Path):
    if not model_path.is_file():
        raise FileNotFoundError(
            "SFace recognition model is missing. Run scripts/setup_face_detector.sh from apps/api."
        )
    return cv2.FaceRecognizerSF.create(str(model_path), "")


def sface_embedding(image: np.ndarray, face: DetectedFace, model_path: Path, recognizer=None) -> np.ndarray:
    recognizer = recognizer or create_sface_recognizer(model_path)
    if face.landmarks is not None and len(face.landmarks) == 10:
        row = np.asarray(
            [face.x, face.y, face.width, face.height, *face.landmarks, face.confidence],
            dtype=np.float32,
        )
        aligned = recognizer.alignCrop(image, row)
    else:
        aligned = _color_face_crop(image, face)
    feature = np.asarray(recognizer.feature(aligned), dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(feature))
    if norm == 0:
        raise ValueError("face embedding has zero length")
    return feature / norm


def match_detected_face(annotation_face: DetectedFace, detected_faces: list[DetectedFace]) -> DetectedFace:
    def iou(candidate: DetectedFace) -> float:
        left = max(annotation_face.x, candidate.x)
        top = max(annotation_face.y, candidate.y)
        right = min(annotation_face.x + annotation_face.width, candidate.x + candidate.width)
        bottom = min(annotation_face.y + annotation_face.height, candidate.y + candidate.height)
        intersection = max(0, right - left) * max(0, bottom - top)
        union = annotation_face.width * annotation_face.height + candidate.width * candidate.height - intersection
        return intersection / union if union else 0.0

    matched = max(detected_faces, key=iou, default=None)
    return matched if matched is not None and iou(matched) >= 0.65 else annotation_face


def _embedding_centroids(examples: list[FaceEmbeddingExample]) -> dict[str, np.ndarray]:
    grouped: dict[str, list[np.ndarray]] = {}
    for example in examples:
        grouped.setdefault(example.member_id, []).append(example.embedding)
    centroids = {}
    for member_id, embeddings in grouped.items():
        centroid = np.mean(np.stack(embeddings), axis=0)
        centroids[member_id] = centroid / np.linalg.norm(centroid)
    return centroids


def _rank_prediction(scores: dict[str, float]) -> tuple[str, float, float]:
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    member_id, similarity = ranked[0]
    second_similarity = ranked[1][1] if len(ranked) > 1 else -1.0
    return member_id, 1.0 - similarity, similarity - second_similarity


def _predict_centroid(
    embedding: np.ndarray, centroids: dict[str, np.ndarray]
) -> tuple[str, float, float]:
    return _rank_prediction({
        member_id: float(np.dot(embedding, centroid))
        for member_id, centroid in centroids.items()
    })


def _embedding_samples(examples: list[FaceEmbeddingExample]) -> dict[str, list[np.ndarray]]:
    grouped: dict[str, list[np.ndarray]] = {}
    for example in examples:
        grouped.setdefault(example.member_id, []).append(example.embedding)
    return grouped


def _predict_sample_mean(
    embedding: np.ndarray, samples: dict[str, list[np.ndarray]], top_k: int
) -> tuple[str, float, float]:
    scores = {}
    for member_id, member_samples in samples.items():
        similarities = sorted(
            (float(np.dot(embedding, sample)) for sample in member_samples),
            reverse=True,
        )
        scores[member_id] = float(np.mean(similarities[:top_k]))
    return _rank_prediction(scores)


def _summarize_sface_results(
    results: list[tuple[str, str, float, float]], validation_members: list[str], evaluation: str
) -> dict[str, object]:
    validation_member_ids = set(validation_members)
    known_results = [result for result in results if result[0] in validation_member_ids]
    best = None
    safest = None
    distance_thresholds = sorted({distance for _, _, distance, _ in results})
    margin_thresholds = sorted({0.0, *(margin for _, _, _, margin in results)})
    for threshold in distance_thresholds:
        for margin_threshold in margin_thresholds:
            accepted = [
                (actual, predicted)
                for actual, predicted, distance, margin in results
                if distance <= threshold and margin >= margin_threshold
            ]
            true_positive = sum(actual == predicted for actual, predicted in accepted)
            false_positive = sum(actual != predicted for actual, predicted in accepted)
            precision = true_positive / (true_positive + false_positive) if accepted else 1.0
            recall = true_positive / len(known_results)
            beta_squared = 0.25
            score = (
                (1 + beta_squared) * precision * recall / (beta_squared * precision + recall)
                if precision + recall else 0.0
            )
            candidate = (score, precision, recall, margin_threshold, -threshold)
            if best is None or candidate > best[0]:
                best = (candidate, threshold, margin_threshold, precision, recall)
            if false_positive == 0 and true_positive > 0:
                safe_candidate = (recall, margin_threshold, -threshold)
                if safest is None or safe_candidate > safest[0]:
                    safest = (safe_candidate, threshold, margin_threshold, precision, recall)
    assert best is not None
    selected = safest if safest is not None else best
    _, threshold, margin_threshold, precision, recall = selected
    accepted_results = [
        (actual, predicted)
        for actual, predicted, distance, margin in results
        if distance <= threshold and margin >= margin_threshold
    ]
    per_member_accuracy = {}
    for member_id in validation_members:
        member_results = [
            actual == predicted
            for actual, predicted, _, _ in results
            if actual == member_id
        ]
        per_member_accuracy[member_id] = sum(member_results) / len(member_results)
    confusion_counts: dict[tuple[str, str], int] = {}
    for actual, predicted, _, _ in results:
        if actual != predicted:
            key = (actual, predicted)
            confusion_counts[key] = confusion_counts.get(key, 0) + 1
    accepted_confusion_counts: dict[tuple[str, str], int] = {}
    for actual, predicted in accepted_results:
        if actual != predicted:
            key = (actual, predicted)
            accepted_confusion_counts[key] = accepted_confusion_counts.get(key, 0) + 1

    def confusion_summary(counts: dict[tuple[str, str], int]) -> list[dict[str, object]]:
        return [
            {
                "actual_member_id": actual,
                "predicted_member_id": predicted,
                "count": count,
            }
            for (actual, predicted), count in sorted(
                counts.items(), key=lambda item: (-item[1], item[0])
            )
        ]

    return {
        "validation_samples": len(results),
        "known_validation_samples": len(known_results),
        "unknown_validation_samples": len(results) - len(known_results),
        "accepted_samples": len(accepted_results),
        "rejected_samples": len(results) - len(accepted_results),
        "top1_accuracy": (
            sum(actual == predicted for actual, predicted, _, _ in known_results)
            / len(known_results)
        ),
        "precision": precision,
        "recall": recall,
        "recommended_threshold": round(float(threshold), 6),
        "recommended_margin": round(float(margin_threshold), 6),
        "evaluation": evaluation,
        "per_member_top1_accuracy": per_member_accuracy,
        "confusions": confusion_summary(confusion_counts),
        "accepted_confusions": confusion_summary(accepted_confusion_counts),
    }


def _calibrate_sface(
    examples: list[FaceEmbeddingExample],
    algorithm: str = "SFACE_CENTROID",
    rejection_examples: list[FaceEmbeddingExample] | None = None,
) -> dict[str, object]:
    rejection_examples = rejection_examples or []
    by_member: dict[str, list[FaceEmbeddingExample]] = {}
    for example in examples:
        by_member.setdefault(example.member_id, []).append(example)
    validation_members = sorted(member_id for member_id, items in by_member.items() if len(items) >= 4)
    if len(validation_members) < 2:
        return {
            "validation_samples": 0,
            "known_validation_samples": 0,
            "unknown_validation_samples": 0,
            "accepted_samples": 0,
            "rejected_samples": 0,
            "top1_accuracy": None,
            "precision": None,
            "recall": None,
            "recommended_threshold": 0.32,
            "recommended_margin": 0.04,
            "accepted_confusions": [],
            "note": "회원별 4개 이상 라벨이 2명 이상 필요해 보수적 기본 임계값을 사용했습니다.",
        }
    fold_count = min(5, max(len(by_member[member_id]) for member_id in validation_members))
    results: list[tuple[str, str, float, float]] = []
    for fold in range(fold_count):
        holdouts: list[FaceEmbeddingExample] = []
        training: list[FaceEmbeddingExample] = []
        for member_id, items in by_member.items():
            ordered = sorted(items, key=lambda item: item.photo_id)
            if member_id in validation_members:
                holdout = ordered[fold % len(ordered)]
                holdouts.append(holdout)
                training.extend(item for item in ordered if item is not holdout)
            else:
                training.extend(ordered)
        holdouts.extend(rejection_examples[fold::fold_count])
        centroids = _embedding_centroids(training)
        samples = _embedding_samples(training)
        for holdout in holdouts:
            if algorithm == "SFACE_NEAREST_SAMPLE":
                predicted_member_id, distance, margin = _predict_sample_mean(holdout.embedding, samples, 1)
            elif algorithm == "SFACE_TOP3_SAMPLE_MEAN":
                predicted_member_id, distance, margin = _predict_sample_mean(holdout.embedding, samples, 3)
            else:
                predicted_member_id, distance, margin = _predict_centroid(holdout.embedding, centroids)
            results.append((holdout.member_id, predicted_member_id, distance, margin))
    descriptions = {
        "SFACE_CENTROID": "cosine centroid",
        "SFACE_NEAREST_SAMPLE": "cosine nearest sample",
        "SFACE_TOP3_SAMPLE_MEAN": "cosine top-3 sample mean",
    }
    return _summarize_sface_results(
        results,
        validation_members,
        f"repeated per-member holdout with open-set negatives, {descriptions[algorithm]}, zero-error-first distance and margin thresholds",
    )


def _validation_selection_key(algorithm: str, metrics: dict[str, object]) -> tuple[float, ...]:
    if not metrics.get("validation_samples"):
        return (-1.0, -1.0, -1.0, -1.0, -1.0)
    precision = float(metrics["precision"])
    recall = float(metrics["recall"])
    f_score = 1.25 * precision * recall / (0.25 * precision + recall) if precision + recall else 0.0
    stable_preference = {
        "SFACE_CENTROID": 2.0,
        "SFACE_NEAREST_SAMPLE": 1.0,
        "SFACE_TOP3_SAMPLE_MEAN": 0.0,
    }[algorithm]
    return (f_score, precision, recall, float(metrics["top1_accuracy"]), stable_preference)


def train_sface_model(
    examples: list[FaceEmbeddingExample], artifact_directory: Path, model_id: str
) -> tuple[str, dict[str, object]]:
    counts: dict[str, int] = {}
    for example in examples:
        counts[example.member_id] = counts.get(example.member_id, 0) + 1
    eligible_members = sorted(member_id for member_id, count in counts.items() if count >= 3)
    if len(eligible_members) < 2:
        raise ValueError("최소 2명, 회원별 3개 이상의 얼굴 라벨이 필요합니다.")
    training_examples = [example for example in examples if example.member_id in eligible_members]
    rejection_examples = [example for example in examples if example.member_id not in eligible_members]
    classifier_comparison = {
        algorithm: _calibrate_sface(training_examples, algorithm, rejection_examples)
        for algorithm in (
            "SFACE_CENTROID",
            "SFACE_NEAREST_SAMPLE",
            "SFACE_TOP3_SAMPLE_MEAN",
        )
    }
    if any(metrics.get("validation_samples") for metrics in classifier_comparison.values()):
        algorithm = max(
            classifier_comparison,
            key=lambda candidate: _validation_selection_key(candidate, classifier_comparison[candidate]),
        )
    else:
        algorithm = "SFACE_CENTROID"
    validation = classifier_comparison[algorithm]
    centroids = _embedding_centroids(training_examples)
    samples = _embedding_samples(training_examples)
    metadata = {
        "algorithm": algorithm,
        "member_face_counts": {member_id: counts[member_id] for member_id in eligible_members},
        "training_face_count": len(training_examples),
        "validation": validation,
        "classifier_comparison": classifier_comparison,
    }
    artifact_directory.mkdir(parents=True, exist_ok=True)
    artifact_filename = f"{model_id}.sface.json"
    artifact = {
        **metadata,
        "centroids": {member_id: centroid.tolist() for member_id, centroid in centroids.items()},
        "samples": {
            member_id: [embedding.tolist() for embedding in member_samples]
            for member_id, member_samples in samples.items()
        },
    }
    artifact_path = artifact_directory / artifact_filename
    artifact_path.write_text(
        json.dumps(artifact, ensure_ascii=False, sort_keys=True), encoding="utf-8"
    )
    artifact_path.chmod(0o600)
    return artifact_filename, metadata


def predict_sface_faces(
    image: np.ndarray,
    faces: list[DetectedFace],
    recognizer_model_path: Path,
    artifact_directory: Path,
    artifact_filename: str,
    distance_threshold: float,
) -> list[tuple[DetectedFace, str | None, float]]:
    artifact_path = artifact_directory / artifact_filename
    if not artifact_path.is_file():
        raise FileNotFoundError("face recognition model artifact is missing")
    artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
    algorithm = artifact.get("algorithm", "SFACE_CENTROID")
    margin_threshold = float(artifact.get("validation", {}).get("recommended_margin", 0.04))
    centroids = {
        member_id: np.asarray(values, dtype=np.float32)
        for member_id, values in artifact["centroids"].items()
    }
    samples = {
        member_id: [np.asarray(sample, dtype=np.float32) for sample in member_samples]
        for member_id, member_samples in artifact.get("samples", {}).items()
    }
    recognizer = create_sface_recognizer(recognizer_model_path)
    predictions = []
    for face in faces:
        embedding = sface_embedding(image, face, recognizer_model_path, recognizer)
        if algorithm == "SFACE_NEAREST_SAMPLE" and samples:
            member_id, distance, margin = _predict_sample_mean(embedding, samples, 1)
        elif algorithm == "SFACE_TOP3_SAMPLE_MEAN" and samples:
            member_id, distance, margin = _predict_sample_mean(embedding, samples, 3)
        else:
            member_id, distance, margin = _predict_centroid(embedding, centroids)
        is_confident = distance <= distance_threshold and margin >= margin_threshold
        predictions.append((face, member_id if is_confident else None, distance))
    return predictions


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
    model_path = artifact_directory / artifact_filename
    recognizer.write(str(model_path))
    model_path.chmod(0o600)
    metadata = {
        "algorithm": "LBPH",
        "label_to_member": {str(label): member_id for member_id, label in member_to_label.items()},
        "member_face_counts": {member_id: counts[member_id] for member_id in eligible_members},
        "training_face_count": len(training_examples),
        "validation": validation,
    }
    metadata_path = artifact_directory / f"{model_id}.json"
    metadata_path.write_text(
        json.dumps(metadata, ensure_ascii=False, sort_keys=True), encoding="utf-8"
    )
    metadata_path.chmod(0o600)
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
