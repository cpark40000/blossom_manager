"""Evaluate current face labels without activating or persisting a model version."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
from sqlalchemy import select

from app.config import face_dataset_path, face_detector_model_path, face_recognizer_model_path
from app.database import SessionLocal
from app.face_labeling import (
    DetectedFace,
    FaceEmbeddingExample,
    create_sface_recognizer,
    detect_faces,
    match_detected_face,
    resolve_source_photo,
    sface_embedding,
    train_sface_model,
)
from app.models import FaceAnnotation, FaceDatasetPhoto, FaceLabelStatus, Member, MemberStatus


def main() -> None:
    with SessionLocal() as session:
        rows = session.execute(
            select(FaceAnnotation, FaceDatasetPhoto)
            .join(FaceDatasetPhoto, FaceDatasetPhoto.id == FaceAnnotation.dataset_photo_id)
            .where(
                FaceAnnotation.label_status == FaceLabelStatus.LABELED,
                FaceAnnotation.member_id.is_not(None),
                FaceAnnotation.member_id.in_(select(Member.id).where(
                    Member.status.in_((MemberStatus.ACTIVE, MemberStatus.RESTING))
                )),
            )
        ).all()
        names = {member.id: member.name for member in session.scalars(select(Member))}

    image_cache: dict[str, object] = {}
    detection_cache: dict[str, list[DetectedFace]] = {}
    examples: list[FaceEmbeddingExample] = []
    recognizer = create_sface_recognizer(face_recognizer_model_path())
    for annotation, photo in rows:
        if photo.id not in image_cache:
            path = resolve_source_photo(face_dataset_path(), photo.source_filename)
            image_cache[photo.id] = cv2.imread(str(path))
            detection_cache[photo.id] = detect_faces(path, face_detector_model_path())
        image = image_cache[photo.id]
        if image is None:
            continue
        annotation_face = DetectedFace(
            annotation.x,
            annotation.y,
            annotation.width,
            annotation.height,
            annotation.confidence,
        )
        face = match_detected_face(annotation_face, detection_cache[photo.id])
        examples.append(FaceEmbeddingExample(
            member_id=annotation.member_id,
            photo_id=photo.id,
            embedding=sface_embedding(image, face, face_recognizer_model_path(), recognizer),
        ))

    with TemporaryDirectory(prefix="blossom-face-evaluation-") as temporary_directory:
        _, metrics = train_sface_model(examples, Path(temporary_directory), "evaluation")

    counts = metrics["member_face_counts"]
    validation = dict(metrics["validation"])
    per_member_accuracy = validation.pop("per_member_top1_accuracy", {})
    confusions = validation.pop("confusions", [])
    accepted_confusions = validation.pop("accepted_confusions", [])
    report = {
        "algorithm": metrics["algorithm"],
        "eligible_member_count": len(counts),
        "training_face_count": metrics["training_face_count"],
        "validation": validation,
        "classifier_comparison": {
            algorithm: {
                key: result[key]
                for key in (
                    "validation_samples",
                    "known_validation_samples",
                    "unknown_validation_samples",
                    "top1_accuracy",
                    "precision",
                    "recall",
                    "recommended_threshold",
                    "recommended_margin",
                )
            }
            for algorithm, result in metrics["classifier_comparison"].items()
        },
        "weakest_members": [
            {"name": names.get(member_id, member_id), "top1_accuracy": accuracy}
            for member_id, accuracy in sorted(
                per_member_accuracy.items(), key=lambda item: (item[1], names.get(item[0], item[0]))
            )[:10]
        ],
        "common_confusions": [
            {
                "actual": names.get(item["actual_member_id"], item["actual_member_id"]),
                "predicted": names.get(item["predicted_member_id"], item["predicted_member_id"]),
                "count": item["count"],
            }
            for item in confusions[:10]
        ],
        "accepted_confusions": [
            {
                "actual": names.get(item["actual_member_id"], item["actual_member_id"]),
                "predicted": names.get(item["predicted_member_id"], item["predicted_member_id"]),
                "count": item["count"],
            }
            for item in accepted_confusions
        ],
        "eligible_members": {
            names.get(member_id, member_id): count
            for member_id, count in sorted(counts.items(), key=lambda item: names.get(item[0], item[0]))
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
