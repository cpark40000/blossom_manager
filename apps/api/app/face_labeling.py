from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2

SUPPORTED_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


@dataclass(frozen=True)
class DetectedFace:
    x: int
    y: int
    width: int
    height: int
    confidence: float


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
