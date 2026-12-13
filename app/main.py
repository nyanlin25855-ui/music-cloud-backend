from __future__ import annotations
import shutil
import uuid
from pathlib import Path
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from .config import settings
from .models import JobCreateResponse, JobStatus
from .store import create_job, get_job
from .services.pipeline import run_job

app = FastAPI(title=settings.app_name, version="0.1.0")

@app.get("/health")
def health():
    return {"ok": True, "service": settings.app_name}

@app.post("/v1/jobs", response_model=JobCreateResponse, status_code=202)
async def create_music_job(
    background_tasks: BackgroundTasks,
    audio: UploadFile = File(...),
    lyrics: str = Form(""),
    instrument: str = Form("piano"),
    key: str | None = Form(None),
    style: str = Form("acoustic_ballad"),
):
    allowed = {"audio/mpeg", "audio/wav", "audio/x-wav", "audio/mp4", "audio/aac", "application/octet-stream"}
    if audio.content_type not in allowed and not (audio.filename or "").lower().endswith((".mp3", ".wav", ".m4a", ".aac")):
        raise HTTPException(415, "Upload an MP3, WAV, M4A, or AAC audio file")
    job_id = uuid.uuid4().hex
    upload_dir = settings.storage_dir / "uploads" / job_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(audio.filename or "audio.bin").suffix.lower() or ".bin"
    vocal_path = upload_dir / f"vocal{suffix}"
    with vocal_path.open("wb") as out:
        shutil.copyfileobj(audio.file, out)
    create_job(job_id, {"lyrics": lyrics, "instrument": instrument, "requested_key": key, "style": style, "vocal_path": str(vocal_path)})
    background_tasks.add_task(run_job, job_id, vocal_path, lyrics, instrument, key, style)
    return JobCreateResponse(job_id=job_id, state="queued")

@app.get("/v1/jobs/{job_id}", response_model=JobStatus)
def job_status(job_id: str):
    item = get_job(job_id)
    if not item: raise HTTPException(404, "Job not found")
    return item

@app.get("/v1/jobs/{job_id}/files/{kind}")
def download_result(job_id: str, kind: str):
    item = get_job(job_id)
    if not item or item.get("state") != "completed": raise HTTPException(404, "Result not ready")
    path = (item.get("results") or {}).get(kind)
    if not path or not Path(path).exists(): raise HTTPException(404, f"{kind} output is not available")
    return FileResponse(path, filename=Path(path).name)
