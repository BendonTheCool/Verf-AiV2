"""Local wav2vec2 voice deepfake screening; model weights cache under Hugging Face."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import soundfile as sf
import torch
from transformers import AutoFeatureExtractor, AutoModelForAudioClassification

from local_detector import DEVICE, DEVICE_NAME

MODEL_ID = "MelodyMachine/Deepfake-audio-detection"
WINDOW_SECONDS = 4
MAX_WINDOWS = 60
_MODEL = None
_PROCESSOR = None
_MODEL_DEVICE = DEVICE
_MODEL_LOCK = threading.Lock()


def model_loaded() -> bool:
    return _MODEL is not None


def _load_model():
    global _MODEL, _PROCESSOR, _MODEL_DEVICE
    if _MODEL is not None:
        return _PROCESSOR, _MODEL
    with _MODEL_LOCK:
        if _MODEL is None:
            try:
                # This checkpoint contains a Wav2Vec2 feature extractor but no tokenizer.
                # AutoProcessor tries to load the missing tokenizer files and raises a
                # misleading TypeError; feature extraction is all classification needs.
                _PROCESSOR = AutoFeatureExtractor.from_pretrained(MODEL_ID)
                _MODEL = AutoModelForAudioClassification.from_pretrained(MODEL_ID, use_safetensors=True)
            except Exception as exc:
                _PROCESSOR = None
                _MODEL = None
                print(
                    f"Voice model load failed ({type(exc).__name__}): {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                raise RuntimeError(
                    "The audio was decoded, but the local voice model could not finish loading. "
                    "Its first download may be incomplete; check internet access to Hugging Face "
                    "and see server-error.log for the cause."
                ) from exc
            try:
                _MODEL.to(DEVICE)
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
                _MODEL.to("cpu")
                _MODEL_DEVICE = torch.device("cpu")
            _MODEL.eval()
    return _PROCESSOR, _MODEL


def _decode_to_wav(source: str, destination: str):
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-v", "error", "-y", "-i", source,
        "-map", "0:a:0", "-t", str(WINDOW_SECONDS * MAX_WINDOWS), "-vn", "-sn", "-dn",
        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-f", "wav", destination,
    ]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Audio decoding took too long. Try a shorter clip.") from exc
    if completed.returncode != 0:
        diagnostic = " ".join((completed.stderr or "").split())
        diagnostic = diagnostic.replace(source, Path(source).name)
        if diagnostic:
            print(f"Audio decoder rejected {Path(source).name}: {diagnostic[:1200]}", file=sys.stderr, flush=True)
            detail = f" Decoder detail: {diagnostic[:360]}"
        else:
            detail = " The file may be damaged, encrypted, or missing an audio track."
        raise ValueError(
            "Could not decode the audio stream. Check that the recording is complete and contains an audio track."
            f"{detail}"
        )
    if not Path(destination).is_file() or Path(destination).stat().st_size <= 44:
        raise ValueError("The selected file decoded without an audio stream. Choose a recording that contains audible speech.")


def analyze_audio(path: str) -> dict:
    global _MODEL_DEVICE
    with tempfile.TemporaryDirectory(prefix="Verif-AI-audio-") as temp_dir:
        wav_path = str(Path(temp_dir) / "decoded.wav")
        _decode_to_wav(path, wav_path)
        model_phase = False
        try:
            with sf.SoundFile(wav_path) as audio:
                sample_rate = audio.samplerate
                sample_count = len(audio)
                duration = sample_count / sample_rate
                if duration < 0.35:
                    raise ValueError("The audio is too short. Choose a speech recording at least 0.35 seconds long.")
                if duration > WINDOW_SECONDS * MAX_WINDOWS:
                    duration = WINDOW_SECONDS * MAX_WINDOWS
                processor, model = _load_model()
                model_phase = True
                window_samples = WINDOW_SECONDS * sample_rate
                probabilities = []
                timestamps = []
                for start in range(0, min(sample_count, int(duration * sample_rate)), window_samples):
                    audio.seek(start)
                    waveform = audio.read(window_samples, dtype="float32", always_2d=False)
                    if waveform.size < int(sample_rate * 0.35):
                        continue
                    waveform = np.asarray(waveform, dtype=np.float32)
                    inputs = processor(waveform, sampling_rate=sample_rate, return_tensors="pt", padding=True)
                    inputs = {key: value.to(_MODEL_DEVICE) for key, value in inputs.items()}
                    try:
                        with torch.inference_mode():
                            logits = model(**inputs).logits
                            probabilities_by_label = torch.softmax(logits, dim=-1)[0]
                    except torch.cuda.OutOfMemoryError:
                        if _MODEL_DEVICE.type != "cuda":
                            raise
                        torch.cuda.empty_cache()
                        _MODEL_DEVICE = torch.device("cpu")
                        model.to(_MODEL_DEVICE)
                        inputs = {key: value.to(_MODEL_DEVICE) for key, value in inputs.items()}
                        with torch.inference_mode():
                            logits = model(**inputs).logits
                            probabilities_by_label = torch.softmax(logits, dim=-1)[0]
                    labels = {int(index): str(label).lower() for index, label in model.config.id2label.items()}
                    fake_indices = [index for index, label in labels.items() if "fake" in label or "spoof" in label or "synthetic" in label]
                    if not fake_indices:
                        raise RuntimeError("The configured voice model does not expose a fake/spoof output label.")
                    probabilities.append(float(probabilities_by_label[fake_indices].sum().item()))
                    timestamps.append(start / sample_rate)
        except RuntimeError:
            raise
        except ValueError as exc:
            if model_phase:
                print(f"Voice model scoring failed (ValueError): {exc}", file=sys.stderr, flush=True)
                raise RuntimeError("The audio was decoded, but the voice model could not score it. See server-error.log for details.") from exc
            raise
        except Exception as exc:
            if model_phase:
                print(f"Voice model scoring failed ({type(exc).__name__}): {exc}", file=sys.stderr, flush=True)
                raise RuntimeError("The audio was decoded, but the voice model could not score it. See server-error.log for details.") from exc
            raise ValueError("Could not read the decoded audio. Choose a speech recording with a supported format.") from exc

    if not probabilities:
        raise ValueError("No usable speech segments were found in this file.")
    mean_fake = float(np.mean(probabilities))
    peak_fake = float(np.max(probabilities))
    has_low_segment = any(score <= 0.25 for score in probabilities)
    has_high_segment = any(score >= 0.75 for score in probabilities)
    mixed_segments = has_low_segment and has_high_segment
    if mixed_segments:
        verdict = "Mixed segment scores — inconclusive"
        score_note = (
            "The model scored different parts of this clip very differently. Treat the result as inconclusive, "
            "not as evidence that the whole recording is synthetic. The model score is not a calibrated real-world "
            "probability and can be unreliable on unfamiliar voices, microphones, compression, and background sound."
        )
    else:
        verdict = "Strong synthetic-voice signal" if mean_fake >= 0.75 else "Some synthetic-voice signal" if mean_fake >= 0.45 else "Lower synthetic-voice signal"
        score_note = "Model score is not a calibrated real-world probability. It can be unreliable on unfamiliar generators, languages, microphones, compression, or background sound."
    return {
        "media_type": "audio",
        "model_name": MODEL_ID,
        "device": f"{DEVICE_NAME} · CPU fallback" if DEVICE.type == "cuda" and _MODEL_DEVICE.type == "cpu" else DEVICE_NAME,
        "verdict": verdict,
        "fake_score": mean_fake,
        "peak_fake_score": peak_fake,
        "segments_scanned": len(probabilities),
        "duration_scanned": min(duration, timestamps[-1] + WINDOW_SECONDS),
        "segment_scores": probabilities,
        "timestamps": timestamps,
        "score_note": score_note,
    }
