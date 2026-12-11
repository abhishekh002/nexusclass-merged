"""Dlib 128-D face recognition pipeline for student Face ID login and classroom attendance."""

from __future__ import annotations

import io
from functools import lru_cache

import dlib
import face_recognition_models
import numpy as np
from PIL import Image, ImageOps

from app.db.db import get_all_students

FACE_MATCH_THRESHOLD = 0.6
FACE_MATCH_MARGIN = 0.05
FACE_DETECTION_UPSAMPLE = 2

_cached_model_data = None


@lru_cache(maxsize=1)
def load_dlib_models():
    detector = dlib.get_frontal_face_detector()
    shape_predictor = dlib.shape_predictor(
        face_recognition_models.pose_predictor_model_location()
    )
    face_recognition_model = dlib.face_recognition_model_v1(
        face_recognition_models.face_recognition_model_location()
    )
    return detector, shape_predictor, face_recognition_model


def bytes_to_rgb_array(image_bytes: bytes) -> np.ndarray:
    """Decode uploaded or webcam image bytes into an EXIF-oriented RGB uint8 numpy array."""
    img = Image.open(io.BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img).convert("RGB")
    return np.asarray(img, dtype=np.uint8)


def get_face_embeddings(image_np: np.ndarray) -> list[np.ndarray]:
    detector, shape_predictor, face_recognition_model = load_dlib_models()
    faces = detector(image_np, FACE_DETECTION_UPSAMPLE)

    encodings = []
    for face in faces:
        shape = shape_predictor(image_np, face)
        descriptor = face_recognition_model.compute_face_descriptor(image_np, shape, 1)
        encodings.append(np.asarray(descriptor, dtype=np.float64))
    return encodings


def get_trained_model(force_refresh: bool = False):
    global _cached_model_data
    if _cached_model_data is not None and not force_refresh:
        return _cached_model_data

    students = get_all_students()
    if not students:
        _cached_model_data = None
        return None

    embeddings = []
    student_ids = []
    students_by_id = {}
    for student in students:
        embedding = student.get("face_embedding")
        student_id = student.get("student_id")
        if embedding is None or student_id is None:
            continue

        embedding_arr = np.asarray(embedding, dtype=np.float64)
        if embedding_arr.shape != (128,) or not np.isfinite(embedding_arr).all():
            continue

        embeddings.append(embedding_arr)
        student_ids.append(student_id)
        students_by_id[str(student_id)] = student

    if not embeddings:
        _cached_model_data = None
        return None

    _cached_model_data = {
        "x": embeddings,
        "y": student_ids,
        "students_by_id": students_by_id,
    }
    return _cached_model_data


def train_classifier() -> bool:
    return get_trained_model(force_refresh=True) is not None


def predict_attendance(class_image_np: np.ndarray, candidate_student_ids=None):
    encodings = get_face_embeddings(class_image_np)
    model_data = get_trained_model()

    if model_data is None:
        return {}, [], len(encodings)

    candidate_ids = (
        None
        if candidate_student_ids is None
        else {str(student_id) for student_id in candidate_student_ids}
    )
    candidate_profiles = [
        (embedding, student_id)
        for embedding, student_id in zip(model_data["x"], model_data["y"])
        if candidate_ids is None or str(student_id) in candidate_ids
    ]
    embeddings = [profile[0] for profile in candidate_profiles]
    student_ids = [profile[1] for profile in candidate_profiles]
    all_students = list(dict.fromkeys(student_ids))
    detected_students = {}

    for encoding in encodings:
        distances_by_student = {}
        for embedding, student_id in zip(embeddings, student_ids):
            distance = float(np.linalg.norm(embedding - encoding))
            distances_by_student[student_id] = min(
                distance,
                distances_by_student.get(student_id, float("inf")),
            )

        closest_matches = sorted(
            distances_by_student.items(),
            key=lambda match: match[1],
        )
        if not closest_matches:
            continue

        best_student_id, best_distance = closest_matches[0]
        is_ambiguous = (
            len(closest_matches) > 1
            and closest_matches[1][1] - best_distance <= FACE_MATCH_MARGIN
        )
        if best_distance <= FACE_MATCH_THRESHOLD and not is_ambiguous:
            detected_students[best_student_id] = True

    return detected_students, all_students, len(encodings)


def identify_student_by_face(image_np: np.ndarray) -> dict:
    """Match a single-person webcam/photo capture to a registered student profile."""
    encodings = get_face_embeddings(image_np)
    if not encodings:
        raise ValueError("No face detected. Center your face in good lighting and try again.")
    if len(encodings) > 1:
        raise ValueError("Multiple faces detected. Only one person should be in the frame.")

    # Refresh cache so newly enrolled students can sign in right away
    model_data = get_trained_model(force_refresh=True)
    if model_data is None:
        raise ValueError("No registered student face profiles found yet.")

    encoding = encodings[0]
    distances_by_student = {}
    for embedding, student_id in zip(model_data["x"], model_data["y"]):
        distance = float(np.linalg.norm(embedding - encoding))
        distances_by_student[student_id] = min(
            distance,
            distances_by_student.get(student_id, float("inf")),
        )

    closest_matches = sorted(distances_by_student.items(), key=lambda m: m[1])
    if not closest_matches:
        raise ValueError("No matching student profile found.")

    best_student_id, best_distance = closest_matches[0]
    is_ambiguous = (
        len(closest_matches) > 1
        and closest_matches[1][1] - best_distance <= FACE_MATCH_MARGIN
    )
    if best_distance > FACE_MATCH_THRESHOLD or is_ambiguous:
        raise ValueError("Face not recognized. Please try again or register a new student account.")

    student = dict(model_data["students_by_id"][str(best_student_id)])
    student.pop("face_embedding", None)
    has_voice = student.get("voice_embedding") is not None
    student.pop("voice_embedding", None)
    student["has_voice"] = has_voice
    return student
