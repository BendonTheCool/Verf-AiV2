"""Fetch the pinned YuNet face detector and verify its SHA-256 digest."""
from hashlib import sha256
from pathlib import Path

from huggingface_hub import hf_hub_download

MODEL_DIR = Path(__file__).resolve().parent / "models"
MODEL_DIR.mkdir(exist_ok=True)
REVISION = "f569e2b7d9c2a8b879b620ffa4fe213bd05a6d9f"
FILENAME = "face_detection_yunet_2023mar.onnx"
EXPECTED_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"

path = Path(
    hf_hub_download(
        repo_id="yyouretoast/deepfake-detector",
        filename=FILENAME,
        revision=REVISION,
        local_dir=str(MODEL_DIR),
    )
)
actual_sha256 = sha256(path.read_bytes()).hexdigest()
if actual_sha256 != EXPECTED_SHA256:
    raise RuntimeError(f"Checksum mismatch for {FILENAME}: {actual_sha256}")
print(f"Verified {FILENAME}")
