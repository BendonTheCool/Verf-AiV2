"""Download and verify the pinned face-model weights when they are missing.

setup.ps1 does this on Windows. Hosted deployments (such as Streamlit Community
Cloud) do not run setup.ps1 and the weights are not stored in git, so the app
calls ensure_models() at startup and again before the first analysis.
"""
from __future__ import annotations

import hashlib
import shutil
import sys
import threading
import urllib.request
from pathlib import Path

from local_detector import MODELS, WEIGHT_NAME, WEIGHT_SHA256, YUNET_NAME, YUNET_SHA256

DFDC_URL = (
    "https://github.com/selimsef/dfdc_deepfake_challenge/releases/download/0.0.1/"
    "final_111_DeepFakeClassifier_tf_efficientnet_b7_ns_0_36"
)
YUNET_REPO = "yyouretoast/deepfake-detector"
YUNET_REVISION = "f569e2b7d9c2a8b879b620ffa4fe213bd05a6d9f"
_LOCK = threading.Lock()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download_dfdc(destination: Path):
    partial = destination.with_name(destination.name + ".part")
    with urllib.request.urlopen(DFDC_URL, timeout=60) as response, partial.open("wb") as out:
        shutil.copyfileobj(response, out, length=1024 * 1024)
    actual = _sha256(partial)
    if actual != WEIGHT_SHA256:
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"Downloaded DFDC checkpoint failed its SHA-256 check ({actual}).")
    partial.replace(destination)


def _download_yunet(destination: Path):
    from huggingface_hub import hf_hub_download

    path = Path(hf_hub_download(repo_id=YUNET_REPO, filename=YUNET_NAME, revision=YUNET_REVISION, local_dir=str(MODELS)))
    actual = _sha256(path)
    if actual != YUNET_SHA256:
        path.unlink(missing_ok=True)
        raise RuntimeError(f"Downloaded YuNet detector failed its SHA-256 check ({actual}).")
    if path.resolve() != destination.resolve():
        shutil.copyfile(path, destination)


def ensure_models():
    """Download any missing face-model file. local_detector verifies hashes again on load."""
    with _LOCK:
        MODELS.mkdir(parents=True, exist_ok=True)
        dfdc = MODELS / WEIGHT_NAME
        if not dfdc.is_file():
            print("Downloading the DFDC EfficientNet-B7 checkpoint (about 270 MB)…", file=sys.stderr, flush=True)
            _download_dfdc(dfdc)
        yunet = MODELS / YUNET_NAME
        if not yunet.is_file():
            print("Downloading the YuNet face detector…", file=sys.stderr, flush=True)
            _download_yunet(yunet)


if __name__ == "__main__":
    ensure_models()
    print("Face-model weights are present.")
