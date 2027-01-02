from __future__ import annotations



import shutil

import subprocess

import uuid

from pathlib import Path



from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from fastapi.responses import FileResponse

import tempfile
from .services.arrangement import build_arrangement
from .services.render import render_midi, render_wav, _find_soundfont
from .services.mix import inspect_audio, mix_vocal_and_instrument




from .config import settings

from .models import JobCreateResponse, JobStatus

from .store import create_job, get_job

from .services.pipeline import run_job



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
            
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            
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
    




@app.post("/v1/jobs", response_model=JobCreateResponse, status_code=202)

async def create_music_job(
    
    background_tasks: BackgroundTasks,
    
    audio: UploadFile = File(...),
    
    lyrics: str = Form(""),
    
    instrument: str = Form("guitar"),
    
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
        
    duration = audio_duration_seconds(vocal_path)
    
    if duration is not None and duration > MAX_AUDIO_SECONDS:
        
        vocal_path.unlink(missing_ok=True)
        
        raise HTTPException(413, "Audio file must be 7 minutes or shorter")
        
    create_job(job_id, {"lyrics": lyrics, "instrument": instrument, "requested_key": key, "style": style, "vocal_path": str(vocal_path)})
    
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
    





















































@app.get("/health/audio-test")
def audio_test():
    """Render a 30-second acoustic-guitar + test-vocal MP3 and report audio checks."""
    folder = settings.storage_dir / "test"
    folder.mkdir(parents=True, exist_ok=True)
    vocal = folder / "test-vocal-30s.wav"
    midi = folder / "test-guitar-30s.mid"
    backing = folder / "test-guitar-30s.wav"
    mixed_mp3 = folder / "test-vocal-plus-guitar-30s.mp3"

    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-y", "-threads", "1", "-f", "lavfi",
            "-i", "sine=frequency=220:duration=30:sample_rate=44100",
            "-ac", "1", "-c:a", "pcm_s16le", str(vocal),
        ],
        check=True, capture_output=True, timeout=60,
    )
    arrangement = build_arrangement(
        {"key": "C", "bpm": 80, "duration_seconds": 30},
        "guitar", None, "acoustic_ballad",
    )
    render_midi(arrangement, midi)
    rendered = render_wav(midi, backing)
    if rendered is None:
        raise HTTPException(503, "FluidSynth or a General MIDI SoundFont is unavailable")
    backing_check = inspect_audio(backing)
    mix_vocal_and_instrument(vocal, backing, mixed_mp3, instrument_gain=0.40)
    mp3_check = inspect_audio(mixed_mp3)
    if backing_check["rms_dbfs"] < -65:
        raise HTTPException(500, "Acoustic guitar backing is silent")
    if mp3_check["rms_dbfs"] < -55:
        raise HTTPException(500, "Test vocal + guitar MP3 is too quiet")
    if mp3_check["peak_dbfs"] >= 0.0:
        raise HTTPException(500, "Test MP3 peak must remain below 0 dBFS")
    if abs(mp3_check["duration_seconds"] - 30.0) > 1.0:
        raise HTTPException(500, "Test MP3 duration is not 30 seconds")
    return {
        "ok": True,
        "test": "30-second synthetic vocal + sampled acoustic guitar",
        "soundfont_found": _find_soundfont() is not None,
        "backing": backing_check,
        "mixed_mp3": mp3_check,
        "instrument_gain": 0.40,
        "preview_url": "/health/audio-test.mp3",
        "arrangement_bars": len(arrangement.get("chords") or []),
    }


@app.get("/health/audio-test.mp3")
def download_audio_test():
    path = settings.storage_dir / "test" / "test-vocal-plus-guitar-30s.mp3"
    if not path.is_file():
        raise HTTPException(404, "Run /health/audio-test first")
    return FileResponse(path, filename="MelodyMate-30s-Guitar-Test.mp3", media_type="audio/mpeg")
