"""Loopback-only FastAPI service; uploads are analyzed on this computer."""
from __future__ import annotations

import asyncio
import importlib.util
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import torch
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from local_detector import DEVICE, DEVICE_NAME, MAX_THOROUGH_VIDEO_FRAMES, MAX_VIDEO_FRAMES, MODEL_TITLE, MODELS, WEIGHT_NAME, YUNET_NAME, analyze_image, analyze_video

ROOT = Path(__file__).resolve().parent
MAX_BYTES = 100 * 1024 * 1024
STREAM_CHUNK = 1024 * 1024
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".webm", ".mkv", ".avi"}
AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a", ".m4b", ".flac", ".ogg", ".oga", ".opus", ".aac", ".aif", ".aiff", ".caf", ".amr", ".3gp", ".webm", ".mp4", ".mkv", ".mov", ".mka", ".wma"}
ALLOWED_LOCAL_HOSTS = {"127.0.0.1", "localhost"}
PUBLIC_VIDEO_SITES = {
    "YouTube": ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"),
    "X": ("x.com", "www.x.com", "twitter.com", "www.twitter.com"),
    "Instagram": ("instagram.com", "www.instagram.com", "instagr.am"),
    "Facebook": ("facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com", "fb.watch"),
    "TikTok": ("tiktok.com", "www.tiktok.com", "m.tiktok.com", "vm.tiktok.com", "vt.tiktok.com"),
}
INFERENCE_LOCK = asyncio.Lock()
LINK_DOWNLOAD_LOCK = asyncio.Lock()
PROGRESS_LOCK = threading.Lock()
PROGRESS: dict[str, dict] = {}
app = FastAPI(title="Verif-AI local analysis", docs_url=None, redoc_url=None)


def hosted_mode() -> bool:
    """True when served publicly (for example on Streamlit Community Cloud) instead of on 127.0.0.1."""
    return os.environ.get("VERIFAI_HOSTED") == "1"


@app.middleware("http")
async def restrict_to_local_host(request: Request, call_next):
    """Reject DNS-rebinding hosts and cross-site form posts to the service.

    Locally, only requests addressed to this computer are accepted. When hosted,
    any Host is accepted, but a POST must still come from a page on that same host.
    """
    host = request.headers.get("host", "").split(":", 1)[0].strip("[]").lower()
    if hosted_mode():
        # A proxy may rewrite Host, so also accept the forwarded host, and trust the
        # browser's own Sec-Fetch-Site verdict when it is present.
        forwarded = request.headers.get("x-forwarded-host", "").split(",", 1)[0].split(":", 1)[0].strip().lower()
        allowed_hosts = {host, forwarded} - {""}
    else:
        allowed_hosts = ALLOWED_LOCAL_HOSTS
        if host not in allowed_hosts:
            return JSONResponse(status_code=421, content={"detail": "Verif-AI only accepts requests addressed to this computer."})
    if request.method == "POST":
        fetch_site = request.headers.get("sec-fetch-site")
        origin = request.headers.get("origin")
        if fetch_site is not None:
            cross_site = fetch_site not in {"same-origin", "none"}
        else:
            cross_site = bool(origin) and urlsplit(origin).hostname not in allowed_hosts
        if cross_site:
            return JSONResponse(status_code=403, content={"detail": "Cross-site requests are not accepted."})
    return await call_next(request)


def _set_progress(job_id: str, phase: str, completed: int, total: int, message: str):
    with PROGRESS_LOCK:
        PROGRESS[job_id] = {
            "phase": phase, "completed": completed, "total": total,
            "message": message, "updated_at": time.time(),
        }
        expired = [key for key, value in PROGRESS.items() if time.time() - value["updated_at"] > 600]
        for key in expired:
            PROGRESS.pop(key, None)
        if len(PROGRESS) > 20:
            oldest = sorted(PROGRESS, key=lambda key: PROGRESS[key]["updated_at"])
            for key in oldest[:len(PROGRESS) - 20]:
                PROGRESS.pop(key, None)


@app.get("/")
def home():
    return FileResponse(ROOT / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/video")
def video_page():
    return FileResponse(ROOT / "video.html", headers={"Cache-Control": "no-store"})


@app.get("/photo")
def photo_page():
    return FileResponse(ROOT / "photo.html", headers={"Cache-Control": "no-store"})


@app.get("/links")
def links_page():
    return FileResponse(ROOT / "links.html", headers={"Cache-Control": "no-store"})


@app.get("/voice")
def voice_page():
    return FileResponse(ROOT / "voice.html", headers={"Cache-Control": "no-store"})


@app.get("/training")
def training_page():
    return FileResponse(ROOT / "training.html", headers={"Cache-Control": "no-store"})


@app.get("/api/status")
def status():
    audio_module = sys.modules.get("audio_detector")
    return {
        "device": DEVICE_NAME,
        "cuda": DEVICE.type == "cuda",
        "model_name": MODEL_TITLE,
        "model_installed": (MODELS / WEIGHT_NAME).is_file() and (MODELS / YUNET_NAME).is_file(),
        "audio_model_loaded": bool(audio_module and audio_module.model_loaded()),
        "audio_dependencies_installed": all(importlib.util.find_spec(name) is not None for name in ("transformers", "librosa", "soundfile", "imageio_ffmpeg")),
        "project_root": str(ROOT),
        "hosted": hosted_mode(),
        "scan_limits": {"standard": MAX_VIDEO_FRAMES, "thorough": MAX_THOROUGH_VIDEO_FRAMES},
    }


@app.get("/api/progress/{job_id}")
def progress(job_id: str):
    if not re.fullmatch(r"[a-fA-F0-9-]{16,64}", job_id):
        raise HTTPException(status_code=400, detail="Invalid analysis ID.")
    with PROGRESS_LOCK:
        state = PROGRESS.get(job_id)
        return dict(state) if state else {"phase": "idle", "completed": 0, "total": 0, "message": "Waiting for local analysis…"}


@app.get("/styles.css")
def styles():
    return FileResponse(ROOT / "styles.css", media_type="text/css", headers={"Cache-Control": "no-store"})


@app.get("/pages.css")
def pages_styles():
    return FileResponse(ROOT / "pages.css", media_type="text/css", headers={"Cache-Control": "no-store"})


@app.get("/themes.css")
def themes_styles():
    return FileResponse(ROOT / "themes.css", media_type="text/css", headers={"Cache-Control": "no-store"})


@app.get("/app.js")
def javascript():
    return FileResponse(ROOT / "app.js", media_type="text/javascript", headers={"Cache-Control": "no-store"})


@app.get("/theme.js")
def theme_javascript():
    return FileResponse(ROOT / "theme.js", media_type="text/javascript", headers={"Cache-Control": "no-store"})


@app.get("/voice.js")
def voice_javascript():
    return FileResponse(ROOT / "voice.js", media_type="text/javascript", headers={"Cache-Control": "no-store"})


@app.get("/training.js")
def training_javascript():
    return FileResponse(ROOT / "training.js", media_type="text/javascript", headers={"Cache-Control": "no-store"})


@app.get("/training_samples/{filename}")
def training_sample(filename: str):
    allowed = {"real_1.mp4", "real_2.mp4", "fake_1.mp4", "fake_2.mp4"}
    if filename not in allowed:
        raise HTTPException(status_code=404, detail="Sample not found.")
    path = ROOT / "training_samples" / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Practice samples are not installed.")
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "public, max-age=3600"})


@app.post("/api/analyze")
async def analyze(file: UploadFile = File(...), job_id: str = Form(default=""), scan_mode: str = Form(default="standard")):
    if not re.fullmatch(r"[a-fA-F0-9-]{16,64}", job_id):
        job_id = os.urandom(16).hex()
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in IMAGE_SUFFIXES | VIDEO_SUFFIXES:
        await file.close()
        raise HTTPException(status_code=415, detail="Choose a JPG, PNG, WEBP, BMP, MP4, MOV, WEBM, MKV, or AVI file.")
    content_length = file.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_BYTES:
        await file.close()
        raise HTTPException(status_code=413, detail="This file is larger than 100 MB. Choose a smaller file.")
    temp_path = None
    size = 0
    try:
        if suffix in IMAGE_SUFFIXES:
            chunks = []
            while True:
                chunk = await file.read(STREAM_CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(status_code=413, detail="This file is larger than 100 MB. Choose a smaller file.")
                chunks.append(chunk)
            data = b"".join(chunks)
            _set_progress(job_id, "queued", 0, 1, "Photo uploaded. Waiting for the local analyzer…")
            async with INFERENCE_LOCK:
                _set_progress(job_id, "analyzing", 0, 1, "Finding and scoring the face…")
                result = await run_in_threadpool(analyze_image, data)
            _set_progress(job_id, "complete", 1, 1, "Photo analysis complete.")
            return result

        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp:
            temp_path = temp.name
            while True:
                chunk = await file.read(STREAM_CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(status_code=413, detail="This file is larger than 100 MB. Choose a smaller file.")
                temp.write(chunk)
        _set_progress(job_id, "queued", 0, 0, "Video uploaded. Waiting for the local analyzer…")
        async with INFERENCE_LOCK:
            _set_progress(job_id, "loading", 0, 0, "Preparing the local model…")
            max_frames = MAX_THOROUGH_VIDEO_FRAMES if scan_mode == "thorough" else MAX_VIDEO_FRAMES
            result = await run_in_threadpool(analyze_video, temp_path, lambda done, total: _video_progress(job_id, done, total), max_frames)
        _set_progress(job_id, "complete", result["frames_scanned"], result["frames_scanned"], "Video analysis complete.")
        return result
    except Exception as exc:
        if isinstance(exc, HTTPException):
            _set_progress(job_id, "error", 0, 0, exc.detail)
            raise
        _set_progress(job_id, "error", 0, 0, "Analysis could not be completed.")
        _raise_analysis_error(exc)
    finally:
        await file.close()
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def _public_video_site(url: str) -> str:
    if len(url) > 2048:
        raise HTTPException(status_code=422, detail="That link is too long.")
    try:
        parsed = urlsplit(url.strip())
        host = (parsed.hostname or "").rstrip(".").lower()
        port = parsed.port
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Enter a valid public video link.") from exc
    if parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password:
        raise HTTPException(status_code=422, detail="Enter a valid public http or https video link without login credentials.")
    if port not in (None, 80 if parsed.scheme == "http" else 443):
        raise HTTPException(status_code=422, detail="Custom ports are not accepted for video links.")
    for platform, domains in PUBLIC_VIDEO_SITES.items():
        if host in domains:
            return platform
    supported = ", ".join(PUBLIC_VIDEO_SITES)
    raise HTTPException(status_code=422, detail=f"Use a public video link from {supported}.")


def _deno_executable() -> str | None:
    executable = shutil.which("deno")
    if executable:
        return executable
    default_path = Path.home() / ".deno" / "bin" / "deno.exe"
    return str(default_path) if default_path.is_file() else None


def _download_public_video(url: str, destination: str, platform: str, job_id: str):
    try:
        import yt_dlp
    except ImportError as exc:
        raise RuntimeError("Public-link analysis needs yt-dlp. Stop Verif-AI, run .\\setup.ps1, then restart it.") from exc

    def progress_hook(item):
        if item.get("status") != "downloading":
            return
        downloaded = int(item.get("downloaded_bytes") or 0)
        total = int(item.get("total_bytes") or item.get("total_bytes_estimate") or 0)
        if downloaded > MAX_BYTES or total > MAX_BYTES:
            raise yt_dlp.utils.DownloadError("The downloaded video exceeds the 100 MB limit.")
        _set_progress(job_id, "downloading", downloaded, total, f"Fetching the public {platform} video to this computer…")

    options = {
        "format": "best[ext=mp4]/best[ext=webm]/best",
        "outtmpl": str(Path(destination) / "media.%(ext)s"),
        "noplaylist": True,
        "no_warnings": True,
        "quiet": True,
        "max_filesize": MAX_BYTES,
        "socket_timeout": 20,
        "retries": 2,
        "fragment_retries": 2,
        "progress_hooks": [progress_hook],
        "cachedir": False,
        "overwrites": True,
    }
    deno = _deno_executable()
    if deno:
        options["js_runtimes"] = {"deno": {"path": deno}}
    try:
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(url, download=True)
            if not info:
                raise ValueError("The link did not contain a downloadable video.")
            media_path = Path(downloader.prepare_filename(info))
    except ValueError:
        raise
    except yt_dlp.utils.YoutubeDLError as exc:
        print(f"Public video fetch failed ({platform}): {type(exc).__name__}", file=sys.stderr, flush=True)
        message = str(exc).lower()
        if "100 mb" in message or "max-filesize" in message or "maximum file size" in message:
            raise ValueError("The linked video is larger than the 100 MB limit. Try a shorter or lower-resolution source.") from exc
        if platform == "YouTube" and ("javascript" in message or "js runtime" in message or "ejs" in message):
            raise ValueError("YouTube may require the Deno JavaScript runtime for this video. Install Deno, restart Verif-AI, and try again.") from exc
        raise ValueError("Could not fetch that video. It may be private, removed, region-restricted, or temporarily unavailable.") from exc

    if not media_path.is_file():
        candidates = list(Path(destination).glob("media.*"))
        if len(candidates) != 1:
            raise ValueError("The link did not provide a supported video file.")
        media_path = candidates[0]
    if not media_path.is_file() or media_path.suffix.lower() not in VIDEO_SUFFIXES:
        raise ValueError("The link did not provide a supported video file.")
    if media_path.stat().st_size > MAX_BYTES:
        raise ValueError("The linked video is larger than the 100 MB limit. Try a shorter or lower-resolution source.")
    return media_path, str(info.get("title") or media_path.name)


@app.post("/api/analyze-link")
async def analyze_link(url: str = Form(...), job_id: str = Form(default=""), scan_mode: str = Form(default="standard")):
    if not re.fullmatch(r"[a-fA-F0-9-]{16,64}", job_id):
        job_id = os.urandom(16).hex()
    url = url.strip()
    platform = _public_video_site(url)
    if platform == "YouTube" and not _deno_executable():
        raise HTTPException(status_code=503, detail="YouTube link analysis needs Deno for yt-dlp's JavaScript challenge. Install Deno, restart Verif-AI, then try the link again.")
    try:
        import yt_dlp  # noqa: F401 - fail with a clear setup message before starting the download
    except ImportError as exc:
        raise HTTPException(status_code=503, detail="Public-link support is not installed yet. Stop Verif-AI, run .\\setup.ps1, then restart it.") from exc

    temp_dir = tempfile.TemporaryDirectory(prefix="Verif-AI-link-")
    try:
        _set_progress(job_id, "queued", 0, 0, f"Preparing to fetch the public {platform} video…")
        async with LINK_DOWNLOAD_LOCK:
            media_path, source_title = await run_in_threadpool(_download_public_video, url, temp_dir.name, platform, job_id)
        _set_progress(job_id, "queued", 0, 0, "Video fetched locally. Waiting for the analyzer…")
        async with INFERENCE_LOCK:
            _set_progress(job_id, "loading", 0, 0, "Preparing the local model…")
            max_frames = MAX_THOROUGH_VIDEO_FRAMES if scan_mode == "thorough" else MAX_VIDEO_FRAMES
            result = await run_in_threadpool(analyze_video, str(media_path), lambda done, total: _video_progress(job_id, done, total), max_frames)
        _set_progress(job_id, "complete", result["frames_scanned"], result["frames_scanned"], "Linked video analysis complete.")
        result.update({
            "source_platform": platform,
            "source_url": url.strip(),
            "source_title": source_title,
        })
        return result
    except HTTPException as exc:
        _set_progress(job_id, "error", 0, 0, exc.detail)
        raise
    except ValueError as exc:
        _set_progress(job_id, "error", 0, 0, str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        _set_progress(job_id, "error", 0, 0, "Linked video analysis could not be completed.")
        _raise_analysis_error(exc)
    finally:
        temp_dir.cleanup()


@app.post("/api/analyze-audio")
async def analyze_audio_upload(file: UploadFile = File(...)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in AUDIO_SUFFIXES:
        await file.close()
        raise HTTPException(status_code=415, detail="Choose WAV, MP3, M4A, FLAC, OGG/OPUS, AAC, AIFF, CAF, AMR, 3GP, WEBM, MP4, MOV, MKV, or WMA audio.")
    content_length = file.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_BYTES:
        await file.close()
        raise HTTPException(status_code=413, detail="This file is larger than 100 MB. Choose a smaller file.")
    temp_path = None
    size = 0
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp:
            temp_path = temp.name
            while True:
                chunk = await file.read(STREAM_CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(status_code=413, detail="This file is larger than 100 MB. Choose a smaller file.")
                temp.write(chunk)
        async with INFERENCE_LOCK:
            result = await run_in_threadpool(_analyze_local_audio, temp_path)
        return result
    except HTTPException:
        raise
    except ModuleNotFoundError as exc:
        raise HTTPException(status_code=503, detail="Voice-analysis packages are missing. Stop Verif-AI, run .\\setup.ps1, and restart it.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        print(f"Local audio detector error: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        raise HTTPException(status_code=503, detail="The local voice model could not load or analyze this file. Check the internet connection for the first model download, then see server-error.log.") from exc
    finally:
        await file.close()
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def _analyze_local_audio(path: str):
    from audio_detector import analyze_audio
    return analyze_audio(path)


def _video_progress(job_id: str, completed: int, total: int):
    _set_progress(job_id, "scanning", completed, total, f"Finding faces and scoring frames: {completed} of {total}…")


def _raise_analysis_error(exc: Exception):
    if isinstance(exc, HTTPException):
        raise exc
    if isinstance(exc, torch.cuda.OutOfMemoryError):
        torch.cuda.empty_cache()
        raise HTTPException(status_code=413, detail="This media exceeded available GPU memory. Try a shorter or smaller file.") from exc
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    print(f"Local detector error: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
    raise HTTPException(status_code=503, detail="The local detector could not load or analyze this file. See server-error.log for details.") from exc
