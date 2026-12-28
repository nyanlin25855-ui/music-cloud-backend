from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from .config import settings
from .models import JobCreateResponse, JobStatus
from .store import create_job, get_job
from .services.pipeline import run_job
from .services.musicgen import generate_musicgen_preview

app = FastAPI(title=settings.app_name, version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

MAX_AUDIO_SECONDS = 7 * 60


def audio_duration_seconds(path: Path) -> float | None:
    """Read duration cheaply from ffprobe without decoding the whole upload."""
    try:
        completed = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", str(path),
            ],
            capture_output=True, text=True, timeout=20, check=True,
        )
        return float(completed.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


@app.api_route("/", methods=["GET", "HEAD"])
def root():
    return {"ok": True, "service": settings.app_name, "version": "0.1.0"}


@app.get("/health")
def health():
    return {"ok": True, "service": settings.app_name}


@app.post("/v1/musicgen-preview")
async def musicgen_preview(
    audio: UploadFile = File(...),
    prompt: str = Form(
        "Instrumental accompaniment only, no singing or vocals. "
        "Follow the uploaded melody; gentle acoustic guitar, bass and soft drums."
    ),
):
    """Return a short AI accompaniment sample; does not replace the original vocal."""
    if not os.getenv("HF_TOKEN"):
        raise HTTPException(503, "Hugging Face token is not configured")

    if audio.content_type not in {
        "audio/mpeg", "audio/wav", "audio/x-wav", "audio/mp4",
        "audio/aac", "application/octet-stream",
    } and not (audio.filename or "").lower().endswith((".mp3", ".wav", ".m4a", ".aac")):
        raise HTTPException(415, "Upload an MP3, WAV, M4A, or AAC audio file")

    work_dir = Path(tempfile.mkdtemp(prefix="musicgen-preview-"))
    suffix = Path(audio.filename or "vocal.wav").suffix.lower() or ".wav"
    vocal_path = work_dir / f"vocal{suffix}"
    output_path = work_dir / "musicgen-preview.wav"

    try:
        with vocal_path.open("wb") as output:
            shutil.copyfileobj(audio.file, output)
        duration = audio_duration_seconds(vocal_path)
        if duration is not None and duration > 30:
            raise HTTPException(413, "For this 15-second preview, upload a vocal clip of 30 seconds or less")
        generate_musicgen_preview(vocal_path, prompt, output_path)
        return FileResponse(
            output_path,
            media_type="audio/wav",
            filename="musicgen-preview.wav",
            background=BackgroundTask(shutil.rmtree, work_dir, ignore_errors=True),
        )
    except HTTPException:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise HTTPException(502, f"MusicGen preview failed: {exc}") from exc


@app.post("/v1/jobs", response_model=JobCreateResponse, status_code=202)
async def create_music_job(
    background_tasks: BackgroundTasks,
    audio: UploadFile = File(...),
    lyrics: str = Form(""),
    instrument: str = Form("piano"),
    key: str | None = Form(None),
    style: str = Form("acoustic_ballad"),
):
    allowed = {
        "audio/mpeg", "audio/wav", "audio/x-wav", "audio/mp4",
        "audio/aac", "application/octet-stream",
    }
    if audio.content_type not in allowed and not (audio.filename or "").lower().endswith(
        (".mp3", ".wav", ".m4a", ".aac")
    ):
        raise HTTPException(415, "Upload an MP3, WAV, M4A, or AAC audio file")

    job_id = uuid.uuid4().hex
    upload_dir = settings.storage_dir / "uploads" / job_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(audio.filename or "audio.bin").suffix.lower() or ".bin"
    vocal_path = upload_dir / f"vocal{suffix}"
    with vocal_path.open("wb") as output:
        shutil.copyfileobj(audio.file, output)

    duration = audio_duration_seconds(vocal_path)
    if duration is not None and duration > MAX_AUDIO_SECONDS:
        vocal_path.unlink(missing_ok=True)
        raise HTTPException(413, "Audio file must be 7 minutes or shorter")

    create_job(
        job_id,
        {
            "lyrics": lyrics,
            "instrument": instrument,
            "requested_key": key,
            "style": style,
            "vocal_path": str(vocal_path),
        },
    )
    background_tasks.add_task(run_job, job_id, vocal_path, lyrics, instrument, key, style)
    return JobCreateResponse(job_id=job_id, state="queued")


@app.get("/v1/jobs/{job_id}", response_model=JobStatus)
def job_status(job_id: str):
    item = get_job(job_id)
    if not item:
        raise HTTPException(404, "Job not found")
    return item


@app.get("/v1/jobs/{job_id}/files/{kind}")
def download_result(job_id: str, kind: str):
    item = get_job(job_id)
    if not item or item.get("state") != "completed":
        raise HTTPException(404, "Result not ready")
    path = (item.get("results") or {}).get(kind)
    if not path or not Path(path).exists():
        raise HTTPException(404, f"{kind} output is not available")
    return FileResponse(path, filename=Path(path).name)
