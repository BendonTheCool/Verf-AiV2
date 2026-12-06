"""Local DFDC frame detector. Video frames are decoded and scored on this computer."""
from __future__ import annotations

import hashlib
from pathlib import Path

import cv2
import numpy as np
import timm
import torch
from PIL import Image, ImageOps
from torch import nn

ROOT = Path(__file__).resolve().parent
MODELS = ROOT / "models"
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
DEVICE_NAME = torch.cuda.get_device_name(0) if DEVICE.type == "cuda" else "CPU (CUDA GPU unavailable)"
MODEL_TITLE = "DFDC EfficientNet-B7 face-frame detector"
MODEL_REVISION = "selimsef/dfdc_deepfake_challenge release 0.0.1"
WEIGHT_NAME = "dfdc_b7.pth"
WEIGHT_SHA256 = "9db77ab9318863e2f8ab287c8eb83c2232584b82dc2fb41f1d614ddd7900cccb"
YUNET_NAME = "face_detection_yunet_2023mar.onnx"
YUNET_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
INPUT_SIZE = 380
# EfficientNet-B7 at 380 px is roughly 100x slower on a CPU, so CPU-only hosts
# (such as Streamlit Community Cloud) sample fewer frames to finish in minutes.
MAX_VIDEO_FRAMES = 900 if DEVICE.type == "cuda" else 48
MAX_THOROUGH_VIDEO_FRAMES = 1800 if DEVICE.type == "cuda" else 120
BATCH_SIZE = 4
_engine = None


class DeepFakeClassifier(nn.Module):
    """Architecture used by the published DFDC checkpoint."""

    def __init__(self):
        super().__init__()
        self.encoder = timm.create_model("tf_efficientnet_b7_ns", pretrained=False)
        self.avg_pool = nn.AdaptiveAvgPool2d((1, 1))
        self.fc = nn.Linear(2560, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        features = self.encoder.forward_features(x)
        return self.fc(self.avg_pool(features).flatten(1))


def _verified_path(name: str, expected: str) -> Path:
    path = MODELS / name
    if not path.is_file():
        raise RuntimeError(f"Missing local model file {name}. Run .\\setup.ps1 to install it.")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise RuntimeError(f"Model file {name} failed its SHA-256 check. Run .\\setup.ps1 again.")
    return path


def load_engine():
    global _engine
    if _engine is not None:
        return _engine
    if not (MODELS / WEIGHT_NAME).is_file() or not (MODELS / YUNET_NAME).is_file():
        # Hosted deployments do not run setup.ps1; fetch the pinned weights instead.
        from model_setup import ensure_models

        ensure_models()
    weight_path = _verified_path(WEIGHT_NAME, WEIGHT_SHA256)
    yunet_path = _verified_path(YUNET_NAME, YUNET_SHA256)

    # This published legacy checkpoint includes NumPy scalar metadata and is not
    # compatible with PyTorch 2.2's weights_only loader. Hash verification above
    # limits loading to the pinned release artifact before deserialization.
    checkpoint = torch.load(weight_path, map_location="cpu", weights_only=False)
    state = checkpoint.get("state_dict", checkpoint)
    state = {key.removeprefix("module."): value for key, value in state.items()}
    model = DeepFakeClassifier().to(DEVICE)
    model.load_state_dict(state, strict=True)
    model.eval()
    if DEVICE.type == "cuda":
        model.half()
        model.to(memory_format=torch.channels_last)
        torch.backends.cudnn.benchmark = True

    yunet = cv2.FaceDetectorYN.create(
        model=str(yunet_path), config="", input_size=(300, 300),
        score_threshold=0.6, nms_threshold=0.3, top_k=5000,
    )
    _engine = {"model": model, "yunet": yunet, "device": DEVICE_NAME}
    return _engine


def _prepare_face(rgb: np.ndarray, engine) -> np.ndarray | None:
    height, width = rgb.shape[:2]
    scale = 0.5 if max(width, height) > 1000 else (2.0 if max(width, height) < 300 else 1.0)
    detect_w, detect_h = max(1, int(width * scale)), max(1, int(height * scale))
    detect_img = cv2.resize(rgb, (detect_w, detect_h), interpolation=cv2.INTER_AREA) if scale != 1 else rgb
    engine["yunet"].setInputSize((detect_w, detect_h))
    _, faces = engine["yunet"].detect(cv2.cvtColor(detect_img, cv2.COLOR_RGB2BGR))
    if faces is None or not len(faces):
        return None
    face = max(faces, key=lambda item: float(item[-1]))
    x, y, w, h = (int(round(float(value) / scale)) for value in face[:4])
    pad_x, pad_y = w // 3, h // 3
    x0, y0 = max(x - pad_x, 0), max(y - pad_y, 0)
    x1, y1 = min(x + w + pad_x, width), min(y + h + pad_y, height)
    crop = rgb[y0:y1, x0:x1]
    if crop.size == 0:
        return None
    # Match the competition preprocessing: preserve aspect, then pad to square.
    ch, cw = crop.shape[:2]
    ratio = INPUT_SIZE / max(ch, cw)
    resized = cv2.resize(crop, (max(1, round(cw * ratio)), max(1, round(ch * ratio))), interpolation=cv2.INTER_AREA if ratio < 1 else cv2.INTER_CUBIC)
    square = np.zeros((INPUT_SIZE, INPUT_SIZE, 3), dtype=np.uint8)
    top, left = (INPUT_SIZE - resized.shape[0]) // 2, (INPUT_SIZE - resized.shape[1]) // 2
    square[top:top + resized.shape[0], left:left + resized.shape[1]] = resized
    return square


def _tensor(rgb: np.ndarray) -> torch.Tensor:
    value = torch.from_numpy(np.ascontiguousarray(rgb)).permute(2, 0, 1).float() / 255.0
    mean = torch.tensor([0.485, 0.456, 0.406], dtype=value.dtype).view(3, 1, 1)
    std = torch.tensor([0.229, 0.224, 0.225], dtype=value.dtype).view(3, 1, 1)
    return (value - mean) / std


def _predict(crops: list[np.ndarray], engine) -> list[float]:
    if not crops:
        return []
    model = engine["model"]
    probabilities: list[float] = []
    with torch.inference_mode():
        for start in range(0, len(crops), BATCH_SIZE):
            batch = torch.stack([_tensor(crop) for crop in crops[start:start + BATCH_SIZE]]).to(DEVICE)
            if DEVICE.type == "cuda":
                batch = batch.to(dtype=torch.float16, memory_format=torch.channels_last)
            logits = model(batch).float().view(-1)
            probabilities.extend(torch.sigmoid(logits).cpu().tolist())
    return probabilities


def _zone(score: float):
    if score >= 0.60:
        return "Manipulation signal detected", "likely_manipulated"
    if score <= 0.40:
        return "No strong manipulation signal", "no_strong_signal"
    return "Inconclusive", "inconclusive"


def _aggregate(scores: list[float]) -> float:
    """Use the author's published confident-frame aggregation rule."""
    values = np.asarray(scores, dtype=np.float64)
    n = len(values)
    high = values > 0.8
    low = values < 0.2
    if int(high.sum()) > n // 2.5 and int(high.sum()) > 11:
        return float(values[high].mean())
    if int(low.sum()) > 0.9 * n:
        return float(values[low].mean())
    return float(values.mean())


def _localized_high_signal(scores: list[float], timestamps: list[float]) -> dict | None:
    """Find a short, sustained burst of very high frame scores.

    This is a second diagnostic alongside the published whole-video score. It
    is deliberately reported as a localized model signal, not as proof that a
    video is fake.
    """
    if not scores or len(scores) != len(timestamps):
        return None

    gaps = [b - a for a, b in zip(timestamps, timestamps[1:]) if b > a]
    typical_gap = float(np.median(gaps)) if gaps else 0.0
    # Samples may be sparse in long videos, so define adjacency relative to
    # their sampling interval while still joining ordinary frame-by-frame data.
    max_gap = max(0.1, typical_gap * 1.6)
    runs: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = []

    for score, timestamp in zip(scores, timestamps):
        if score >= 0.8 and (not current or timestamp - current[-1][1] <= max_gap):
            current.append((float(score), float(timestamp)))
        else:
            if current:
                runs.append(current)
            current = [(float(score), float(timestamp))] if score >= 0.8 else []
    if current:
        runs.append(current)

    eligible = [run for run in runs if len(run) >= 4 and float(np.mean([item[0] for item in run])) >= 0.9]
    if not eligible:
        return None
    strongest = max(eligible, key=lambda run: (len(run), float(np.mean([item[0] for item in run]))))
    values = [item[0] for item in strongest]
    return {
        "frames": len(strongest),
        "start_seconds": round(strongest[0][1], 3),
        "end_seconds": round(strongest[-1][1], 3),
        "mean_score": round(float(np.mean(values)), 4),
        "peak_score": round(max(values), 4),
    }


def analyze_video(path: str, progress_callback=None, max_frames: int = MAX_VIDEO_FRAMES):
    engine = load_engine()
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise ValueError("This video could not be opened. Try an MP4 or MOV with a supported codec.")
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = float(cap.get(cv2.CAP_PROP_FPS)) or 30.0
    if total < 1:
        cap.release()
        raise ValueError("No readable video frames were found.")
    frame_limit = max(1, min(int(max_frames), MAX_THOROUGH_VIDEO_FRAMES))
    selected = np.unique(np.linspace(0, total - 1, min(total, frame_limit)).astype(int))
    selected_set = set(selected.tolist())
    if progress_callback:
        progress_callback(0, len(selected))
    frame_scores: list[float] = []
    timestamps: list[float] = []
    crops: list[np.ndarray] = []
    batch_indices: list[int] = []
    frame_idx = 0
    scanned_frames = 0

    def score_batch():
        nonlocal crops, batch_indices
        scores = _predict(crops, engine)
        frame_scores.extend(scores)
        timestamps.extend(round(index / fps, 3) for index in batch_indices)
        crops, batch_indices = [], []

    try:
        while frame_idx < total:
            if frame_idx in selected_set:
                ok, frame = cap.read()
            else:
                # Grab skips image conversion and retains sequential video decode.
                ok = cap.grab()
                frame = None
            if not ok or (frame_idx in selected_set and frame is None):
                break
            if frame_idx in selected_set:
                scanned_frames += 1
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                face = _prepare_face(rgb, engine)
                if face is not None:
                    crops.append(face)
                    batch_indices.append(frame_idx)
                    if len(crops) >= BATCH_SIZE:
                        score_batch()
                if progress_callback:
                    progress_callback(scanned_frames, len(selected))
            frame_idx += 1
        if crops:
            score_batch()
    finally:
        cap.release()
    if not frame_scores:
        raise ValueError("No clear face was found in the sampled frames. Try a video with a larger, unobstructed face.")
    probability = _aggregate(frame_scores)
    localized_signal = _localized_high_signal(frame_scores, timestamps)
    verdict, zone = _zone(probability)
    if localized_signal is not None and probability <= 0.4:
        verdict, zone = "Localized manipulation signal detected", "likely_manipulated"
    return {
        "media_type": "video", "fake_probability": probability, "verdict": verdict, "zone": zone,
        "frames_sampled": len(frame_scores), "frames_scanned": scanned_frames,
        "video_frames": total, "faces_detected": len(frame_scores),
        "frame_probabilities": [round(float(value), 4) for value in frame_scores],
        "timestamps": timestamps, "max_frame_probability": float(np.max(frame_scores)),
        "mean_frame_probability": float(np.mean(frame_scores)), "device": engine["device"],
        "localized_signal": localized_signal,
        "scan_limit": frame_limit,
        "model_name": MODEL_TITLE, "model_revision": MODEL_REVISION,
    }


def analyze_image(data: bytes):
    engine = load_engine()
    image = ImageOps.exif_transpose(Image.open(__import__("io").BytesIO(data))).convert("RGB")
    face = _prepare_face(np.asarray(image), engine)
    if face is None:
        raise ValueError("No clear face was found in this photo. Try a face that is larger and unobstructed.")
    probability = _predict([face], engine)[0]
    verdict, zone = _zone(probability)
    return {
        "media_type": "image", "fake_probability": probability, "verdict": verdict, "zone": zone,
        "frames_sampled": 1, "video_frames": 1, "faces_detected": 1,
        "frame_probabilities": [round(probability, 4)], "timestamps": [0.0],
        "max_frame_probability": probability, "mean_frame_probability": probability,
        "device": engine["device"], "model_name": MODEL_TITLE, "model_revision": MODEL_REVISION,
    }
